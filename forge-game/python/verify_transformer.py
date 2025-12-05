
import torch
from forge2p.features.observation_encoder import ObservationEncoder, CardTemplateVocab
from forge2p.phase import PhaseType

def test_transformer_encoder():
    print("Testing Transformer Zone Encoder...")
    vocab = CardTemplateVocab()
    phase_order = PhaseType.default_sequence()
    zone_capacities = {"HAND": 10.0, "BATTLEFIELD": 10.0}
    
    # Initialize with Transformer
    encoder = ObservationEncoder(
        card_vocab=vocab,
        starting_life=20,
        phase_order=phase_order,
        zone_capacities=zone_capacities,
        card_embedding_dim=32,
        zone_embedding_dim=64,
        transformer_layers=1,
        transformer_heads=4
    )
    
    # Check if transformer exists in a zone encoder
    hand_encoder = encoder.zone_encoders["self_hand"]
    if hasattr(hand_encoder, "transformer") and hand_encoder.transformer is not None:
        print("SUCCESS: Transformer layer found in ZoneEncoder.")
    else:
        print("FAILURE: Transformer layer NOT found.")
        return

    # Mock observation
    card_entry = {
        "id": 1, "name": "Test", "owner": 1, "controller": 1, 
        "types": ["Creature"], "power": 2, "toughness": 2
    }
    observation = {
        "players": {
            1: {"life": 20, "mana_pool": {}, "zones": {"HAND": [card_entry, card_entry]}},
            2: {"life": 20, "mana_pool": {}, "zones": {}}
        },
        "priority_player": 1, "active_player": 1, "phase": "MAIN1", "turn": 1
    }
    
    try:
        output = encoder(observation, game=None)
        print(f"SUCCESS: Forward pass complete. Output shape: {output.shape}")
    except Exception as e:
        print(f"FAILURE: Forward pass failed: {e}")
        raise e

if __name__ == "__main__":
    test_transformer_encoder()
