import sys
import os

# Add src to path
sys.path.append(os.path.join(os.path.dirname(__file__), '..', 'src'))

from forge.game.game import Game
from forge.game.player import Player
from forge.game.card_factory import CardFactory
from forge.game.enums import ZoneType, PhaseType
from forge.game.effect import DamageEffect, GainLifeEffect, CreateTokenEffect
from forge.game.target import TargetCreature

def verify_triggers_counters():
    print("Verifying Triggers and Counterspells Implementation...")
    
    game = Game()
    p1 = Player("Alice")
    p2 = Player("Bob")
    game.add_player(p1)
    game.add_player(p2)
    
    # Setup Mana
    p1.mana_pool = {"W": 20, "U": 20, "B": 20, "R": 20, "G": 20, "C": 20}
    p2.mana_pool = {"W": 20, "U": 20, "B": 20, "R": 20, "G": 20, "C": 20}
    
    game.phase_handler.current_phase = PhaseType.MAIN1
    game.phase_handler.active_player_index = 0 # Alice's turn
    game.phase_handler.priority_player_index = 0

    print("\n--- Scenario 1: Counterspell ---")
    # Alice casts Grizzly Bears
    bear = CardFactory.create_card("Grizzly Bears", p1)
    p1.zones[ZoneType.HAND].add_card(bear)
    
    print("Alice casts Grizzly Bears...")
    game.game_action.cast_spell(bear, p1)
    
    print(f"Stack: {[item.source.name for item in game.stack]}")
    
    # Bob casts Counterspell
    counter = CardFactory.create_card("Counterspell", p2)
    p2.zones[ZoneType.HAND].add_card(counter)
    
    # Give priority to Bob
    game.phase_handler.priority_player_index = 1
    
    print("Bob casts Counterspell targeting Grizzly Bears...")
    if game.game_action.cast_spell(counter, p2, targets=[bear]):
        print(f"Stack: {[item.source.name for item in game.stack]}")
        
        # Resolve Counterspell
        print("Resolving Counterspell...")
        game.resolve_stack() # Should resolve Counterspell
        
        print(f"Stack after Counterspell resolution: {[item.source.name for item in game.stack]}")
        
        if len(game.stack) == 0:
            print("SUCCESS: Stack is empty (Bears removed).")
        else:
            print("FAILURE: Stack is not empty.")
            
        if bear in p1.zones[ZoneType.GRAVEYARD].cards:
            print("SUCCESS: Grizzly Bears in Graveyard.")
        else:
            print("FAILURE: Grizzly Bears not in Graveyard.")
    else:
        print("FAILURE: Could not cast Counterspell.")

    print("\n--- Scenario 2: Holding Priority ---")
    # Alice casts Spell A, holds priority, casts Spell B
    spell_a = CardFactory.create_card("Grizzly Bears", p1)
    spell_a.name = "Spell A"
    
    # Create a custom Instant without targets
    from forge.game.card import Card
    spell_b = Card(100, "Spell B", "R", {"Instant"}, owner=p1)
    
    p1.zones[ZoneType.HAND].add_card(spell_a)
    p1.zones[ZoneType.HAND].add_card(spell_b)
    
    game.phase_handler.priority_player_index = 0
    
    print("Alice casts Spell A...")
    game.game_action.cast_spell(spell_a, p1)
    
    # Alice holds priority (implicit in our system as long as we don't call pass_priority or resolve_stack loop)
    # But we need to ensure she HAS priority.
    # cast_spell resets priority passed count but doesn't change priority player (active player keeps it usually, or rather, after casting, active player gets priority)
    # In our implementation:
    # phase_handler.priority_player_index is not changed in cast_spell, so it remains with the caster if they had it.
    
    print("Alice holds priority and casts Spell B...")
    game.game_action.cast_spell(spell_b, p1)
    
    print(f"Stack: {[item.source.name for item in game.stack]}")
    
    if len(game.stack) == 2:
        print("SUCCESS: Both spells on stack.")
        if game.stack.top.source.name == "Spell B":
             print("SUCCESS: Spell B is on top.")
    else:
        print("FAILURE: Stack count incorrect.")
        
    # Clear stack for next scenario
    game.stack.items.clear()

    print("\n--- Scenario 3: ETB Trigger (Flametongue Kavu) ---")
    kavu = CardFactory.create_card("Grizzly Bears", p1)
    kavu.name = "Flametongue Kavu"
    kavu.etb_effects = [DamageEffect(4)]
    kavu.etb_target_spec = TargetCreature()
    
    p1.zones[ZoneType.HAND].add_card(kavu)
    
    # Target dummy
    dummy = CardFactory.create_card("Grizzly Bears", p2)
    p2.zones[ZoneType.BATTLEFIELD].add_card(dummy)
    
    print("Alice casts Flametongue Kavu...")
    game.game_action.cast_spell(kavu, p1)
    
    print("Resolving Kavu...")
    game.resolve_stack() # Resolves Kavu spell
    
    if kavu in p1.zones[ZoneType.BATTLEFIELD].cards:
        print("Kavu entered battlefield.")
    
    print(f"Stack (should have trigger): {[item for item in game.stack]}")
    
    if len(game.stack) == 1 and "Ability" in str(game.stack.top):
        print("SUCCESS: ETB Trigger on stack.")
        
        # Set target for trigger manually
        trigger = game.stack.top
        trigger.ability.targets = [dummy]
        
        print("Resolving Trigger...")
        game.resolve_stack()
        
        print(f"Dummy Damage: {dummy.damage}")
        if dummy.damage == 4:
            print("SUCCESS: Dummy took 4 damage.")
        else:
            print("FAILURE: Dummy damage incorrect.")
    else:
        print("FAILURE: No trigger on stack.")

    print("\n--- Scenario 4: Cast Trigger (Ulamog) ---")
    ulamog = CardFactory.create_card("Grizzly Bears", p1)
    ulamog.name = "Ulamog"
    ulamog.on_cast_effects = [GainLifeEffect(5)]
    
    p1.zones[ZoneType.HAND].add_card(ulamog)
    p1.life = 20
    
    print("Alice casts Ulamog...")
    game.game_action.cast_spell(ulamog, p1)
    
    print(f"Stack: {[item for item in game.stack]}")
    
    # Expect Trigger on top, Ulamog below
    if len(game.stack) == 2:
        top = game.stack.top
        if "Ability" in str(top):
            print("SUCCESS: Cast Trigger is on top.")
            
            print("Resolving Trigger...")
            game.resolve_stack()
            
            print(f"Alice Life: {p1.life}")
            if p1.life == 25:
                print("SUCCESS: Alice gained 5 life.")
            else:
                print("FAILURE: Life gain failed.")
                
            print(f"Stack after trigger: {[item.source.name for item in game.stack]}")
        else:
            print("FAILURE: Top of stack is not Ability.")
    else:
        print("FAILURE: Stack count incorrect.")
        
    # Clear stack
    game.stack.items.clear()

    print("\n--- Scenario 5: Dies Trigger (Thragtusk) ---")
    thragtusk = CardFactory.create_card("Grizzly Bears", p1)
    thragtusk.name = "Thragtusk"
    thragtusk.ltb_effects = [CreateTokenEffect("Beast", 3, 3, ["G"], ["Creature", "Beast"])]
    
    p1.zones[ZoneType.BATTLEFIELD].add_card(thragtusk)
    print("Thragtusk is on Battlefield.")
    
    print("Destroying Thragtusk (Move to Graveyard)...")
    game.game_action.change_zone(thragtusk, p1.zones[ZoneType.BATTLEFIELD], p1.zones[ZoneType.GRAVEYARD])
    
    print(f"Stack: {[item for item in game.stack]}")
    
    if len(game.stack) == 1 and "Ability" in str(game.stack.top):
        print("SUCCESS: Dies Trigger on stack.")
        
        print("Resolving Trigger...")
        game.resolve_stack()
        
        # Check for token
        tokens = [c for c in p1.zones[ZoneType.BATTLEFIELD].cards if c.name == "Beast"]
        if tokens:
            print(f"SUCCESS: Beast Token created ({tokens[0].power}/{tokens[0].toughness}).")
        else:
            print("FAILURE: No token created.")
    else:
        print("FAILURE: No trigger on stack.")

if __name__ == "__main__":
    verify_triggers_counters()
