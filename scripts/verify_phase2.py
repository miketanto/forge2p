import sys
import os

# Add src to path
sys.path.append(os.path.join(os.path.dirname(__file__), '../src'))

from forge.game.game import Game
from forge.game.player import Player
from forge.game.card_factory import CardFactory
from forge.game.enums import ZoneType

def verify_phase2():
    print("Verifying Phase 2: The Stack & Spell Casting")
    
    game = Game()
    player1 = Player("Player 1")
    player2 = Player("Player 2")
    game.add_player(player1)
    game.add_player(player2)
    
    # 1. Setup: Add mana and card
    print("\n1. Setup")
    card = CardFactory.create_card("Grizzly Bears", player1)
    player1.zones[ZoneType.HAND].add_card(card)
    player1.add_mana("G", 1)
    player1.add_mana("C", 1)
    print(f"Player 1 Mana: {player1.mana_pool}")
    print(f"Player 1 Hand: {player1.zones[ZoneType.HAND].cards}")
    
    # 2. Cast Spell
    print("\n2. Cast Spell")
    # Ensure Player 1 has priority (default is 0)
    print(f"Priority Player Index: {game.phase_handler.priority_player_index}")
    
    success = game.game_action.cast_spell(card, player1)
    
    if success:
        print("Spell cast successfully.")
    else:
        print("Failed to cast spell.")
        
    print(f"Stack: {game.stack.cards}")
    print(f"Player 1 Mana: {player1.mana_pool}")
    
    if card in game.stack.cards and player1.mana_pool["G"] == 0:
        print("PASS: Card is on stack and mana paid.")
    else:
        print("FAIL: Card not on stack or mana not paid.")

    # 3. Pass Priority
    print("\n3. Pass Priority")
    game.phase_handler.pass_priority()
    print(f"Priority Player Index: {game.phase_handler.priority_player_index}")
    
    if game.phase_handler.priority_player_index == 1:
        print("PASS: Priority passed to Player 2.")
    else:
        print("FAIL: Priority not passed.")

    # 4. Resolve Stack
    print("\n4. Resolve Stack")
    # Assuming both passed priority (simulated by calling resolve directly)
    game.resolve_stack()
    
    print(f"Stack: {game.stack.cards}")
    print(f"Player 1 Battlefield: {player1.zones[ZoneType.BATTLEFIELD].cards}")
    
    if card in player1.zones[ZoneType.BATTLEFIELD].cards:
        print("PASS: Creature resolved to battlefield.")
    else:
        print("FAIL: Creature did not resolve to battlefield.")

if __name__ == "__main__":
    verify_phase2()
