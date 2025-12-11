import sys
import os

# Add src to path
sys.path.append(os.path.join(os.path.dirname(__file__), '../src'))

from forge.game.game import Game
from forge.game.player import Player
from forge.game.card import Card
from forge.game.effect import CounterSpellEffect
from forge.game.target import TargetSpec
from forge.game.enums import ZoneType, PhaseType
from forge.game.stack import SpellStackObject

class TargetSpell(TargetSpec):
    def is_valid(self, target, game, source):
        return True

def verify_mana_leak():
    print("Verifying Mana Leak (Unless Cost)...")
    game = Game()
    player = Player("Player")
    opponent = Player("Opponent")
    game.add_player(player)
    game.add_player(opponent)
    
    # Scenario 1: Opponent casts spell, Player casts Mana Leak, Opponent CANNOT pay
    print("\n--- Scenario 1: Opponent cannot pay ---")
    
    # Give opponent priority
    game.phase_handler.priority_player_index = 1
    
    # Opponent casts a spell (e.g. Shock)
    shock = Card(1, "Shock", "R", {"Instant", "Creature"}, owner=opponent) # Using Creature to make it resolve to BF for easy checking
    opponent.zones[ZoneType.HAND].add_card(shock)
    opponent.mana_pool["R"] = 1
    
    print("Opponent casts Shock")
    success = game.game_action.cast_spell(shock, opponent)
    print(f"Cast Success: {success}")
    
    print(f"Stack size: {len(game.stack)}")
    
    # Player casts Mana Leak targeting Shock
    # Mana Leak: Counter target spell unless its controller pays 3
    mana_leak = Card(2, "Mana Leak", "1U", {"Instant"}, owner=player)
    mana_leak.effects.append(CounterSpellEffect())
    mana_leak.target_spec = TargetSpell() 
    mana_leak.unless_cost = "3"
    
    player.zones[ZoneType.HAND].add_card(mana_leak)
    player.mana_pool["U"] = 1
    player.mana_pool["Generic"] = 1
    
    # Give player priority
    game.phase_handler.priority_player_index = 0
    
    print("Player casts Mana Leak targeting Shock")
    # Pass targets to cast_spell
    success = game.game_action.cast_spell(mana_leak, player, targets=[shock])
    print(f"Cast Success: {success}")
    
    print(f"Stack size: {len(game.stack)}")
    
    # Resolve Mana Leak
    print("Resolving Stack (Mana Leak)...")
    # Stack: [Shock, Mana Leak]
    # Mana Leak resolves. Checks if Opponent can pay 3. Opponent has 0 mana.
    # Opponent cannot pay. Shock is countered.
    
    # We only resolve the top of the stack (Mana Leak)
    # game.resolve_stack() resolves EVERYTHING. We want to resolve just one item to check state.
    # But game.resolve_stack() in my implementation might resolve everything.
    # Let's check game.resolve_stack().
    
    # Assuming game.resolve_stack() resolves one item or all?
    # Usually resolve_stack resolves until empty.
    # But for verification, we can just call resolve on the top item.
    
    top_item = game.stack.top
    if top_item:
        top_item.resolve(game)
        if top_item in game.stack.items:
            game.stack.items.remove(top_item)
    
    # Check if Shock is still on stack
    stack_cards = [item.card for item in game.stack.items if isinstance(item, SpellStackObject)]
    print(f"Stack cards after Mana Leak resolution: {[c.name for c in stack_cards]}")
    
    if shock not in stack_cards:
        print("Scenario 1 Verification: PASSED (Shock countered)")
    else:
        print("Scenario 1 Verification: FAILED (Shock still on stack)")
        
    # Clear stack
    game.stack.items.clear()
    
    # Scenario 2: Opponent casts spell, Player casts Mana Leak, Opponent CAN pay
    print("\n--- Scenario 2: Opponent pays ---")
    
    # Give opponent priority
    game.phase_handler.priority_player_index = 1
    
    shock2 = Card(3, "Shock 2", "R", {"Instant", "Creature"}, owner=opponent)
    opponent.zones[ZoneType.HAND].add_card(shock2)
    opponent.mana_pool["R"] = 1
    opponent.mana_pool["Generic"] = 3 # Enough to pay
    
    print("Opponent casts Shock 2")
    success = game.game_action.cast_spell(shock2, opponent)
    print(f"Shock 2 Cast Success: {success}")
    print(f"Stack size after Shock 2: {len(game.stack)}")
    
    mana_leak2 = Card(4, "Mana Leak 2", "1U", {"Instant"}, owner=player)
    mana_leak2.effects.append(CounterSpellEffect())
    mana_leak2.target_spec = TargetSpell()
    mana_leak2.unless_cost = "3"
    mana_leak2.targets = [shock2]
    
    player.zones[ZoneType.HAND].add_card(mana_leak2)
    player.mana_pool["U"] = 1
    player.mana_pool["Generic"] = 1
    
    # Give player priority
    game.phase_handler.priority_player_index = 0
    
    print("Player casts Mana Leak 2 targeting Shock 2")
    success = game.game_action.cast_spell(mana_leak2, player, targets=[shock2])
    print(f"Cast Success: {success}")
    print(f"Stack size before resolution: {len(game.stack)}")
    
    print("Resolving Stack (Mana Leak 2)...")
    # Mana Leak 2 resolves. Opponent pays 3. Mana Leak effect prevented.
    
    top_item = game.stack.top
    if top_item:
        top_item.resolve(game)
        if top_item in game.stack.items:
            game.stack.items.remove(top_item)
    
    stack_cards = [item.card for item in game.stack.items if isinstance(item, SpellStackObject)]
    print(f"Stack cards after Mana Leak 2 resolution: {[c.name for c in stack_cards]}")
    
    if shock2 in stack_cards:
        print("Scenario 2 Verification: PASSED (Shock 2 still on stack)")
    else:
        print("Scenario 2 Verification: FAILED (Shock 2 countered)")

if __name__ == "__main__":
    verify_mana_leak()
