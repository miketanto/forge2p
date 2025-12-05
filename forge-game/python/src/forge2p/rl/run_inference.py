#!/usr/bin/env python3
"""
Run inference with a trained self-play policy and print detailed game logs.
"""

import sys
import os
import torch
import numpy as np
import time

# Add the python/src directory to the path so we can import forge2p
sys.path.append(os.path.join(os.path.dirname(__file__), "../../"))

from forge2p.rl.rl_self_play import SelfPlayEnv, SimpleSelfPlayPolicy, _load_policy_state, DEVICE
from forge2p.sequential_env import SequentialForge2PEnv, InteractionState
from forge2p.zone import ZoneType
from forge2p.phase import PhaseType
from forge2p.card import Card
from forge2p.player import Player

def get_card_name(card: Card) -> str:
    return f"{card.name} (#{card.card_id})"

def decode_action(env: SequentialForge2PEnv, action: int) -> str:
    """
    Decode the action index into a human-readable string.
    This mirrors the logic in SequentialForge2PEnv.
    """
    if action == env.OFFSET_PASS:
        return "Pass Priority"
    
    if action == env.OFFSET_CONFIRM:
        return "Confirm (Attackers/Blockers)"
    
    if action == env.OFFSET_SELF_PLAYER:
        return "Target Self Player"
    
    if action == env.OFFSET_OPP_PLAYER:
        return "Target Opponent Player"
    
    # Hand
    if env.OFFSET_HAND <= action < env.OFFSET_HAND + env.HAND_SIZE:
        slot_idx = action - env.OFFSET_HAND
        card = env._get_hand_card(slot_idx)
        if card:
            action_type = "Hand Slot"
            if env.game.phase_handler.current_phase == PhaseType.CLEANUP:
                action_type = "Discarding"
            return f"{action_type} {slot_idx}: {get_card_name(card)}"
        return f"Hand Slot {slot_idx}: <Empty>"
        
    # My Board
    if env.OFFSET_MY_BOARD <= action < env.OFFSET_MY_BOARD + env.BOARD_SIZE:
        slot_idx = action - env.OFFSET_MY_BOARD
        card = env._get_my_board_card(slot_idx)
        if card:
            return f"My Board Slot {slot_idx}: {get_card_name(card)}"
        return f"My Board Slot {slot_idx}: <Empty>"
        
    # Opp Board
    if env.OFFSET_OPP_BOARD <= action < env.OFFSET_OPP_BOARD + env.OPP_BOARD_SIZE:
        slot_idx = action - env.OFFSET_OPP_BOARD
        card = env._get_opp_board_card(slot_idx)
        if card:
            return f"Opp Board Slot {slot_idx}: {get_card_name(card)}"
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

def run_inference(model_path: str, episodes: int = 1, seed: int = 42):
    print(f"Loading model from {model_path}...")
    
    # Initialize Environment and Policy
    env = SelfPlayEnv(seed=seed)
    policy = SimpleSelfPlayPolicy()
    policy.to(DEVICE)
    
    # Load Checkpoint
    if os.path.exists(model_path):
        _load_policy_state(model_path, policy)
        print("Model loaded successfully.")
    else:
        print(f"Error: Model file {model_path} not found.")
        return

    policy.eval()
    
    for ep in range(episodes):
        print(f"\nStarting Episode {ep+1}...")
        obs, info = env.reset(seed=seed + ep)
        policy.reset_cache()
        
        done = False
        step_count = 0
        
        while not done:
            # print_game_state(env)
            
            # Get Action from Policy
            action_mask = info["action_mask"]
            
            with torch.no_grad():
                action, log_prob = policy.select_action(obs, action_mask, env.game, deterministic=False)
            
            action_desc = decode_action(env, action)
            
            # Concise action log
            should_print = True
            if action == env.OFFSET_CONFIRM:
                should_print = False
            elif action == env.OFFSET_PASS:
                # Only print Pass if it's a Cancel (i.e. not in Neutral state)
                # We can check info["interaction_state"] if available, but info is from PREVIOUS step
                # Wait, info is returned by reset() and step().
                # In the loop, we have `info` from the previous step/reset.
                current_state = info.get("interaction_state", "NEUTRAL")
                if current_state == "NEUTRAL":
                    should_print = False
                else:
                    action_desc = "Cancel Selection"

            if should_print:
                turn = env.game.phase_handler.turn_number
                phase = env.game.phase_handler.current_phase.name
                player = env.game.priority_player.name
                print(f"[T{turn}|{phase}] {player}: {action_desc}")
            
            # Step
            obs, reward, terminated, truncated, info = env.step(action)
            done = terminated or truncated
            step_count += 1
            
            # Optional: Pause for readability
            # time.sleep(0.5)
            
        winner_id = env.game.winner
        if winner_id is not None:
            winner = env.game.player(winner_id)
            print(f"\nGame Over! Winner: {winner.name}")
        else:
            print("\nGame Over! Draw.")

if __name__ == "__main__":
    model_file = "self_play_policy.pt"
    if len(sys.argv) > 1:
        model_file = sys.argv[1]
        
    run_inference(model_file)
