import sys
import os

# Add src to path
sys.path.append(os.path.join(os.path.dirname(__file__), '../src'))

from forge.game.game import Game
from forge.game.player import Player
from forge.game.card_factory import CardFactory
from forge.game.enums import ZoneType

def verify_phase3():
    print("Verifying Phase 3: Advanced Combat")
    
    game = Game()
    attacker_player = Player("Attacker")
    defender_player = Player("Defender")
    game.add_player(attacker_player)
    game.add_player(defender_player)
    
    # 1. Setup Scenario: 3/3 Attacker vs two 2/2 Blockers
    print("\n1. Setup Scenario")
    attacker = CardFactory.create_card("Grizzly Bears", attacker_player)
    attacker.power = 3
    attacker.toughness = 3
    
    blocker1 = CardFactory.create_card("Grizzly Bears", defender_player)
    blocker1.name = "Blocker 1"
    blocker2 = CardFactory.create_card("Grizzly Bears", defender_player)
    blocker2.name = "Blocker 2"
    
    print(f"Attacker: 3/3")
    print(f"Blockers: {blocker1.name} (2/2), {blocker2.name} (2/2)")
    
    # 2. Declare Attackers and Blockers
    print("\n2. Declare Combat")
    game.combat.declare_attacker(attacker)
    game.combat.declare_blocker(blocker1, attacker)
    game.combat.declare_blocker(blocker2, attacker)
    
    # 3. Order Blockers
    print("\n3. Order Blockers")
    # Order: Blocker 1, then Blocker 2
    game.combat.order_blockers(attacker, [blocker1, blocker2])
    print(f"Order: {[b.name for b in game.combat.damage_assignment_order[attacker]]}")
    
    # 4. Resolve Damage
    print("\n4. Resolve Damage")
    game.phase_handler.resolve_combat_damage()
    
    print(f"Blocker 1 Damage: {blocker1.damage}")
    print(f"Blocker 2 Damage: {blocker2.damage}")
    print(f"Attacker Damage: {attacker.damage}")
    
    if blocker1.damage == 2 and blocker2.damage == 1:
        print("PASS: Damage distributed correctly (2 to first, 1 to second).")
    else:
        print("FAIL: Damage distribution incorrect.")
        
    if attacker.damage == 4:
        print("PASS: Attacker took correct damage (4).")
    else:
        print("FAIL: Attacker damage incorrect.")

if __name__ == "__main__":
    verify_phase3()
