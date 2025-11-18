#!/usr/bin/env python3
"""Replay a trained LSTM self-play policy and print actions step-by-step."""

from __future__ import annotations

import argparse
import random
from typing import Dict, Iterable, List, Tuple

import torch

from forge2p.rl_self_play import DEVICE, SelfPlayEnv, _build_observation_encoder, encode_action
from forge2p.rl_self_play_lstm import RecurrentSelfPlayPolicy
from forge2p.zone import ZoneType


def _card_label(game, card_id: int) -> str:
    card = game.find_card(card_id)
    if card is None:
        return f"Card #{card_id}"
    return f"{card.name} (#{card.card_id})"


def _player_label(game, player_id: int) -> str:
    player = game.player(player_id)
    return f"{player.name} (P{player.player_id})"


def _format_turn_status(game) -> str:
    summaries = []
    for player in game.players:
        hand_size = len(player.zone(ZoneType.HAND))
        summaries.append(
            f"{player.name} (P{player.player_id}): {player.life} life, {hand_size} cards in hand"
        )
    return " | ".join(summaries)


def _describe_action(game, action: str) -> str:
    if action == "pass":
        return ""
    if action.startswith("play-land:"):
        card_id = int(action.split(":", 1)[1])
        return f"Play land {_card_label(game, card_id)}"
    if action.startswith("discard:"):
        card_id = int(action.split(":", 1)[1])
        return f"Discard {_card_label(game, card_id)}"
    if action.startswith("pay-mana:"):
        card_id = int(action.split(":", 1)[1])
        return f"Pay mana using {_card_label(game, card_id)}"
    if action.startswith("cast:"):
        payload = action.split(":", 1)[1]
        card_segment = payload.split("->", 1)[0]
        card_id = int(card_segment)
        if "->" in payload:
            target_spec = payload.split("->", 1)[1]
            if target_spec.startswith("player:"):
                target_id = int(target_spec.split(":", 1)[1])
                target_text = _player_label(game, target_id)
            elif target_spec.startswith("card:"):
                target_id = int(target_spec.split(":", 1)[1])
                target_text = _card_label(game, target_id)
            else:
                target_text = target_spec
            return f"Cast {_card_label(game, card_id)} targeting {target_text}"
        return f"Cast {_card_label(game, card_id)}"
    if action.startswith("activate:"):
        payload = action.split(":", 1)[1]
        card_segment, ability_key = payload.split(":", 1)
        card_id = int(card_segment)
        if "->" in ability_key:
            ability_key, target_spec = ability_key.split("->", 1)
            if target_spec.startswith("player:"):
                target_id = int(target_spec.split(":", 1)[1])
                target_text = _player_label(game, target_id)
            elif target_spec.startswith("card:"):
                target_id = int(target_spec.split(":", 1)[1])
                target_text = _card_label(game, target_id)
            else:
                target_text = target_spec
            return f"Activate {ability_key} on {_card_label(game, card_id)} targeting {target_text}"
        return f"Activate {ability_key} on {_card_label(game, card_id)}"
    if action.startswith("attack:"):
        ids_segment = action.split(":", 1)[1]
        if not ids_segment:
            return "Declare no attackers"
        attacker_ids = [int(token) for token in ids_segment.split(",") if token]
        attackers = ", ".join(_card_label(game, card_id) for card_id in attacker_ids)
        return f"Attack with {attackers}"
    if action.startswith("block:"):
        assignments = action.split(":", 1)[1]
        if not assignments:
            return "Declare no blocks"
        parts: List[str] = []
        for segment in assignments.split(";"):
            if not segment:
                continue
            attacker_str, blockers_str = segment.split("->", 1)
            attacker_id = int(attacker_str)
            blocker_ids = [int(token) for token in blockers_str.split(",") if token]
            blockers = ", ".join(_card_label(game, card_id) for card_id in blocker_ids)
            parts.append(f"{_card_label(game, attacker_id)} blocked by {blockers}")
        return "; ".join(parts)
    return action


def _print_action_space(game, actions: Iterable[str]) -> None:
    actions = list(actions)
    if not actions:
        print("    Legal actions: (none)")
        return
    print("    Legal actions:")
    for idx, action in enumerate(actions, start=1):
        description = _describe_action(game, action)
        pretty = description or action
        print(f"      [{idx:02d}] {action} -> {pretty}")


def _load_policy(path: str, obs_dim: int, action_dim: int, encoder) -> RecurrentSelfPlayPolicy:
    policy = RecurrentSelfPlayPolicy(obs_dim, action_dim, encoder=encoder).to(DEVICE)
    state = torch.load(path, map_location=DEVICE)
    if isinstance(state, dict) and "policy_state" in state:
        policy.load_state_dict(state["policy_state"])
    else:
        policy.load_state_dict(state)
    policy.eval()
    return policy


def run_inference(
    policy_path: str,
    episodes: int,
    seed: int,
    deterministic: bool,
    use_zone_cache: bool,
    mirror_draws: bool,
) -> None:
    random.seed(seed)
    torch.manual_seed(seed)

    env = SelfPlayEnv(seed=seed, mirror_draws=mirror_draws)
    observation, info = env.reset()
    encoder = _build_observation_encoder(use_zone_cache)
    obs_dim = encoder(observation, env.game).numel()
    action_dim = encode_action("pass").numel()
    policy = _load_policy(policy_path, obs_dim, action_dim, encoder)
    policy.reset_cache()

    for episode in range(episodes):
        if episode > 0:
            episode_seed = seed + episode
            random.seed(episode_seed)
            torch.manual_seed(episode_seed)
            observation, info = env.reset(seed=episode_seed)
            policy.reset_cache()
        print(f"=== Episode {episode + 1} ===")
        step = 0
        done = False
        last_reported_turn: int | None = None
        hidden_states: Dict[int, Tuple[torch.Tensor, torch.Tensor]] = {
            player.player_id: policy.initial_state(device=DEVICE) for player in env.game.players
        }
        while not done:
            legal_actions = list(info["legal_actions"])
            acting_player = env.game.priority_player.player_id
            h_state = hidden_states.setdefault(acting_player, policy.initial_state(device=DEVICE))
            with torch.no_grad():
                action, _, next_state = policy.select_action(
                    observation,
                    legal_actions,
                    env.game,
                    state=h_state,
                    deterministic=deterministic,
                )
            hidden_states[acting_player] = next_state
            description = _describe_action(env.game, action)
            if not description:
                observation, reward, terminated, truncated, info = env.step(action)
                done = terminated or truncated
                step += 1
                if not done:
                    next_player = env.game.priority_player.player_id
                    hidden_states.setdefault(next_player, policy.initial_state(device=DEVICE))
                continue
            phase = env.game.phase_handler.current_phase.name
            turn = env.game.phase_handler.turn_number
            if turn != last_reported_turn:
                print(f"--- Turn {turn} Status: {_format_turn_status(env.game)}")
                _print_action_space(env.game, legal_actions)
                last_reported_turn = turn
            priority_player = env.game.priority_player
            priority_label = f"{priority_player.name} (P{priority_player.player_id})"
            print(
                f"Step {step:03d} | Turn {turn} | Phase {phase} | Priority {priority_label} -> {description}"
            )
            observation, reward, terminated, truncated, info = env.step(action)
            done = terminated or truncated
            step += 1
            if not done:
                next_player = env.game.priority_player.player_id
                hidden_states.setdefault(next_player, policy.initial_state(device=DEVICE))
        winner = env.game.winner
        if winner is not None:
            print(f"Winner: {_player_label(env.game, winner)}\n")
        else:
            print("Game ended without a winner.\n")
    env.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Run a trained LSTM self-play policy and print actions.")
    parser.add_argument(
        "--policy",
        default="self_play_policy_lstm.pt",
        help="Path to the trained LSTM policy file.",
    )
    parser.add_argument("--episodes", type=int, default=1, help="Number of self-play episodes to run.")
    parser.add_argument("--seed", type=int, default=7, help="Base random seed for the episodes.")
    parser.add_argument(
        "--deterministic",
        action="store_true",
        help="Use the highest-probability action instead of sampling.",
    )
    parser.add_argument(
        "--cache-zone-embeddings",
        action="store_true",
        help="Cache per-zone card tensors to speed up inference when state changes are small.",
    )
    parser.add_argument(
        "--mirror-draws",
        action="store_true",
        help="Force both libraries to share the post-shuffle order so mirrored draws occur for all seeds.",
    )
    args = parser.parse_args()
    run_inference(
        args.policy,
        args.episodes,
        args.seed,
        args.deterministic,
        args.cache_zone_embeddings,
        args.mirror_draws,
    )


if __name__ == "__main__":
    main()
