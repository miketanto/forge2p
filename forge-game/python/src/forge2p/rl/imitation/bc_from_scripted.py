"""Behavior cloning from the ScriptedControlBot — the simplest imitation-learning start.

This is the cheapest way to get a *steady* (supervised) learning curve and a
warm-start policy, with zero dependency on the (currently broken) 17lands data
pipeline. The demonstrator is the heuristic `ScriptedControlBot`; we record its
choices at genuine decision points (states with >1 legal action — forced passes
are skipped, the action mask handles them for free) and train the policy head to
copy them with masked cross-entropy.

Why this is "steady learning": cross-entropy on a fixed dataset decreases
monotonically and validation accuracy / win-rate-vs-random climb smoothly —
unlike self-play, which we measured cycling non-transitively (see
docs/RESEARCH_PLAN.md). The encoder is frozen (it is effectively frozen in the
PPO trainer too), so this clones onto the existing observation features.

Output: a checkpoint loadable by `evaluate_policy.py` and resumable by the PPO
encoder trainer (`--resume-from`), i.e. an imitation warm-start for RL.

Usage::

    python -m forge2p.rl.imitation.bc_from_scripted --games 80 --epochs 40
    # then evaluate it:
    python -m forge2p.rl.inference.evaluate_policy --checkpoints "bc_from_scripted.pt" --games 60
    # then optionally fine-tune with PPO:
    python -m forge2p.rl.training.rl_self_play_ppo_lstm_encoder --resume-from bc_from_scripted.pt --episodes 2000
"""

from __future__ import annotations

import argparse
import os
import random
import time
from typing import List, Optional, Tuple

import numpy as np
import torch
import torch.nn.functional as F

from forge2p.rl.aggro_bot import AggroBot
from forge2p.rl.metrics_logger import MetricsLogger
from forge2p.rl.rl_self_play import DEVICE, SelfPlayEnv
from forge2p.rl.scripted_bot import ScriptedControlBot
from forge2p.rl.training.rl_self_play_ppo_lstm_encoder import (
    PPOSelfPlayEncoderConfig,
    RecurrentPPOEncoderPolicy,
    _build_observation_encoder,
)

MAX_STEPS = 4000

# The demonstrator to clone. AggroBot beats random ~93%; ScriptedControlBot loses
# ~100% in this aggro mirror, so cloning it is pointless — aggro is the default.
DEMONSTRATORS = {"aggro": AggroBot, "control": ScriptedControlBot}


def generate_dataset(
    policy: RecurrentPPOEncoderPolicy,
    num_games: int,
    seed: int,
    demonstrator: str = "aggro",
) -> Tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
    """Play demonstrator self-play; record (encoded_obs, mask, action) at decision points."""
    bot_cls = DEMONSTRATORS[demonstrator]
    obs_rows: List[torch.Tensor] = []
    mask_rows: List[torch.Tensor] = []
    actions: List[int] = []
    decision_points = 0
    total_steps = 0
    for g in range(num_games):
        s = seed + g
        random.seed(s)
        torch.manual_seed(s)
        env = SelfPlayEnv(seed=s, alternate_starting_player=False)
        bot = bot_cls(env)
        observation, info = env.reset(seed=s)
        done = False
        steps = 0
        while not done and steps < MAX_STEPS:
            mask = np.asarray(info["action_mask"], dtype=bool)
            if not mask.any():
                break  # zero-legal-action env bug; skip
            acting = env.game.priority_player.player_id
            action_idx, *_ = bot.act(observation, mask, env.game, (None, None), acting)
            action_idx = int(action_idx)
            # Only keep genuine choices; forced single-option steps are trivial.
            if mask.sum() > 1:
                with torch.no_grad():
                    enc = policy.encode_observation(observation, env.game).squeeze(0).cpu()
                obs_rows.append(enc)
                mask_rows.append(torch.from_numpy(mask))
                actions.append(action_idx)
                decision_points += 1
            observation, _, terminated, truncated, info = env.step(action_idx)
            done = terminated or truncated
            steps += 1
            total_steps += 1
        env.close()
    print(f"  generated {decision_points} decision-point samples from {num_games} games ({total_steps} steps)")
    X = torch.stack(obs_rows)
    M = torch.stack(mask_rows)
    Y = torch.tensor(actions, dtype=torch.long)
    return X, M, Y


def _greedy_action(policy: RecurrentPPOEncoderPolicy, observation, mask: np.ndarray, game) -> int:
    """Stateless greedy action (zero LSTM state), consistent with how BC trains."""
    with torch.no_grad():
        enc = policy.encode_observation(observation, game)
        state = policy.initial_state(batch_size=1, device=DEVICE)
        logits, _, _ = policy.forward(enc, state)
        logits = logits.reshape(-1)
        m = torch.from_numpy(mask).to(logits.device)
        logits = logits.masked_fill(~m, -1e8)
        return int(torch.argmax(logits).item())


def eval_vs_random(policy: RecurrentPPOEncoderPolicy, n_games: int, seed: int = 99000) -> float:
    """Seat-alternated greedy win-rate vs a uniform-random opponent."""
    policy.eval()
    wins = 0.0
    for i in range(n_games):
        s = seed + i
        random.seed(s)
        torch.manual_seed(s)
        env = SelfPlayEnv(seed=s, alternate_starting_player=False)
        players = env.game.players
        p_id = players[0].player_id if (i % 2 == 0) else players[1].player_id
        observation, info = env.reset(seed=s)
        done = False
        steps = 0
        while not done and steps < MAX_STEPS:
            mask = np.asarray(info["action_mask"], dtype=bool)
            if not mask.any():
                break
            acting = env.game.priority_player.player_id
            if acting == p_id:
                action = _greedy_action(policy, observation, mask, env.game)
            else:
                legal = np.nonzero(mask)[0]
                action = int(random.choice(legal)) if legal.size else 0
            observation, _, terminated, truncated, info = env.step(action)
            done = terminated or truncated
            steps += 1
        if env.game.winner == p_id:
            wins += 1.0
        elif env.game.winner is None:
            life = {pl.player_id: pl.life for pl in env.game.players}
            other = [pid for pid in life if pid != p_id][0]
            if life[p_id] > life[other]:
                wins += 1.0
            elif life[p_id] == life[other]:
                wins += 0.5
        env.close()
    policy.train()
    return wins / n_games


def train_bc(
    games: int,
    epochs: int,
    batch_size: int,
    lr: float,
    seed: int,
    eval_every: int,
    eval_games: int,
    val_frac: float,
    out_path: str,
    metrics_dir: Optional[str],
    run_name: Optional[str],
    demonstrator: str = "aggro",
) -> None:
    random.seed(seed)
    torch.manual_seed(seed)
    cfg = PPOSelfPlayEncoderConfig()
    encoder = _build_observation_encoder(cfg.card_embedding_dim)
    policy = RecurrentPPOEncoderPolicy(encoder).to(DEVICE)

    print(f"Generating '{demonstrator}' demonstrations ({games} games)...")
    X, M, Y = generate_dataset(policy, games, seed, demonstrator=demonstrator)
    n = len(Y)
    perm = torch.randperm(n)
    X, M, Y = X[perm], M[perm], Y[perm]
    n_val = max(1, int(n * val_frac))
    Xtr, Mtr, Ytr = X[n_val:].to(DEVICE), M[n_val:].to(DEVICE), Y[n_val:].to(DEVICE)
    Xva, Mva, Yva = X[:n_val].to(DEVICE), M[:n_val].to(DEVICE), Y[:n_val].to(DEVICE)
    print(f"  dataset: {n} samples ({len(Ytr)} train / {len(Yva)} val); "
          f"expert action distribution head: {torch.bincount(Y)[:10].tolist()} ...")

    # Freeze the encoder (it is effectively frozen in the PPO trainer too); train the head.
    for p in policy.encoder.parameters():
        p.requires_grad = False
    trainable = [p for p in policy.parameters() if p.requires_grad]
    optimizer = torch.optim.Adam(trainable, lr=lr)

    logger: Optional[MetricsLogger] = None
    if metrics_dir:
        run_name = run_name or f"bc_seed{seed}_{time.strftime('%Y%m%d_%H%M%S')}"
        logger = MetricsLogger(os.path.join(metrics_dir, run_name), config={
            "kind": "behavior_cloning", "demonstrator": demonstrator,
            "games": games, "epochs": epochs, "batch_size": batch_size, "lr": lr,
            "seed": seed, "n_samples": n,
        })

    def batch_logits(xb, mb):
        state = policy.initial_state(batch_size=len(xb), device=DEVICE)
        logits, _, _ = policy.forward(xb, state)
        return logits.masked_fill(~mb, -1e8)

    print("Training (behavior cloning)...")
    idx = list(range(len(Ytr)))
    for epoch in range(1, epochs + 1):
        policy.train()
        random.shuffle(idx)
        total_loss = 0.0
        correct = 0
        for start in range(0, len(idx), batch_size):
            b = idx[start:start + batch_size]
            xb, mb, yb = Xtr[b], Mtr[b], Ytr[b]
            logits = batch_logits(xb, mb)
            loss = F.cross_entropy(logits, yb)
            optimizer.zero_grad()
            loss.backward()
            optimizer.step()
            total_loss += float(loss) * len(b)
            correct += int((logits.argmax(1) == yb).sum())
        train_loss = total_loss / len(Ytr)
        train_acc = correct / len(Ytr)

        policy.eval()
        with torch.no_grad():
            val_logits = batch_logits(Xva, Mva)
            val_loss = float(F.cross_entropy(val_logits, Yva))
            val_acc = float((val_logits.argmax(1) == Yva).float().mean())

        wr = ""
        if epoch % eval_every == 0 or epoch == epochs:
            wr_val = eval_vs_random(policy, eval_games)
            wr = f" | WR vs random {wr_val:.1%}"
            if logger is not None:
                logger.log_event("eval", epoch=epoch, win_rate_vs_random=round(wr_val, 4))
        print(f"  epoch {epoch:3d} | train loss {train_loss:.3f} acc {train_acc:.1%} "
              f"| val loss {val_loss:.3f} acc {val_acc:.1%}{wr}")
        if logger is not None:
            logger.log_episode(epoch=epoch, train_loss=round(train_loss, 5), train_acc=round(train_acc, 4),
                               val_loss=round(val_loss, 5), val_acc=round(val_acc, 4))

    payload = {
        "episode": 0,
        "policy_state": policy.state_dict(),
        "card_vocab_state": policy.encoder.vocab.state_dict(),
        "config": {"source": "behavior_cloning", "demonstrator": "ScriptedControlBot"},
    }
    torch.save(payload, out_path)
    print(f"Saved BC warm-start policy to {out_path}")
    if logger is not None:
        logger.log_event("bc_complete", out_path=out_path)
        logger.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Behavior-clone the ScriptedControlBot (simplest IL warm-start).")
    parser.add_argument("--games", type=int, default=80, help="Scripted-bot games to collect demonstrations from.")
    parser.add_argument("--epochs", type=int, default=40)
    parser.add_argument("--batch-size", type=int, default=256)
    parser.add_argument("--lr", type=float, default=1e-3)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--eval-every", type=int, default=5, help="Epochs between win-rate-vs-random evals.")
    parser.add_argument("--eval-games", type=int, default=20)
    parser.add_argument("--val-frac", type=float, default=0.1)
    parser.add_argument("--demonstrator", choices=list(DEMONSTRATORS), default="aggro",
                        help="Which heuristic to clone (aggro beats random ~93%; control loses ~100%).")
    parser.add_argument("--out", type=str, default="bc_from_scripted.pt")
    parser.add_argument("--metrics-dir", type=str, default="training_runs")
    parser.add_argument("--run-name", type=str, default=None)
    args = parser.parse_args()
    train_bc(
        games=args.games, epochs=args.epochs, batch_size=args.batch_size, lr=args.lr,
        seed=args.seed, eval_every=args.eval_every, eval_games=args.eval_games,
        val_frac=args.val_frac, out_path=args.out,
        metrics_dir=(args.metrics_dir or None), run_name=args.run_name,
        demonstrator=args.demonstrator,
    )


if __name__ == "__main__":
    main()
