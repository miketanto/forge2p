#!/usr/bin/env python3
"""
Run inference with a trained PPO LSTM Encoder policy and print detailed game logs.
"""

import sys
import os
import torch
import argparse
import time
from typing import Dict, Tuple
from torch import Tensor

# Add the python/src directory to the path so we can import forge2p
sys.path.append(os.path.join(os.path.dirname(__file__), "../../"))

from forge2p.rl.rl_self_play import SelfPlayEnv
from forge2p.sequential_env import SequentialForge2PEnv, InteractionState
from forge2p.zone import ZoneType
from forge2p.phase import PhaseType
from forge2p.card import Card
from forge2p.rl.training.rl_self_play_ppo_lstm_encoder import (
    PPOSelfPlayEncoderConfig,
    RecurrentPPOEncoderPolicy,
    _policy_from_checkpoint,
    DEVICE
)

def get_card_name(card: Card) -> str:
    return f"{card.name} (#{card.card_id})"

def decode_action(env: SequentialForge2PEnv, action: int) -> str:
    """
    Decode the action index into a human-readable string.
    This mirrors the logic in SequentialForge2PEnv.
    """
    phase = env.game.phase_handler.current_phase
    
    if action == env.OFFSET_PASS:
        return "Pass Priority"
    
    if action == env.OFFSET_CONFIRM:
        if phase == PhaseType.DECLARE_ATTACKERS:
            return "Confirm Attackers"
        if phase == PhaseType.DECLARE_BLOCKERS:
            return "Confirm Blockers"
        return "Confirm"
    
    if action == env.OFFSET_SELF_PLAYER:
        return "Target Self Player"
    
    if action == env.OFFSET_OPP_PLAYER:
        return "Target Opponent Player"
    
    # Hand
    if env.OFFSET_HAND <= action < env.OFFSET_HAND + env.HAND_SIZE:
        slot_idx = action - env.OFFSET_HAND
        card = env._get_hand_card(slot_idx)
        if card:
            action_type = "Play/Cast"
            if phase == PhaseType.CLEANUP:
                action_type = "Discard"
            return f"{action_type} {get_card_name(card)}"
        return f"Hand Slot {slot_idx}: <Empty>"
        
    # My Board
    if env.OFFSET_MY_BOARD <= action < env.OFFSET_MY_BOARD + env.BOARD_SIZE:
        slot_idx = action - env.OFFSET_MY_BOARD
        card = env._get_my_board_card(slot_idx)
        if card:
            if env._interaction_state == InteractionState.SELECT_TARGET:
                return f"Target {get_card_name(card)}"

            action_type = "Activate"
            if phase == PhaseType.DECLARE_ATTACKERS:
                action_type = "Attack with"
            elif phase == PhaseType.DECLARE_BLOCKERS:
                action_type = "Block with"
            return f"{action_type} {get_card_name(card)}"
        return f"My Board Slot {slot_idx}: <Empty>"
        
    # Opp Board
    if env.OFFSET_OPP_BOARD <= action < env.OFFSET_OPP_BOARD + env.OPP_BOARD_SIZE:
        slot_idx = action - env.OFFSET_OPP_BOARD
        card = env._get_opp_board_card(slot_idx)
        if card:
            action_type = "Target"
            if phase == PhaseType.DECLARE_BLOCKERS:
                action_type = "Block Attacker"
            return f"{action_type} {get_card_name(card)}"
        return f"Opp Board Slot {slot_idx}: <Empty>"
        
    return f"Unknown Action {action}"

def print_game_state(env: SequentialForge2PEnv):
    game = env.game
    print("\n" + "="*60)
    print(f"Turn: {game.phase_handler.turn_number} | Phase: {game.phase_handler.current_phase.name}")
    print(f"Active Player: {game.active_player.name} | Priority: {game.priority_player.name}")
    print(f"Stack: {len(game.stack)} items")
    
    for player in game.players:
        print(f"\nPlayer: {player.name} (Life: {player.life})")
        print(f"  Mana: {player.mana_pool.as_dict()}")
        print(f"  Hand ({len(player.zone(ZoneType.HAND))}):")
        for card in player.zone(ZoneType.HAND):
            print(f"    - {get_card_name(card)}")
        
        print(f"  Battlefield:")
        board = sorted(player.zone(ZoneType.BATTLEFIELD), key=lambda c: c.card_id)
        for card in board:
            status = []
            if card.tapped: status.append("Tapped")
            if card.is_creature(): status.append(f"{card.power}/{card.toughness}")
            status_str = f" ({', '.join(status)})" if status else ""
            print(f"    - {get_card_name(card)}{status_str}")

def run_inference(checkpoint_path: str, episodes: int = 1, seed: int = 42, delay: float = 0.0):
    print(f"Loading model from {checkpoint_path}...")
    
    # Load Policy
    config = PPOSelfPlayEncoderConfig() # Use default config
    policy = _policy_from_checkpoint(config, checkpoint_path)
    policy.eval()
    
    # Initialize Environment
    env = SelfPlayEnv(seed=seed)
    
    print(f"Starting inference for {episodes} episodes...")
    
    for episode in range(episodes):
        episode_seed = seed + episode
        print(f"\n\n{'#'*20} Episode {episode + 1} (Seed: {episode_seed}) {'#'*20}")
        
        observation, info = env.reset(seed=episode_seed)
        
        # Initialize LSTM states for both players (self-play with same policy)
        hidden_states: Dict[int, Tuple[Tensor, Tensor]] = {
            player.player_id: policy.initial_state(device=DEVICE) for player in env.game.players
        }
        
        done = False
        step_count = 0
        last_phase = None
        
        while not done:
            step_count += 1
            # print_game_state(env)
            
            current_phase = env.game.phase_handler.current_phase
            if current_phase != last_phase:
                print(f"--- Phase: {current_phase.name} ---")
                last_phase = current_phase

            acting_player_id = env.game.priority_player.player_id
            action_mask = info["action_mask"]
            state = hidden_states[acting_player_id]
            
            # Select Action
            with torch.no_grad():
                action_idx, _, _, _, next_state, _ = policy.act(
                    observation,
                    action_mask,
                    env.game,
                    state,
                    acting_player_id,
                    epsilon=0.0,
                    deterministic=True, # Deterministic for inference
                )
            
            # Update hidden state
            hidden_states[acting_player_id] = next_state
            
            # Decode action
            action_desc = decode_action(env, action_idx)
            
            # Concise action log logic
            should_print = True
            if action_idx == env.OFFSET_CONFIRM:
                # Always print confirm now to see combat flow
                pass
            elif action_idx == env.OFFSET_PASS:
                current_state = info.get("interaction_state", "NEUTRAL")
                if current_state == "NEUTRAL":
                     # should_print = False # Unhide PASS to debug
                     pass
                else:
                     action_desc = "Cancel Selection"

            if should_print:
                turn = env.game.phase_handler.turn_number
                phase = env.game.phase_handler.current_phase.name
                player_name = env.game.priority_player.name
                print(f"[T{turn}|{phase}] {player_name}: {action_desc}")
            
            if delay > 0:
                time.sleep(delay)
            
            # Step Environment
            observation, _, terminated, truncated, info = env.step(action_idx)
            
            # Debug: Check combat groups in DECLARE_BLOCKERS
            if env.game.phase_handler.current_phase == PhaseType.DECLARE_BLOCKERS and current_phase != PhaseType.DECLARE_BLOCKERS:
                 print(f"DEBUG: Combat Groups: {len(env.game.combat.groups())}")
                 for g in env.game.combat.groups():
                     print(f"  - Attacker: {g.attacker.name} (#{g.attacker.card_id})")

            done = terminated or truncated
            
        winner = env.game.winner
        winner_name = env.game.player(winner).name if winner else 'Draw'
        print(f"\nGame Over! Winner: {winner_name}")
        print(f"Total Steps: {step_count}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run inference with PPO LSTM Encoder policy")
    parser.add_argument("checkpoint", type=str, help="Path to the model checkpoint (.pt file)")
    parser.add_argument("--episodes", type=int, default=1, help="Number of episodes to run")
    parser.add_argument("--seed", type=int, default=42, help="Random seed")
    parser.add_argument("--delay", type=float, default=0.0, help="Delay between steps in seconds")
    
    args = parser.parse_args()
    
    if not os.path.exists(args.checkpoint):
        print(f"Error: Checkpoint file not found at {args.checkpoint}")
        sys.exit(1)
        
    run_inference(args.checkpoint, args.episodes, args.seed, args.delay)
