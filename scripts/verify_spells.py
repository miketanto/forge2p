import sys
import os

# Add src to path
sys.path.append(os.path.join(os.path.dirname(__file__), '..', 'src'))

from forge.game.game import Game
from forge.game.player import Player
from forge.game.card import Card
from forge.game.enums import ZoneType, PhaseType
from forge.game.effect import DamageEffect, BuffEffect, DrawCardEffect
from forge.game.target import TargetPlayer, TargetCreature

def verify_spells():
    print("Verifying Spells Implementation...")
    
    game = Game()
    p1 = Player("Alice")
    p2 = Player("Bob")
    game.add_player(p1)
    game.add_player(p2)
    
    # Setup Mana
    p1.mana_pool = {"W": 10, "U": 10, "B": 10, "R": 10, "G": 10, "C": 10}
    p2.mana_pool = {"W": 10, "U": 10, "B": 10, "R": 10, "G": 10, "C": 10}
    
    # Create Cards
    bolt = Card(1, "Lightning Bolt", "R", {"Instant"}, 
                effects=[DamageEffect(3)], target_spec=TargetPlayer(), owner=p1)
    
    growth = Card(2, "Giant Growth", "G", {"Instant"}, 
                  effects=[BuffEffect(3, 3)], target_spec=TargetCreature(), owner=p1)
                  
    divination = Card(3, "Divination", "2U", {"Sorcery"}, 
                      effects=[DrawCardEffect(2)], owner=p1)
                      
    bear = Card(4, "Grizzly Bears", "1G", {"Creature"}, power=2, toughness=2, owner=p2)
    
    # Add cards to zones
    p1.zones[ZoneType.HAND].add_card(bolt)
    p1.zones[ZoneType.HAND].add_card(growth)
    p1.zones[ZoneType.HAND].add_card(divination)
    p2.zones[ZoneType.BATTLEFIELD].add_card(bear)
    
    # Setup Game State
    game.phase_handler.current_phase = PhaseType.MAIN1
    game.phase_handler.active_player_index = 0 # Alice's turn
    game.phase_handler.priority_player_index = 0
    
    print("\n--- Scenario 1: Casting Sorcery (Divination) ---")
    print(f"Alice Hand: {[c.name for c in p1.zones[ZoneType.HAND].cards]}")
    print(f"Alice Library: {len(p1.zones[ZoneType.LIBRARY].cards)}")
    
    # Add cards to library to draw
    for i in range(5):
        p1.zones[ZoneType.LIBRARY].add_card(Card(100+i, f"Land {i}", "", {"Land"}))
        
    if game.game_action.cast_spell(divination, p1):
        print("Divination cast successfully.")
        game.resolve_stack()
        print(f"Alice Hand after resolution: {[c.name for c in p1.zones[ZoneType.HAND].cards]}")
        if len(p1.zones[ZoneType.HAND].cards) == 4: # Bolt, Growth, +2 drawn
            print("SUCCESS: Drawn 2 cards.")
        else:
            print("FAILURE: Did not draw 2 cards.")
    else:
        print("FAILURE: Could not cast Divination.")
        
    print("\n--- Scenario 2: Casting Instant (Lightning Bolt) on Player ---")
    print(f"Bob Life: {p2.life}")
    
    if game.game_action.cast_spell(bolt, p1, targets=[p2]):
        print("Lightning Bolt cast successfully targeting Bob.")
        game.resolve_stack()
        print(f"Bob Life after resolution: {p2.life}")
        if p2.life == 17:
            print("SUCCESS: Bob took 3 damage.")
        else:
            print("FAILURE: Bob did not take correct damage.")
    else:
        print("FAILURE: Could not cast Lightning Bolt.")
        
    print("\n--- Scenario 3: Casting Instant (Giant Growth) on Creature ---")
    print(f"Bear P/T: {bear.power}/{bear.toughness}")
    
    if game.game_action.cast_spell(growth, p1, targets=[bear]):
        print("Giant Growth cast successfully targeting Bear.")
        game.resolve_stack()
        print(f"Bear P/T after resolution: {bear.power}/{bear.toughness}")
        if bear.power == 5 and bear.toughness == 5:
            print("SUCCESS: Bear got +3/+3.")
        else:
            print("FAILURE: Bear did not get buffed.")
    else:
        print("FAILURE: Could not cast Giant Growth.")

    print("\n--- Scenario 4: Stack Interaction - Save Creature (Bolt then Growth) ---")
    # Reset/Create new cards
    bear2 = Card(5, "Bear 2", "1G", {"Creature"}, power=2, toughness=2, owner=p2)
    p2.zones[ZoneType.BATTLEFIELD].add_card(bear2)
    
    bolt2 = Card(6, "Lightning Bolt 2", "R", {"Instant"}, 
                 effects=[DamageEffect(3)], target_spec=TargetCreature(), owner=p1) # Note: TargetCreature for Bolt here
    p1.zones[ZoneType.HAND].add_card(bolt2)
    
    growth2 = Card(7, "Giant Growth 2", "G", {"Instant"}, 
                   effects=[BuffEffect(3, 3)], target_spec=TargetCreature(), owner=p2)
    p2.zones[ZoneType.HAND].add_card(growth2)
    
    print(f"Bear 2 P/T: {bear2.power}/{bear2.toughness}")
    
    # 1. Alice casts Bolt on Bear 2
    if game.game_action.cast_spell(bolt2, p1, targets=[bear2]):
        print("Alice casts Lightning Bolt targeting Bear 2.")
    else:
        print("FAILURE: Alice could not cast Bolt.")
        
    # 2. Bob responds with Growth on Bear 2
    # Give Bob priority
    game.phase_handler.priority_player_index = 1
    if game.game_action.cast_spell(growth2, p2, targets=[bear2]):
        print("Bob responds with Giant Growth targeting Bear 2.")
    else:
        print("FAILURE: Bob could not cast Growth.")
        
    print(f"Stack size: {len(game.stack.cards)}")
    
    # Resolve Growth
    game.resolve_stack()
    print(f"After Growth resolves - Bear 2 P/T: {bear2.power}/{bear2.toughness}")
    
    # Resolve Bolt
    game.resolve_stack()
    print(f"After Bolt resolves - Bear 2 Damage: {bear2.damage}")
    
    if bear2.power == 5 and bear2.toughness == 5 and bear2.damage == 3:
        print("SUCCESS: Bear 2 survived as 5/5 with 3 damage.")
    else:
        print("FAILURE: Bear 2 state incorrect.")
        
    print("\n--- Scenario 5: Stack Interaction - Kill Creature (Growth then Bolt) ---")
    # Reset/Create new cards
    bear3 = Card(8, "Bear 3", "1G", {"Creature"}, power=2, toughness=2, owner=p2)
    p2.zones[ZoneType.BATTLEFIELD].add_card(bear3)
    
    bolt3 = Card(9, "Lightning Bolt 3", "R", {"Instant"}, 
                 effects=[DamageEffect(3)], target_spec=TargetCreature(), owner=p1)
    p1.zones[ZoneType.HAND].add_card(bolt3)
    
    growth3 = Card(10, "Giant Growth 3", "G", {"Instant"}, 
                   effects=[BuffEffect(3, 3)], target_spec=TargetCreature(), owner=p2)
    p2.zones[ZoneType.HAND].add_card(growth3)
    
    print(f"Bear 3 P/T: {bear3.power}/{bear3.toughness}")
    
    # 1. Bob casts Growth on Bear 3
    game.phase_handler.priority_player_index = 1
    if game.game_action.cast_spell(growth3, p2, targets=[bear3]):
        print("Bob casts Giant Growth targeting Bear 3.")
    else:
        print("FAILURE: Bob could not cast Growth.")
        
    # 2. Alice responds with Bolt on Bear 3
    game.phase_handler.priority_player_index = 0
    if game.game_action.cast_spell(bolt3, p1, targets=[bear3]):
        print("Alice responds with Lightning Bolt targeting Bear 3.")
    else:
        print("FAILURE: Alice could not cast Bolt.")
        
    print(f"Stack size: {len(game.stack.cards)}")
    
    # Resolve Bolt
    game.resolve_stack()
    print(f"After Bolt resolves - Bear 3 Damage: {bear3.damage}")
    
    # Check SBA (Death)
    game.game_action.check_state_effects()
    if bear3 in p2.zones[ZoneType.GRAVEYARD].cards:
        print("Bear 3 died (moved to graveyard).")
    else:
        print("FAILURE: Bear 3 did not die.")
        
    # Resolve Growth (should fizzle)
    game.resolve_stack()
    print(f"After Growth resolves (should fizzle) - Bear 3 P/T: {bear3.power}/{bear3.toughness}")
    
    if bear3.power == 2 and bear3.toughness == 2:
        print("SUCCESS: Bear 3 died and Growth fizzled.")
    else:
        print("FAILURE: Bear 3 state incorrect (Growth might have applied).")

if __name__ == "__main__":
    verify_spells()
