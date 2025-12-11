import sys
import os

# Add src to path
sys.path.append(os.path.join(os.path.dirname(__file__), '../src'))

from forge.game.game import Game
from forge.game.player import Player
from forge.game.card import Card
from forge.game.ability import ActivatedAbility
from forge.game.effect import AddManaEffect, DamageEffect
from forge.game.target import TargetAny
from forge.game.enums import ZoneType, PhaseType

def verify_activated_abilities():
    print("Verifying Activated Abilities...")
    game = Game()
    player = Player("Test Player")
    opponent = Player("Opponent")
    opponent.life = 20
    game.add_player(player)
    game.add_player(opponent)
    game.phase_handler.active_player_index = 0
    game.phase_handler.priority_player_index = 0
    game.phase_handler.current_phase = PhaseType.MAIN1
    
    # 1. Mana Ability (Llanowar Elves style)
    print("\n--- Testing Mana Ability ---")
    elf = Card(1, "Elf", "G", {"Creature"})
    elf.owner = player
    mana_ability = ActivatedAbility(elf, [AddManaEffect({"G": 1})], cost="", tap_cost=True)
    elf.activated_abilities.append(mana_ability)
    
    player.zones[ZoneType.BATTLEFIELD].add_card(elf)
    
    print(f"Initial Mana Pool: {player.mana_pool}")
    print(f"Elf Tapped: {elf.is_tapped}")
    
    # Activate
    success = game.game_action.activate_ability(mana_ability, player)
    
    if success:
        # Resolve stack to apply effect
        # Note: Mana abilities usually don't use the stack, but for now we treat them as normal abilities
        # that resolve immediately or via stack. Our activate_ability pushes to stack.
        game.resolve_stack()
        print(f"Activation Success: {success}")
        print(f"Final Mana Pool: {player.mana_pool}")
        print(f"Elf Tapped: {elf.is_tapped}")
        
        if player.mana_pool["G"] == 1 and elf.is_tapped:
            print("Mana Ability Verification: PASSED")
        else:
            print(f"Mana Ability Verification: FAILED (Expected G=1, Got G={player.mana_pool['G']})")
    else:
        print("Activation Failed")

    # Reset for next test
    elf.untap()
    player.mana_pool = {"W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0}

    # 2. Damage Ability (Prodigal Pyromancer style)
    print("\n--- Testing Damage Ability ---")
    pyro = Card(2, "Pyromancer", "2R", {"Creature"})
    pyro.owner = player
    damage_ability = ActivatedAbility(pyro, [DamageEffect(1)], cost="", tap_cost=True, target_spec=TargetAny())
    pyro.activated_abilities.append(damage_ability)
    
    player.zones[ZoneType.BATTLEFIELD].add_card(pyro)
    
    print(f"Opponent Life: {opponent.life}")
    print(f"Pyromancer Tapped: {pyro.is_tapped}")
    
    # Activate targeting opponent
    success = game.game_action.activate_ability(damage_ability, player, targets=[opponent])
    
    if success:
        # Resolve stack
        game.resolve_stack()
        print(f"Activation Success: {success}")
        print(f"Opponent Life: {opponent.life}")
        print(f"Pyromancer Tapped: {pyro.is_tapped}")
        
        if opponent.life == 19 and pyro.is_tapped:
            print("Damage Ability Verification: PASSED")
        else:
            print("Damage Ability Verification: FAILED")
    else:
        print("Activation Failed")

if __name__ == "__main__":
    verify_activated_abilities()
