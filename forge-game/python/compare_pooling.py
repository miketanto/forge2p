
import torch
from forge2p.features.observation_encoder import CardFeatureEncoder, CardTemplateVocab
from forge2p.card import Card

def compare_pooling():
    print("--- Comparing Pooling Strategies ---")
    
    # Setup
    vocab = CardTemplateVocab()
    encoder = CardFeatureEncoder(vocab)
    
    # Create Cards
    # Card A: 2/2
    card_a = Card(card_id=1, name="Bear", owner_id=1, power=2, toughness=2, types=("Creature",))
    # Card B: 2/3
    card_b = Card(card_id=2, name="Guard", owner_id=1, power=2, toughness=3, types=("Creature",))
    # Card C: 5/5 (The "Big" card that might mask max pooling)
    card_c = Card(card_id=3, name="Giant", owner_id=1, power=5, toughness=5, types=("Creature",))
    
    # Get Descriptors (Explicit features: [..., power, toughness, ...])
    # Index 1 is Power, Index 2 is Toughness (based on observation_encoder.py)
    desc_a = torch.tensor(encoder.descriptor_values(card_a))
    desc_b = torch.tensor(encoder.descriptor_values(card_b))
    desc_c = torch.tensor(encoder.descriptor_values(card_c))
    
    print(f"Card A (2/2) Toughness: {desc_a[2]:.2f}")
    print(f"Card B (2/3) Toughness: {desc_b[2]:.2f}")
    print(f"Card C (5/5) Toughness: {desc_c[2]:.2f}")
    print("-" * 30)
    
    # Define Zones
    # Zone 1: [2/2, 5/5]
    zone1 = torch.stack([desc_a, desc_c])
    # Zone 2: [2/3, 5/5]
    zone2 = torch.stack([desc_b, desc_c])
    
    # Compute Pooling
    # Max
    max1 = zone1.max(dim=0).values
    max2 = zone2.max(dim=0).values
    
    # Mean
    mean1 = zone1.mean(dim=0)
    mean2 = zone2.mean(dim=0)
    
    # Sum
    sum1 = zone1.sum(dim=0)
    sum2 = zone2.sum(dim=0)
    
    # Compare Toughness (Index 2)
    idx = 2
    print(f"Scenario: Zone 1 [2/2, 5/5] vs Zone 2 [2/3, 5/5]")
    print(f"Comparing Aggregated Toughness Feature:")
    print("-" * 30)
    
    print(f"MAX Pooling:")
    print(f"  Zone 1: {max1[idx]:.2f}")
    print(f"  Zone 2: {max2[idx]:.2f}")
    print(f"  Diff:   {abs(max1[idx] - max2[idx]):.2f} (Identical! The 5/5 masks the difference)")
    
    print(f"\nMEAN Pooling:")
    print(f"  Zone 1: {mean1[idx]:.2f}")
    print(f"  Zone 2: {mean2[idx]:.2f}")
    print(f"  Diff:   {abs(mean1[idx] - mean2[idx]):.2f} (Small difference)")
    
    print(f"\nSUM Pooling (New):")
    print(f"  Zone 1: {sum1[idx]:.2f}")
    print(f"  Zone 2: {sum2[idx]:.2f}")
    print(f"  Diff:   {abs(sum1[idx] - sum2[idx]):.2f} (Clear difference matches the raw card diff)")
    
    print("-" * 30)
    print("Conclusion: Sum pooling preserves the difference even when a larger value exists in the zone.")

if __name__ == "__main__":
    compare_pooling()
