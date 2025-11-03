#!/usr/bin/env python3
"""Evaluate a trained self-play policy over multiple episodes."""

from __future__ import annotations

import argparse
import random

import torch

from forge2p.rl_self_play import (
    DEVICE,
    SelfPlayEnv,
    SimpleSelfPlayPolicy,
    encode_action,
    extract_features,
)


def _load_policy(path: str, obs_dim: int, action_dim: int) -> SimpleSelfPlayPolicy:
    policy = SimpleSelfPlayPolicy(obs_dim, action_dim).to(DEVICE)
    state = torch.load(path, map_location=DEVICE)
    policy.load_state_dict(state)
    policy.eval()
    return policy


def evaluate_policy(policy_path: str, episodes: int, seed: int, deterministic: bool = False) -> float:
    random.seed(seed)
    torch.manual_seed(seed)

    env = SelfPlayEnv(seed=seed)
    observation, info = env.reset()
    obs_dim = extract_features(observation).numel()
    action_dim = encode_action("pass").numel()
    policy = _load_policy(policy_path, obs_dim, action_dim)

    wins = 0
    for episode in range(episodes):
        episode_seed = seed + episode
        random.seed(episode_seed)
        torch.manual_seed(episode_seed)
        observation, info = env.reset(seed=episode_seed)
        done = False
        while not done:
            legal_actions = list(info["legal_actions"])
            obs_tensor = extract_features(observation).to(DEVICE)
            with torch.no_grad():
                action_embeddings = torch.stack(
                    [encode_action(action) for action in legal_actions]
                ).to(obs_tensor.device)
                logits = policy.forward(obs_tensor, action_embeddings)
                if deterministic:
                    idx = torch.argmax(logits)
                else:
                    probs = torch.softmax(logits, dim=0)
                    idx = torch.distributions.Categorical(probs).sample()
                action = legal_actions[int(idx.item())]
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
    args = parser.parse_args()
    evaluate_policy(args.policy, args.episodes, args.seed, args.deterministic)


if __name__ == "__main__":
    main()
