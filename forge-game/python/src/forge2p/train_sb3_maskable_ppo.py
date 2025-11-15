#!/usr/bin/env python3
"""Train a Stable-Baselines3 MaskablePPO agent on the Forge self-play environment."""

from __future__ import annotations

import argparse
import os
from typing import Callable, List

import numpy as np
from torch.distributions.distribution import Distribution

# Disable strict simplex validation because MaskablePPO masks introduce exact zeros.
Distribution.set_default_validate_args(False)

try:  # pragma: no cover - optional dependency
    from stable_baselines3.common.vec_env import DummyVecEnv  # type: ignore[import-not-found]
    from stable_baselines3.common.callbacks import CheckpointCallback  # type: ignore[import-not-found]
except ImportError as exc:  # pragma: no cover - informative error
    raise ImportError(
        "stable-baselines3 must be installed to use the SB3 training script"
    ) from exc

try:  # pragma: no cover - optional dependency
    from sb3_contrib import MaskablePPO  # type: ignore[import-not-found]
    from sb3_contrib.common.wrappers import ActionMasker  # type: ignore[import-not-found]
except ImportError as exc:  # pragma: no cover - informative error
    raise ImportError(
        "sb3-contrib must be installed to access MaskablePPO (pip install sb3-contrib)"
    ) from exc

from .sb3_env import Forge2PSB3Env


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Train MaskablePPO on the Forge self-play environment.")
    parser.add_argument("--timesteps", type=int, default=500_000, help="Total training timesteps.")
    parser.add_argument("--num-envs", type=int, default=1, help="Number of parallel environments.")
    parser.add_argument("--seed", type=int, default=7, help="Base random seed.")
    parser.add_argument(
        "--max-actions",
        type=int,
        default=256,
        help="Maximum action count exposed to the policy (truncates larger action sets).",
    )
    parser.add_argument(
        "--log-dir",
        type=str,
        default=os.path.join("runs", "sb3_maskable_ppo"),
        help="TensorBoard log directory (created if missing).",
    )
    parser.add_argument(
        "--checkpoint-dir",
        type=str,
        default="checkpoints",
        help="Directory for periodic model checkpoints.",
    )
    parser.add_argument(
        "--checkpoint-freq",
        type=int,
        default=100_000,
        help="Timesteps between checkpoint saves (set <=0 to disable).",
    )
    parser.add_argument(
        "--save-path",
        type=str,
        default="maskable_ppo_forge",
        help="Path prefix for the final saved policy.",
    )
    parser.add_argument(
        "--eval-episodes",
        type=int,
        default=0,
        help="Optional evaluation episodes after training (deterministic policy).",
    )
    return parser.parse_args()


def mask_fn(env: Forge2PSB3Env) -> np.ndarray:
    return env.get_action_mask()


def make_env(rank: int, seed: int, max_actions: int) -> Callable[[], ActionMasker]:
    def _init() -> ActionMasker:
        env = Forge2PSB3Env(seed=seed + rank, max_actions=max_actions)
        return ActionMasker(env, mask_fn)

    return _init


def main() -> None:
    args = parse_args()
    os.makedirs(args.log_dir, exist_ok=True)
    os.makedirs(args.checkpoint_dir, exist_ok=True)

    env_fns: List[Callable[[], ActionMasker]] = [make_env(rank, args.seed, args.max_actions) for rank in range(args.num_envs)]
    vec_env = DummyVecEnv(env_fns)

    model = MaskablePPO(
        "MlpPolicy",
        vec_env,
        seed=args.seed,
        verbose=1,
        tensorboard_log=args.log_dir,
    )

    callbacks = []
    if args.checkpoint_freq > 0:
        callbacks.append(
            CheckpointCallback(
                save_freq=args.checkpoint_freq // max(1, args.num_envs),
                save_path=args.checkpoint_dir,
                name_prefix="maskable_ppo",
            )
        )

    model.learn(total_timesteps=args.timesteps, callback=callbacks or None)
    model.save(args.save_path)
    print(f"Training complete. Policy saved to {args.save_path}.zip")

    if args.eval_episodes > 0:
        eval_env = DummyVecEnv([make_env(10_000 + i, args.seed, args.max_actions) for i in range(1)])
        rewards = []
        for episode in range(args.eval_episodes):
            obs = eval_env.reset()
            dones = [False]
            total_reward = 0.0
            while not dones[0]:
                masks = np.stack([mask_fn(env.envs[idx].env) for idx, env in enumerate(eval_env.envs)])
                action, _states = model.predict(obs, deterministic=True, action_masks=masks)
                obs, reward, dones, infos = eval_env.step(action)
                total_reward += reward[0]
            rewards.append(total_reward)
            print(f"Evaluation episode {episode + 1}: reward = {total_reward:.2f}")
        if rewards:
            mean_reward = float(np.mean(rewards))
            std_reward = float(np.std(rewards))
            print(f"Average evaluation reward over {len(rewards)} episodes: {mean_reward:.2f} ± {std_reward:.2f}")
        eval_env.close()

    vec_env.close()


if __name__ == "__main__":
    main()
