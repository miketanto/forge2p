
import torch
from forge2p.features.observation_encoder import ObservationEncoder, CardTemplateVocab
from forge2p.phase import PhaseType

def test_encoder_dimensions():
    # Setup
    vocab = CardTemplateVocab()
    phase_order = PhaseType.default_sequence()
    zone_capacities = {"HAND": 10.0, "BATTLEFIELD": 10.0, "GRAVEYARD": 20.0, "LIBRARY": 60.0}
    
    encoder = ObservationEncoder(
        card_vocab=vocab,
        starting_life=20,
        phase_order=phase_order,
        zone_capacities=zone_capacities,
        card_embedding_dim=32,
        zone_embedding_dim=64
    )
    
    # Create a dummy observation
    # We need to mock enough structure for the encoder to run
    # The encoder expects a dict with 'players', 'priority_player', etc.
    
    # Mock card entry
    card_entry = {
        "id": 1,
        "name": "Test Card",
        "owner": 1,
        "controller": 1,
        "types": ["Creature"],
        "power": 2,
        "toughness": 2
    }
    
    observation = {
        "players": {
            1: {
                "life": 20,
                "mana_pool": {"W": 1},
                "zones": {
                    "HAND": [card_entry],
                    "BATTLEFIELD": [card_entry, card_entry] # 2 cards to test aggregation
                }
            },
            2: {
                "life": 20,
                "mana_pool": {},
                "zones": {}
            }
        },
        "priority_player": 1,
        "active_player": 1,
        "phase": "MAIN1",
        "turn": 1
    }
    
    # Run encoder
    try:
        output = encoder(observation, game=None) # game=None forces fallback or serialized path
        print(f"Encoder output shape: {output.shape}")
        print("Encoder ran successfully.")
    except Exception as e:
        print(f"Encoder failed with error: {e}")
        raise e

if __name__ == "__main__":
    test_encoder_dimensions()
