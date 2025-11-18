#!/usr/bin/env python3
"""Evaluate a trained self-play policy over multiple episodes."""

from __future__ import annotations

import argparse
import random

import torch

from forge2p.rl_self_play import DEVICE, SelfPlayEnv, SimpleSelfPlayPolicy, _build_observation_encoder, encode_action


def _load_policy(path: str, obs_dim: int, action_dim: int, encoder) -> SimpleSelfPlayPolicy:
    policy = SimpleSelfPlayPolicy(obs_dim, action_dim, encoder=encoder).to(DEVICE)
    state = torch.load(path, map_location=DEVICE)
    if isinstance(state, dict) and "policy_state" in state:
        policy.load_state_dict(state["policy_state"])
    else:
        policy.load_state_dict(state)
    policy.eval()
    return policy


def evaluate_policy(
    policy_path: str,
    episodes: int,
    seed: int,
    deterministic: bool = False,
    use_zone_cache: bool = False,
    mirror_draws: bool = False,
) -> float:
    random.seed(seed)
    torch.manual_seed(seed)

    env = SelfPlayEnv(seed=seed, mirror_draws=mirror_draws)
    observation, info = env.reset()
    encoder = _build_observation_encoder(use_zone_cache)
    obs_dim = encoder(observation, env.game).numel()
    action_dim = encode_action("pass").numel()
    policy = _load_policy(policy_path, obs_dim, action_dim, encoder)
    policy.reset_cache()

    wins = 0
    for episode in range(episodes):
        episode_seed = seed + episode
        random.seed(episode_seed)
        torch.manual_seed(episode_seed)
        observation, info = env.reset(seed=episode_seed)
        policy.reset_cache()
        done = False
        while not done:
            legal_actions = list(info["legal_actions"])
            with torch.no_grad():
                action, _ = policy.select_action(
                    observation,
                    legal_actions,
                    env.game,
                    deterministic=deterministic,
                )
            observation, reward, terminated, truncated, info = env.step(action)
            done = terminated or truncated
        if env.game.winner == env.game.players[0].player_id:
            wins += 1

    env.close()
    win_rate = wins / episodes if episodes else 0.0
    print(f"Episodes: {episodes}")
    print(f"Chandra wins: {wins}")
    print(f"Win rate: {win_rate:.2%}")
    return win_rate


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate a trained self-play policy.")
    parser.add_argument(
        "--policy",
        default="self_play_policy.pt",
        help="Path to the trained policy file.",
    )
    parser.add_argument(
        "--episodes",
        type=int,
        default=100,
        help="Number of evaluation episodes to run.",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=7,
        help="Base random seed used for evaluation runs.",
    )
    parser.add_argument(
        "--deterministic",
        action="store_true",
        help="Use the highest-probability action instead of sampling.",
    )
    parser.add_argument(
        "--cache-zone-embeddings",
        action="store_true",
        help="Cache per-zone card tensors to reduce encoder overhead during evaluation.",
    )
    parser.add_argument(
        "--mirror-draws",
        action="store_true",
        help="Force both libraries to share the post-shuffle order so mirrored draws occur for all seeds.",
    )
    args = parser.parse_args()
    evaluate_policy(
        args.policy,
        args.episodes,
        args.seed,
        args.deterministic,
        args.cache_zone_embeddings,
        args.mirror_draws,
    )


if __name__ == "__main__":
    main()
