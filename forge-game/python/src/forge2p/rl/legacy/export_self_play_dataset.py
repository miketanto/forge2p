#!/usr/bin/env python3
"""Generate imitation-learning datasets by replaying trained self-play policies."""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path
from typing import Dict, List, Tuple

import torch

from forge2p.rl.rl_self_play import DEVICE, SelfPlayEnv, _build_observation_encoder, encode_action
from forge2p.rl.training.rl_self_play_lstm import RecurrentSelfPlayPolicy, load_policy_state


def _load_policy(policy_path: str, use_zone_cache: bool, mirror_draws: bool) -> Tuple[RecurrentSelfPlayPolicy, int, int]:
    env = SelfPlayEnv(seed=7, mirror_draws=mirror_draws)
    observation, _ = env.reset()
    encoder = _build_observation_encoder(use_zone_cache)
    obs_dim = encoder(observation, env.game).numel()
    action_dim = encode_action("pass").numel()
    policy = RecurrentSelfPlayPolicy(obs_dim, action_dim, encoder=encoder).to(DEVICE)
    load_policy_state(policy_path, policy)
    policy.eval()
    env.close()
    return policy, obs_dim, action_dim


def _life_totals(game) -> Dict[str, int]:
    return {f"player_{player.player_id}": player.life for player in game.players}


def _episode_seed(base_seed: int, offset: int) -> int:
    return base_seed + offset


def generate_dataset(
    policy_path: str,
    output_path: Path,
    episodes: int,
    seed: int,
    deterministic: bool,
    use_zone_cache: bool,
    mirror_draws: bool,
) -> None:
    policy, obs_dim, action_dim = _load_policy(policy_path, use_zone_cache, mirror_draws)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as handle:
        for episode_index in range(episodes):
            episode_seed = _episode_seed(seed, episode_index)
            random.seed(episode_seed)
            torch.manual_seed(episode_seed)
            env = SelfPlayEnv(seed=episode_seed, mirror_draws=mirror_draws)
            observation, info = env.reset()
            policy.reset_cache()
            torch.set_grad_enabled(False)

            hidden_states: Dict[int, Tuple[torch.Tensor, torch.Tensor]] = {
                player.player_id: policy.initial_state(device=DEVICE) for player in env.game.players
            }
            steps: List[Dict[str, object]] = []
            done = False
            while not done:
                legal_actions = list(info["legal_actions"])
                acting_player = env.game.priority_player.player_id
                state = hidden_states.setdefault(acting_player, policy.initial_state(device=DEVICE))
                obs_tensor = policy.encode_observation(observation, env.game)
                action_embeddings = torch.stack(
                    [encode_action(action, env.game, acting_player) for action in legal_actions]
                ).to(DEVICE)
                logits, next_state = policy.forward(obs_tensor, state, action_embeddings)
                probs = torch.softmax(logits, dim=0)
                if deterministic:
                    action_index = torch.argmax(probs)
                else:
                    distribution = torch.distributions.Categorical(probs)
                    action_index = distribution.sample()
                action_idx_int = int(action_index.item())
                selected_action = legal_actions[action_idx_int]
                log_prob = torch.log(probs[action_index] + 1e-12)
                hidden_states[acting_player] = next_state

                steps.append(
                    {
                        "turn": env.game.phase_handler.turn_number,
                        "phase": env.game.phase_handler.current_phase.name,
                        "priority_player": acting_player,
                        "observation": observation,
                        "legal_actions": legal_actions,
                        "action": selected_action,
                        "action_index": action_idx_int,
                        "logits": logits.tolist(),
                        "probabilities": probs.tolist(),
                        "selected_log_prob": float(log_prob.item()),
                    }
                )

                observation, reward, terminated, truncated, info = env.step(selected_action)
                done = terminated or truncated
                if not done:
                    next_player = env.game.priority_player.player_id
                    hidden_states.setdefault(next_player, policy.initial_state(device=DEVICE))

            winner = env.game.winner
            result = {
                "winner": winner,
                "final_life": _life_totals(env.game),
            }
            dataset_entry = {
                "episode_id": f"seed-{episode_seed:05d}",
                "seed": episode_seed,
                "policy_path": policy_path,
                "deterministic": deterministic,
                "obs_dim": obs_dim,
                "action_dim": action_dim,
                "steps": steps,
                "result": result,
            }
            handle.write(json.dumps(dataset_entry))
            handle.write("\n")
            env.close()
    torch.set_grad_enabled(True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Export self-play episodes for imitation learning.")
    parser.add_argument("--policy", required=True, help="Path to the trained policy checkpoint.")
    parser.add_argument(
        "--output",
        default="python/data/self_play_imitation.jsonl",
        help="Destination JSONL file for the exported episodes.",
    )
    parser.add_argument("--episodes", type=int, default=10, help="Number of episodes to export.")
    parser.add_argument("--seed", type=int, default=7, help="Base seed for the episode rollouts.")
    parser.add_argument(
        "--deterministic",
        action="store_true",
        help="Use greedy action selection instead of sampling during export.",
    )
    parser.add_argument(
        "--cache-zone-embeddings",
        action="store_true",
        help="Enable zone-level embedding cache when building the observation encoder.",
    )
    parser.add_argument(
        "--mirror-draws",
        action="store_true",
        help="Force both libraries to share the post-shuffle order so mirrored draws occur for all seeds.",
    )
    args = parser.parse_args()

    generate_dataset(
        policy_path=args.policy,
        output_path=Path(args.output),
        episodes=args.episodes,
        seed=args.seed,
        deterministic=args.deterministic,
        use_zone_cache=args.cache_zone_embeddings,
        mirror_draws=args.mirror_draws,
    )


if __name__ == "__main__":
    main()
