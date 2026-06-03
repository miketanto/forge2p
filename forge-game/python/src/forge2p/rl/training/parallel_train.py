"""Parallel (multi-process) rollout trainer for the PPO+LSTM+encoder policy.

The sequential trainer (`rl_self_play_ppo_lstm_encoder.train_self_play`) plays ONE game at a
time; its bottleneck is the pure-Python game-engine rollout, which is single-threaded and does
not benefit from more torch threads. This module collects rollouts across a pool of persistent
worker processes, then does the (single-process) truncated-BPTT update on the gathered episodes
— so on an N-core box the rollout phase runs ~N games at once.

Design:
  * Persistent workers (spawn). Each holds its own env + a policy copy, torch threads pinned to 1.
  * Each round: broadcast the current policy weights to every worker, dispatch a batch of
    episodes (round-robin), gather the completed episodes, run `ppo_update_bptt`, checkpoint.
  * Episodes are shipped back with the heavy per-step tensors stripped (obs_tensor / LSTM state),
    since the BPTT update RE-ENCODES from the serialized observation — only observation +
    action_mask + scalars travel between processes.
  * Opponents: self-play by default, with an optional past-checkpoint league (face the most
    recent / a random earlier checkpoint a fraction of the time) to avoid the durdle-collapse a
    pure symmetric mirror tends toward.

Only the BPTT path is supported (this is the trained-encoder regime). Falls back to the
sequential trainer when --num-workers <= 1.
"""

from __future__ import annotations

import argparse
import os
import random
import time
from dataclasses import asdict, replace
from typing import Dict, List, Optional, Tuple

import torch
import torch.multiprocessing as mp

from forge2p.rl.rl_self_play import DEVICE, SelfPlayEnv
from forge2p.rl.aggro_bot import AggroBot
from forge2p.rl.training.rl_self_play_ppo_lstm_encoder import (
    PPOSelfPlayEncoderConfig,
    Transition,
    _policy_for_config,
    _policy_from_checkpoint,
    _load_policy_state,
    ppo_update_bptt,
    run_episode,
)


# --------------------------------------------------------------------------- transition shipping
def _strip(transitions: List[Transition]) -> List[Transition]:
    """Drop the data the BPTT update recomputes (encoded obs + LSTM state) so episodes are cheap
    to pickle back to the parent. Keep observation (re-encoded), action_mask, and the scalars."""
    for t in transitions:
        t.obs_tensor = None
        t.state_h = None
        t.state_c = None
        if isinstance(t.action_mask, torch.Tensor):
            t.action_mask = t.action_mask.detach().to("cpu")
    return transitions


# --------------------------------------------------------------------------- worker
def _worker_loop(wid: int, cfg_dict: dict, resume_path: Optional[str],
                 cmd_q: "mp.Queue", res_q: "mp.Queue") -> None:
    """Persistent rollout worker. Commands: ('WEIGHTS', state_dict), ('EP', job), ('STOP',)."""
    torch.set_num_threads(1)
    cfg = PPOSelfPlayEncoderConfig(**cfg_dict)
    env = SelfPlayEnv(
        seed=(cfg.env_seed if cfg.env_seed is not None else cfg.seed) + 1000 * (wid + 1),
        alternate_starting_player=cfg.randomize_env,
        mirror_draws=cfg.mirror_draws,
        decision_point_mode=cfg.decision_point_mode,
        scenario=cfg.scenario,
        main_only_instants=cfg.main_only_instants,
    )
    policy = _policy_for_config(cfg)
    if resume_path and os.path.exists(resume_path):
        _load_policy_state(resume_path, policy)  # for vocab + matching init
    policy.eval()
    opp_cache: Dict[str, object] = {}

    while True:
        cmd = cmd_q.get()
        kind = cmd[0]
        if kind == "STOP":
            env.close()
            return
        if kind == "WEIGHTS":
            policy.load_state_dict(cmd[1])
            continue
        # ('EP', episode_seed, opponent_spec, epsilon)
        _, episode_seed, opp_spec, epsilon = cmd
        opponent = None
        if opp_spec == "aggro":
            opponent = AggroBot(env)
        elif opp_spec:
            opponent = opp_cache.get(opp_spec)
            if opponent is None:
                opponent = _policy_from_checkpoint(cfg, opp_spec)
                opp_cache[opp_spec] = opponent
        try:
            transitions, winner = run_episode(
                env, policy, opponent_policy=opponent, epsilon=epsilon,
                episode_seed=episode_seed, gamma=cfg.gamma, gae_lambda=cfg.gae_lambda,
            )
            res_q.put((wid, _strip(transitions), int(winner)))
        except Exception as exc:  # never wedge the parent on one bad episode
            res_q.put((wid, [], -1, repr(exc)))


# --------------------------------------------------------------------------- schedules
def _entropy_coef(cfg: PPOSelfPlayEncoderConfig, episode: int, start_episode: int) -> float:
    if cfg.entropy_coef_final is None:
        return cfg.entropy_coef
    total = cfg.entropy_anneal_episodes or max(1, cfg.episodes - start_episode)
    prog = min(1.0, max(0, episode - start_episode) / float(total))
    return cfg.entropy_coef + (cfg.entropy_coef_final - cfg.entropy_coef) * prog


def _pick_opponent(cfg: PPOSelfPlayEncoderConfig, league: List[str]) -> Optional[str]:
    """Self-play (None) by default; with a past-checkpoint league, sometimes face the most
    recent or a random earlier checkpoint (keeps the mirror honest, breaks durdle equilibria)."""
    if cfg.fixed_opponent == "aggro":
        return "aggro"
    if not league:
        return None
    roll = random.random()
    if roll < cfg.last_checkpoint_opponent_prob:
        return league[-1]
    if roll < cfg.last_checkpoint_opponent_prob + cfg.random_checkpoint_opponent_prob:
        return random.choice(league)
    return None


# --------------------------------------------------------------------------- main loop
def train_parallel(cfg: PPOSelfPlayEncoderConfig, num_workers: int,
                   episodes_per_round: Optional[int] = None) -> None:
    if not cfg.bptt:
        raise ValueError("parallel_train supports the BPTT path only (pass bptt=True).")
    random.seed(cfg.seed)
    torch.manual_seed(cfg.seed)
    # The serial BPTT update runs in THIS process and is Python/per-step bound (batch=1
    # encoder forwards); measured: extra torch threads make it SLOWER. Rollout parallelism
    # lives in the worker processes, so pin the main process to a single thread.
    torch.set_num_threads(1)

    policy = _policy_for_config(cfg)
    optimizer = torch.optim.Adam(policy.parameters(), lr=cfg.learning_rate)
    start_episode = 0
    league: List[str] = []
    if cfg.resume_from and os.path.exists(cfg.resume_from):
        start_episode = _load_policy_state(cfg.resume_from, policy, optimizer)
        league.append(cfg.resume_from)  # seed the league with the warm-start opponent
        print(f"Warm-started from {cfg.resume_from} (episode {start_episode}); seeded league.")

    ctx = mp.get_context("spawn")
    cmd_qs: List[mp.Queue] = [ctx.Queue() for _ in range(num_workers)]
    res_q: mp.Queue = ctx.Queue()
    cfg_dict = asdict(cfg)
    workers = [
        ctx.Process(target=_worker_loop, args=(w, cfg_dict, cfg.resume_from, cmd_qs[w], res_q), daemon=True)
        for w in range(num_workers)
    ]
    for w in workers:
        w.start()

    per_round = episodes_per_round or max(num_workers, num_workers * 2)
    episode_buffer: List[List[Transition]] = []
    buffer_len = 0
    win_history: List[float] = []
    update_count = 0
    agent_seat: Optional[int] = None
    ckpt_interval = max(1, cfg.checkpoint_interval)
    start_time = time.time()
    episode = start_episode

    print(f"Parallel training: {num_workers} workers, {per_round} episodes/round, "
          f"scenario={cfg.scenario}, target episode {cfg.episodes}.")

    while episode < cfg.episodes:
        # 1. broadcast current weights to all workers
        sd = {k: v.cpu() for k, v in policy.state_dict().items()}
        for q in cmd_qs:
            q.put(("WEIGHTS", sd))
        # 2. dispatch a batch of episodes round-robin
        n = min(per_round, cfg.episodes - episode)
        for i in range(n):
            seed = random.randint(0, 2**31 - 1)
            opp = _pick_opponent(cfg, league)
            cmd_qs[i % num_workers].put(("EP", seed, opp, cfg.epsilon if cfg.use_epsilon else 0.0))
        # 3. gather results
        for _ in range(n):
            wid, transitions, winner, *err = res_q.get()
            if err:
                print(f"  [worker {wid}] episode error: {err[0]}")
                continue
            if not transitions:
                continue
            if agent_seat is None and transitions:
                agent_seat = transitions[0].actor
            episode_buffer.append(transitions)
            buffer_len += len(transitions)
            win_history.append(1.0 if winner == agent_seat else 0.0)
        episode += n

        # 4. update when we have enough transitions
        if buffer_len >= cfg.min_batch_size:
            cfg.entropy_coef = _entropy_coef(cfg, episode, start_episode)
            loss = ppo_update_bptt(policy, optimizer, episode_buffer, cfg)
            update_count += 1
            recent = win_history[-100:]
            wr = sum(recent) / len(recent) if recent else 0.0
            elapsed = time.time() - start_time
            rate = (episode - start_episode) / elapsed if elapsed > 0 else 0.0
            print(f"ep {episode}/{cfg.episodes} | upd {update_count} | loss {loss:.4f} | "
                  f"win% {wr*100:.1f} | ent {cfg.entropy_coef:.4f} | {rate:.1f} ep/s | league {len(league)}")
            episode_buffer = []
            buffer_len = 0

        # 5. checkpoint
        if episode // ckpt_interval > (episode - n) // ckpt_interval:
            path = f"parallel_ppo_lstm_encoder_ep{episode:05d}.pt"
            torch.save({
                "episode": episode,
                "policy_state": policy.state_dict(),
                "optimizer_state": optimizer.state_dict(),
                "card_vocab_state": policy.encoder.vocab.state_dict(),
                "config": asdict(cfg),
            }, path)
            league.append(path)
            print(f"  checkpoint -> {path} (league size {len(league)})")

    # final save
    final = "parallel_ppo_lstm_encoder.pt"
    torch.save({
        "episode": cfg.episodes,
        "policy_state": policy.state_dict(),
        "optimizer_state": optimizer.state_dict(),
        "card_vocab_state": policy.encoder.vocab.state_dict(),
        "config": asdict(cfg),
    }, final)
    print(f"Training complete -> {final}")

    for q in cmd_qs:
        q.put(("STOP",))
    for w in workers:
        w.join(timeout=5)
        if w.is_alive():
            w.terminate()


def main() -> None:
    p = argparse.ArgumentParser(description="Parallel rollout trainer (PPO+LSTM+encoder, BPTT).")
    p.add_argument("--num-workers", type=int, default=max(1, (os.cpu_count() or 4) - 2))
    p.add_argument("--episodes-per-round", type=int, default=None)
    p.add_argument("--episodes", type=int, default=6000)
    p.add_argument("--scenario", default="mirror_timing")
    p.add_argument("--resume-from", default=None)
    p.add_argument("--name-blind", action="store_true")
    p.add_argument("--board-pool", action="store_true")
    p.add_argument("--learning-rate", type=float, default=3e-4)
    p.add_argument("--min-batch-size", type=int, default=256)
    p.add_argument("--checkpoint-interval", type=int, default=1000)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--last-opponent-prob", type=float, default=0.0)
    p.add_argument("--random-opponent-prob", type=float, default=0.0)
    p.add_argument("--entropy-coef", type=float, default=0.01)
    p.add_argument("--entropy-coef-final", type=float, default=None)
    p.add_argument("--entropy-anneal-episodes", type=int, default=None)
    p.add_argument("--ppo-epochs", type=int, default=2,
                   help="PPO epochs per update. The update is the serial bottleneck, so this is "
                        "the main end-to-end speed knob (2 is a good speed/quality balance).")
    p.add_argument("--fixed-opponent", choices=["aggro"], default=None)
    args = p.parse_args()

    cfg = PPOSelfPlayEncoderConfig(
        episodes=args.episodes,
        scenario=args.scenario,
        resume_from=args.resume_from,
        learning_rate=args.learning_rate,
        min_batch_size=args.min_batch_size,
        checkpoint_interval=args.checkpoint_interval,
        seed=args.seed,
        randomize_env=True,
        decision_point_mode=True,
        use_epsilon=False,
        bptt=True,
        use_name_embedding=not args.name_blind,
        board_pool=args.board_pool,
        last_checkpoint_opponent_prob=args.last_opponent_prob,
        random_checkpoint_opponent_prob=args.random_opponent_prob,
        entropy_coef=args.entropy_coef,
        entropy_coef_final=args.entropy_coef_final,
        entropy_anneal_episodes=args.entropy_anneal_episodes,
        ppo_epochs=args.ppo_epochs,
        fixed_opponent=args.fixed_opponent,
    )
    if args.num_workers <= 1:
        from forge2p.rl.training.rl_self_play_ppo_lstm_encoder import train_self_play
        print("num_workers<=1 -> sequential trainer.")
        train_self_play(cfg)
    else:
        train_parallel(cfg, args.num_workers, args.episodes_per_round)


if __name__ == "__main__":
    main()
