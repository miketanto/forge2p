import sys
import os

# Add src to path
sys.path.append(os.path.join(os.path.dirname(__file__), '../src'))

from forge.game.game import Game
from forge.game.player import Player
from forge.game.card import Card
from forge.game.enums import ZoneType

def verify_keywords():
    print("Verifying Keywords...")
    game = Game()
    p1 = Player("P1")
    p2 = Player("P2")
    game.add_player(p1)
    game.add_player(p2)
    
    # 1. Flying
    print("\n--- Testing Flying ---")
    flyer = Card(1, "Flyer", "1U", {"Creature"}, keywords={"Flying"}, owner=p1)
    ground = Card(2, "Ground", "1G", {"Creature"}, owner=p2)
    reach = Card(3, "Reach", "1G", {"Creature"}, keywords={"Reach"}, owner=p2)
    
    p1.zones[ZoneType.BATTLEFIELD].add_card(flyer)
    p2.zones[ZoneType.BATTLEFIELD].add_card(ground)
    p2.zones[ZoneType.BATTLEFIELD].add_card(reach)
    
    game.game_action.declare_attacker(flyer)
    
    can_block_ground = game.combat.can_block(flyer, ground)
    can_block_reach = game.combat.can_block(flyer, reach)
    
    print(f"Flyer vs Ground: Can Block = {can_block_ground} (Expected False)")
    print(f"Flyer vs Reach: Can Block = {can_block_reach} (Expected True)")
    
    if not can_block_ground and can_block_reach:
        print("Flying/Reach Verification: PASSED")
    else:
        print("Flying/Reach Verification: FAILED")

    # 2. Vigilance
    print("\n--- Testing Vigilance ---")
    vigilant = Card(4, "Vigilant", "1W", {"Creature"}, keywords={"Vigilance"}, owner=p1)
    p1.zones[ZoneType.BATTLEFIELD].add_card(vigilant)
    
    print(f"Initial Tapped State: {vigilant.is_tapped}")
    game.game_action.declare_attacker(vigilant)
    print(f"After Attack Tapped State: {vigilant.is_tapped}")
    
    if not vigilant.is_tapped:
        print("Vigilance Verification: PASSED")
    else:
        print("Vigilance Verification: FAILED")

    # 3. Deathtouch
    print("\n--- Testing Deathtouch ---")
    deathtouch = Card(5, "Deathtouch", "1B", {"Creature"}, power=1, toughness=1, keywords={"Deathtouch"}, owner=p1)
    wall = Card(6, "Wall", "1W", {"Creature"}, power=0, toughness=5, owner=p2)
    
    p1.zones[ZoneType.BATTLEFIELD].add_card(deathtouch)
    p2.zones[ZoneType.BATTLEFIELD].add_card(wall)
    
    # Reset combat
    game.combat.reset()
    game.game_action.declare_attacker(deathtouch)
    game.combat.declare_blocker(wall, deathtouch)
    
    print(f"Wall Toughness: {wall.toughness}")
    print(f"Deathtouch Power: {deathtouch.power}")
    
    game.phase_handler.resolve_combat_damage()
    
    print(f"Wall Damage: {wall.damage}")
    print(f"Wall Received Deathtouch Damage: {wall.received_deathtouch_damage}")
    
    died = game.game_action.check_state_effects()
    print(f"Wall Died: {died}")
    
    if died and wall in p2.zones[ZoneType.GRAVEYARD].cards:
        print("Deathtouch Verification: PASSED")
    else:
        print("Deathtouch Verification: FAILED")

    # 4. Indestructible
    print("\n--- Testing Indestructible ---")
    indestructible = Card(7, "Indestructible", "1W", {"Creature"}, power=2, toughness=2, keywords={"Indestructible"}, owner=p1)
    p1.zones[ZoneType.BATTLEFIELD].add_card(indestructible)
    
    # Deal lethal damage
    indestructible.damage = 2
    print(f"Indestructible Creature Damage: {indestructible.damage}, Toughness: {indestructible.toughness}")
    
    died = game.game_action.check_state_effects()
    print(f"Creature Died: {died}")
    
    if not died and indestructible in p1.zones[ZoneType.BATTLEFIELD].cards:
        print("Indestructible Verification: PASSED")
    else:
        print("Indestructible Verification: FAILED")

if __name__ == "__main__":
    verify_keywords()
