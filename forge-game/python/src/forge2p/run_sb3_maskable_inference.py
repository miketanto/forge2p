#!/usr/bin/env python3
"""Run a trained SB3 MaskablePPO policy and print detailed game logs."""

from __future__ import annotations

import argparse
import random
from typing import Dict, List

import numpy as np
import torch
from torch.distributions.distribution import Distribution

# Disable strict simplex validation because MaskablePPO masks introduce exact zeros.
Distribution.set_default_validate_args(False)

try:  # pragma: no cover - optional dependency
    from sb3_contrib import MaskablePPO  # type: ignore[import-not-found]
except ImportError as exc:  # pragma: no cover
    raise ImportError("sb3-contrib must be installed to load MaskablePPO policies") from exc

from .sb3_env import Forge2PSB3Env
from .zone import ZoneType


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
    if action.startswith("tap-land:"):
        card_id = int(action.split(":", 1)[1])
        return f"Tap {_card_label(game, card_id)} for mana"
    if action.startswith("discard:"):
        card_id = int(action.split(":", 1)[1])
        return f"Discard {_card_label(game, card_id)}"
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


def run_episode(
    model_path: str,
    episodes: int,
    seed: int,
    deterministic: bool,
) -> None:
    model = MaskablePPO.load(model_path)

    env = Forge2PSB3Env(seed=seed)
    rng = random.Random(seed)

    for episode in range(episodes):
        episode_seed = seed + episode
        rng.seed(episode_seed)
        obs, info = env.reset(seed=episode_seed)
        print(f"=== Episode {episode + 1} ===")
        done = False
        step = 0
        last_reported_turn: int | None = None
        while not done:
            mask = env.get_action_mask()
            action, _ = model.predict(obs, deterministic=deterministic, action_masks=mask[None, :])
            if np.isscalar(action):
                action_idx = int(action)
            else:
                action_idx = int(np.asarray(action).reshape(-1)[0])
            legal_actions: List[str] = info.get("legal_actions", [])
            if legal_actions and action_idx < len(legal_actions):
                action_str = legal_actions[action_idx]
            elif legal_actions:
                action_str = legal_actions[0]
                action_idx = 0
            else:
                action_str = "pass"
                action_idx = 0
            description = _describe_action(env.game, action_str)
            if description:
                phase = env.game.phase_handler.current_phase.name
                turn = env.game.phase_handler.turn_number
                if turn != last_reported_turn:
                    print(f"--- Turn {turn} Status: {_format_turn_status(env.game)}")
                    last_reported_turn = turn
                priority_player = env.game.priority_player
                priority_label = f"{priority_player.name} (P{priority_player.player_id})"
                print(
                    f"Step {step:03d} | Turn {turn} | Phase {phase} | Priority {priority_label} -> {description}"
                )
            obs, reward, terminated, truncated, info = env.step(action_idx)
            done = terminated or truncated
            step += 1
        winner = env.game.winner
        if winner is not None:
            print(f"Winner: {_player_label(env.game, winner)}\n")
        else:
            print("Game ended without a winner.\n")

    env.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Run a MaskablePPO policy and print Forge game logs.")
    parser.add_argument("--policy", type=str, default="maskable_ppo_forge.zip", help="Path to the SB3 policy.")
    parser.add_argument("--episodes", type=int, default=1, help="Number of episodes to run.")
    parser.add_argument("--seed", type=int, default=7, help="Random seed for episode generation.")
    parser.add_argument("--deterministic", action="store_true", help="Use deterministic actions during inference.")
    args = parser.parse_args()

    torch.set_grad_enabled(False)
    run_episode(args.policy, args.episodes, args.seed, args.deterministic)


if __name__ == "__main__":
    main()
