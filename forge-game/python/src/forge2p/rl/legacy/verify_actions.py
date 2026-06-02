
import torch
from forge2p.rl_self_play_ppo_lstm_encoder import (
    ACTION_FEATURE_DIM,
    RecurrentPPOEncoderPolicy,
    _build_observation_encoder,
)
from forge2p.game import Game
from forge2p.player import Player
from forge2p.card import Card

from forge2p.zone import ZoneType

def test_unified_actions():
    print("Testing Unified Action Embeddings...")
    
    # Setup
    embedding_dim = 32
    descriptor_dim = 16
    card_output_dim = embedding_dim + descriptor_dim  # 48
    
    base_action_dim = ACTION_FEATURE_DIM
    total_action_dim = base_action_dim + card_output_dim # 64 -> depends on descriptor size
    
    encoder = _build_observation_encoder(embedding_dim, 64, False)
    policy = RecurrentPPOEncoderPolicy(encoder, total_action_dim, use_card_action_embeddings=True)
    
    # Mock Game & Card
    player1 = Player(1, "Test1")
    player2 = Player(2, "Test2")
    player1.ensure_zones()
    player2.ensure_zones()
    game = Game([player1, player2])
    
    card = Card(card_id=100, name="Test Card", owner_id=1, types=("Creature",), power=1, toughness=1)
    player1.zone(ZoneType.HAND).add(card)
    
    # Test Actions
    actions = [
        "pass",
        "cast:100", # Should trigger card embedding lookup
        "attack:100"
    ]
    
    try:
        embeddings = policy.encode_actions(actions, game, acting_player=1)
        print(f"Embeddings shape: {embeddings.shape}")
        
        expected_shape = (len(actions), total_action_dim)
        if embeddings.shape == expected_shape:
            print("SUCCESS: Action embeddings have correct shape.")
        else:
            print(f"FAILURE: Expected shape {expected_shape}, got {embeddings.shape}")
            
        # Check if "cast:100" has non-zero card embedding part (last 32 dims)
        cast_emb = embeddings[1]
        card_part = cast_emb[-card_output_dim:]
        if torch.any(card_part != 0):
            print("SUCCESS: Card embedding detected in 'cast' action.")
        else:
            print("FAILURE: Card embedding is all zeros for 'cast' action.")
            
    except Exception as e:
        print(f"FAILURE: Action encoding failed: {e}")
        raise e

if __name__ == "__main__":
    test_unified_actions()
