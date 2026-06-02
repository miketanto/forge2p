"""Run a short PPO LSTM encoder training pass as a smoke test."""

from __future__ import annotations

import argparse
import pathlib
from typing import Iterable

from forge2p.rl.training.rl_self_play_ppo_lstm_encoder import PPOSelfPlayEncoderConfig, train_self_play


DEFAULT_ARTIFACT_PREFIX = "self_play_policy_ppo_lstm_encoder"


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run a minimal PPO LSTM encoder training loop to verify the setup."
    )
    parser.add_argument("--episodes", type=int, default=3, help="Episodes to train during the smoke test.")
    parser.add_argument(
        "--min-batch-size",
        type=int,
        default=64,
        help="Number of transitions before running a PPO update.",
    )
    parser.add_argument(
        "--update-every",
        type=int,
        default=1,
        help="Episodes between PPO updates (kept low for smoke testing).",
    )
    parser.add_argument(
        "--checkpoint-interval",
        type=int,
        default=10_000,
        help="Episodes between on-disk checkpoints (high value to avoid extra files).",
    )
    parser.add_argument(
        "--learning-rate",
        type=float,
        default=3e-4,
        help="Learning rate for Adam during the smoke test.",
    )
    parser.add_argument(
        "--transformer-layers",
        type=int,
        default=1,
        help="Transformer encoder layers used by the observation encoder.",
    )
    parser.add_argument(
        "--transformer-heads",
        type=int,
        default=4,
        help="Attention heads per transformer layer.",
    )
    parser.add_argument(
        "--randomize-env",
        action="store_true",
        help="Shuffle decks and players each episode to expand coverage.",
    )
    parser.add_argument(
        "--mirror-draws",
        action="store_true",
        help="Force both decks to draw mirrored sequences for determinism.",
    )
    parser.add_argument(
        "--disable-epsilon",
        action="store_true",
        help="Disable epsilon-greedy exploration during the smoke test.",
    )
    parser.add_argument(
        "--keep-artifacts",
        action="store_true",
        help="Keep checkpoint artifacts produced by the smoke test.",
    )
    return parser.parse_args()


def _collect_existing_artifacts(prefix: str) -> set[pathlib.Path]:
    cwd = pathlib.Path.cwd()
    pattern = f"{prefix}*.pt"
    return set(cwd.glob(pattern))


def _cleanup_new_artifacts(existing: Iterable[pathlib.Path], prefix: str) -> None:
    current = set(pathlib.Path.cwd().glob(f"{prefix}*.pt"))
    for artifact in current - set(existing):
        try:
            artifact.unlink()
        except OSError:
            pass


def _build_config(args: argparse.Namespace) -> PPOSelfPlayEncoderConfig:
    return PPOSelfPlayEncoderConfig(
        episodes=args.episodes,
        learning_rate=args.learning_rate,
        update_every=args.update_every,
        min_batch_size=args.min_batch_size,
        checkpoint_interval=args.checkpoint_interval,
        evaluation_games=0,
        metrics_dir=None,
        randomize_env=args.randomize_env,
        mirror_draws=args.mirror_draws,
        use_zone_cache=False,
        use_epsilon=not args.disable_epsilon,
        transformer_layers=args.transformer_layers,
        transformer_heads=args.transformer_heads,
        last_checkpoint_opponent_prob=0.0,
        random_checkpoint_opponent_prob=0.0,
    )


def main() -> None:
    args = _parse_args()
    existing_artifacts = _collect_existing_artifacts(DEFAULT_ARTIFACT_PREFIX)
    config = _build_config(args)
    train_self_play(config)
    if not args.keep_artifacts:
        _cleanup_new_artifacts(existing_artifacts, DEFAULT_ARTIFACT_PREFIX)


if __name__ == "__main__":
    main()
