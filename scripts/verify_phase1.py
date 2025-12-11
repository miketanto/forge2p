import sys
import os

# Add src to path
sys.path.append(os.path.join(os.path.dirname(__file__), '../src'))

from forge.game.game import Game
from forge.game.player import Player
from forge.game.card_factory import CardFactory
from forge.game.enums import ZoneType

def verify_phase1():
    print("Verifying Phase 1: Mana System & Card State")
    
    game = Game()
    player = Player("Test Player")
    game.add_player(player)
    
    # 1. Play Land
    print("\n1. Testing Play Land")
    forest = CardFactory.create_card("Forest", player)
    player.zones[ZoneType.HAND].add_card(forest)
    
    print(f"Hand before: {player.zones[ZoneType.HAND].cards}")
    print(f"Battlefield before: {player.zones[ZoneType.BATTLEFIELD].cards}")
    
    success = game.game_action.play_land(forest, player)
    if success:
        print("Played Forest successfully.")
    else:
        print("Failed to play Forest.")
        
    print(f"Hand after: {player.zones[ZoneType.HAND].cards}")
    print(f"Battlefield after: {player.zones[ZoneType.BATTLEFIELD].cards}")
    
    if forest in player.zones[ZoneType.BATTLEFIELD].cards:
        print("PASS: Forest is on battlefield.")
    else:
        print("FAIL: Forest is not on battlefield.")

    # 2. Tap Land
    print("\n2. Testing Tap Land")
    print(f"Forest tapped status: {forest.is_tapped}")
    game.game_action.tap_card(forest)
    print(f"Forest tapped status after tap: {forest.is_tapped}")
    
    if forest.is_tapped:
        print("PASS: Forest is tapped.")
    else:
        print("FAIL: Forest is not tapped.")

    # 3. Add Mana (Simulating mana ability)
    print("\n3. Testing Add Mana")
    print(f"Mana pool before: {player.mana_pool}")
    # Simulate the effect of tapping Forest
    player.add_mana("G", 1)
    print(f"Mana pool after adding G: {player.mana_pool}")
    
    if player.mana_pool["G"] == 1:
        print("PASS: Green mana added.")
    else:
        print("FAIL: Green mana not added.")

    # 4. Pay Mana
    print("\n4. Testing Pay Mana")
    cost = "1G"
    # Need 1 generic and 1 Green. We have 1 Green. Need 1 more generic.
    player.add_mana("C", 1) # Add 1 colorless for generic
    print(f"Mana pool after adding C: {player.mana_pool}")
    
    can_pay = player.can_pay_mana(cost)
    print(f"Can pay {cost}? {can_pay}")
    
    if can_pay:
        player.pay_mana(cost)
        print(f"Mana pool after paying {cost}: {player.mana_pool}")
        if player.mana_pool["G"] == 0 and player.mana_pool["C"] == 0:
             print("PASS: Mana paid correctly.")
        else:
             print("FAIL: Mana not deducted correctly.")
    else:
        print("FAIL: Should be able to pay mana.")

if __name__ == "__main__":
    verify_phase1()
