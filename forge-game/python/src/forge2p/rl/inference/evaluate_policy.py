"""Evaluate trained self-play checkpoints against a random baseline and each other.

This answers the question ``docs/PROGRESS.md`` flagged as the project's biggest
blind spot: *did self-play training actually produce a policy stronger than
random, and do later checkpoints beat earlier ones?*  The historical trainers
persisted no metrics, and the only in-training signal was a high-variance
"vs the previous checkpoint" number that was never saved.

It plays head-to-head games on the deterministic red-mirror ``SelfPlayEnv`` with
**seat alternation** (each agent plays first in half the games) so the
first-player advantage does not bias the result, and writes:

* ``results.csv``      — one row per matchup (agents, games, win rate, draws)
* ``results.md``       — a human-readable summary table
* ``results.json``     — the same data plus run metadata

Only checkpoints whose architecture matches the *current* policy are evaluated;
others are skipped with a warning (most legacy checkpoints predate the
``confirm_emb``/``pass_emb`` encoder change and no longer load).

Usage::

    python -m forge2p.rl.inference.evaluate_policy --games 50
    python -m forge2p.rl.inference.evaluate_policy \
        --checkpoints "rl_learning results/self_play_policy_ppo_lstm_encoder_tf_ep*.pt" \
        --games 100 --max-rungs 8
"""

from __future__ import annotations

import argparse
import csv
import glob
import json
import os
import random
import re
import time
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import torch

from forge2p.rl.rl_self_play import DEVICE, SelfPlayEnv
from forge2p.rl.training.rl_self_play_ppo_lstm_encoder import (
    PPOSelfPlayEncoderConfig,
    RecurrentPPOEncoderPolicy,
    _build_observation_encoder,
    _load_policy_state,
)


# --------------------------------------------------------------------------
# Agents
# --------------------------------------------------------------------------
class RandomPolicy:
    """Uniform-over-legal-actions baseline. Mirrors the encoder policy's act()."""

    name = "random"

    def initial_state(self, batch_size: int = 1, device: Optional[torch.device] = None):
        return (None, None)

    def act(self, observation, action_mask, game, state, acting_player, epsilon: float = 0.0, deterministic: bool = False):
        mask = np.asarray(action_mask, dtype=bool)
        legal = np.nonzero(mask)[0]
        idx = int(random.choice(legal)) if legal.size else 0
        return idx, idx, None, None, state, None


def load_encoder_policy(path: str, cfg: Optional[PPOSelfPlayEncoderConfig] = None) -> RecurrentPPOEncoderPolicy:
    cfg = cfg or PPOSelfPlayEncoderConfig()
    encoder = _build_observation_encoder(cfg.card_embedding_dim)
    policy = RecurrentPPOEncoderPolicy(encoder).to(DEVICE)
    _load_policy_state(path, policy)
    policy.eval()
    return policy


def _episode_of(path: str) -> int:
    m = re.search(r"ep(\d+)", os.path.basename(path))
    return int(m.group(1)) if m else -1


def discover_loadable(patterns: List[str]) -> List[Tuple[int, str]]:
    """Return sorted (episode, path) for checkpoints that load into the current policy."""
    seen: Dict[str, None] = {}
    paths: List[str] = []
    for pattern in patterns:
        for p in glob.glob(pattern):
            if p not in seen:
                seen[p] = None
                paths.append(p)
    loadable: List[Tuple[int, str]] = []
    for p in paths:
        try:
            load_encoder_policy(p)
            loadable.append((_episode_of(p), p))
        except Exception as exc:  # noqa: BLE001 - intentionally broad: report & skip
            print(f"  [skip] {p}: {type(exc).__name__}: {str(exc).splitlines()[0][:70]}")
    loadable.sort(key=lambda t: t[0])
    return loadable


def subsample(rungs: List[Tuple[int, str]], k: int) -> List[Tuple[int, str]]:
    """Keep ~k rungs spread across the ladder, always including first and last."""
    if k <= 0 or len(rungs) <= k:
        return rungs
    idxs = sorted({round(i * (len(rungs) - 1) / (k - 1)) for i in range(k)})
    return [rungs[i] for i in idxs]


# --------------------------------------------------------------------------
# Match play
# --------------------------------------------------------------------------
def play_match(
    agent_a,
    agent_b,
    n_games: int,
    base_seed: int,
    mirror_draws: bool = False,
    max_steps: int = 4000,
    deterministic: bool = True,
) -> Dict[str, Any]:
    """Play n_games between two agents with seat alternation; return agent_a stats."""
    wins_a = 0.0
    draws = 0
    capped = 0
    stuck = 0  # env reached a state with no legal action (should always allow Pass) — env bug
    for i in range(n_games):
        seed = base_seed + i
        random.seed(seed)
        torch.manual_seed(seed)
        env = SelfPlayEnv(seed=seed, alternate_starting_player=False, mirror_draws=mirror_draws)
        players = env.game.players
        # Even games: agent_a controls the player who acts first (players[0]).
        a_id = players[0].player_id if (i % 2 == 0) else players[1].player_id
        b_id = players[1].player_id if (i % 2 == 0) else players[0].player_id
        observation, info = env.reset(seed=seed)
        hidden = {
            a_id: agent_a.initial_state(device=DEVICE),
            b_id: agent_b.initial_state(device=DEVICE),
        }
        done = False
        no_action = False
        steps = 0
        while not done and steps < max_steps:
            if not np.asarray(info["action_mask"], dtype=bool).any():
                no_action = True
                break
            acting = env.game.priority_player.player_id
            agent = agent_a if acting == a_id else agent_b
            with torch.no_grad():
                action_idx, _, _, _, next_state, _ = agent.act(
                    observation, info["action_mask"], env.game, hidden[acting], acting,
                    epsilon=0.0, deterministic=deterministic,
                )
            hidden[acting] = next_state
            observation, _, terminated, truncated, info = env.step(action_idx)
            done = terminated or truncated
            steps += 1

        winner = env.game.winner
        if winner is None:  # step cap or no-legal-action state: decide by life, else draw
            if no_action:
                stuck += 1
            else:
                capped += 1
            life_a = env.game.player(a_id).life
            life_b = env.game.player(b_id).life
            if life_a > life_b:
                wins_a += 1.0
            elif life_a == life_b:
                draws += 1
                wins_a += 0.5
        elif winner == a_id:
            wins_a += 1.0
        env.close()

    return {
        "n_games": n_games,
        "a_win_rate": round(wins_a / n_games, 4) if n_games else 0.0,
        "draws": draws,
        "capped": capped,
        "stuck": stuck,
    }


# --------------------------------------------------------------------------
# Orchestration
# --------------------------------------------------------------------------
def run_evaluation(
    checkpoints: List[Tuple[int, str]],
    games: int,
    seed: int,
    mirror_draws: bool,
    out_dir: str,
) -> List[Dict[str, Any]]:
    os.makedirs(out_dir, exist_ok=True)
    rng_random = RandomPolicy()
    rows: List[Dict[str, Any]] = []

    def record(label_a: str, label_b: str, stats: Dict[str, Any]) -> None:
        row = {"agent_a": label_a, "agent_b": label_b, **stats}
        rows.append(row)
        flags = ""
        if stats.get("capped"):
            flags += f", {stats['capped']} capped"
        if stats.get("stuck"):
            flags += f", {stats['stuck']} stuck"
        print(
            f"  {label_a:>22} vs {label_b:<22} | "
            f"{stats['a_win_rate']:.1%} win ({stats['n_games']} games{flags})"
        )

    # Baseline: random vs random (sanity — should be ~50% with seat alternation).
    print("\n[sanity] random vs random")
    record("random", "random", play_match(rng_random, rng_random, games, seed, mirror_draws))

    # Each checkpoint vs random — the core "did it beat random?" signal.
    print("\n[vs random] each checkpoint vs the random baseline")
    agents: Dict[str, Any] = {}
    for ep, path in checkpoints:
        label = f"ep{ep}"
        agents[label] = load_encoder_policy(path)
        record(label, "random", play_match(agents[label], rng_random, games, seed + 1000, mirror_draws))

    # Ladder: deepest checkpoint vs every earlier rung (monotonic-improvement test).
    if len(checkpoints) >= 2:
        print("\n[ladder] deepest checkpoint vs earlier rungs")
        deep_ep, _ = checkpoints[-1]
        deep_label = f"ep{deep_ep}"
        for ep, _ in checkpoints[:-1]:
            label = f"ep{ep}"
            record(deep_label, label, play_match(agents[deep_label], agents[label], games, seed + 2000, mirror_draws))

    # Write artifacts.
    csv_path = os.path.join(out_dir, "results.csv")
    with open(csv_path, "w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["agent_a", "agent_b", "n_games", "a_win_rate", "draws", "capped", "stuck"])
        writer.writeheader()
        writer.writerows(rows)

    md_lines = [
        f"# Checkpoint evaluation ({time.strftime('%Y-%m-%d %H:%M:%S')})",
        "",
        f"- Games per matchup: **{games}** (seat-alternated)",
        f"- Loadable checkpoints evaluated: **{len(checkpoints)}** "
        + (f"(ep{checkpoints[0][0]} … ep{checkpoints[-1][0]})" if checkpoints else ""),
        "",
        "| Agent A | Agent B | Games | A win rate | Draws | Capped | Stuck |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for r in rows:
        md_lines.append(
            f"| {r['agent_a']} | {r['agent_b']} | {r['n_games']} | {r['a_win_rate']:.1%} "
            f"| {r['draws']} | {r['capped']} | {r.get('stuck', 0)} |"
        )
    md_path = os.path.join(out_dir, "results.md")
    with open(md_path, "w") as handle:
        handle.write("\n".join(md_lines) + "\n")

    with open(os.path.join(out_dir, "results.json"), "w") as handle:
        json.dump(
            {
                "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "games_per_matchup": games,
                "seed": seed,
                "mirror_draws": mirror_draws,
                "checkpoints": [{"episode": ep, "path": p} for ep, p in checkpoints],
                "rows": rows,
            },
            handle,
            indent=2,
        )

    print(f"\nWrote {csv_path}, {md_path}, and results.json")
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate self-play checkpoints vs random and each other.")
    parser.add_argument(
        "--checkpoints",
        type=str,
        default="self_play_policy_ppo_lstm_encoder_tf_ep*.pt;rl_learning results/self_play_policy_ppo_lstm_encoder_tf_ep*.pt",
        help="Semicolon-separated globs of checkpoints to consider (non-loadable ones are skipped).",
    )
    parser.add_argument("--games", type=int, default=50, help="Games per matchup (seat-alternated).")
    parser.add_argument("--max-rungs", type=int, default=8, help="Subsample the loadable ladder to ~this many rungs.")
    parser.add_argument("--seed", type=int, default=12345, help="Base evaluation seed.")
    parser.add_argument("--mirror-draws", action="store_true", help="Force mirrored library draws.")
    parser.add_argument(
        "--out-dir",
        type=str,
        default=None,
        help="Output directory (defaults to eval_results/<timestamp>).",
    )
    args = parser.parse_args()

    patterns = [p for p in args.checkpoints.split(";") if p.strip()]
    print("Discovering loadable checkpoints...")
    rungs = discover_loadable(patterns)
    if not rungs:
        print("No loadable checkpoints found for the given patterns. Nothing to evaluate.")
        return
    # Dedupe by episode (prefer first-seen copy), then subsample.
    by_ep: Dict[int, str] = {}
    for ep, path in rungs:
        by_ep.setdefault(ep, path)
    rungs = sorted(by_ep.items())
    rungs = subsample(rungs, args.max_rungs)
    print(f"Evaluating {len(rungs)} rungs: " + ", ".join(f"ep{ep}" for ep, _ in rungs))

    out_dir = args.out_dir or os.path.join("eval_results", time.strftime("%Y%m%d_%H%M%S"))
    run_evaluation(rungs, args.games, args.seed, args.mirror_draws, out_dir)


if __name__ == "__main__":
    main()
