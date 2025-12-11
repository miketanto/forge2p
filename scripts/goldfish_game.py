import sys
import os

# Add src to path
sys.path.append(os.path.join(os.path.dirname(__file__), '../src'))

from forge.game.game import Game
from forge.game.player import Player
from forge.game.card_factory import CardFactory
from forge.game.enums import PhaseType, ZoneType

def print_game_state(game):
    print(f"\n--- Turn {game.phase_handler.turn_count} - {game.phase_handler.current_phase.value} ---")
    for p in game.players:
        hand_size = len(p.zones[ZoneType.HAND].cards)
        battlefield = p.zones[ZoneType.BATTLEFIELD].cards
        graveyard = p.zones[ZoneType.GRAVEYARD].cards
        print(f"{p.name}: Life={p.life}, Hand={hand_size}, Board={battlefield}, GY={graveyard}")

def advance_to_phase(game, target_phase):
    while game.phase_handler.current_phase != target_phase:
        game.next_step()

def run_goldfish_simulation():
    print("Initializing Goldfish Game...")
    game = Game()
    p1 = Player("Alice")
    p2 = Player("Bob")
    game.add_player(p1)
    game.add_player(p2)

    # Setup Decks
    print("Setting up decks...")
    for _ in range(10):
        p1.zones[ZoneType.LIBRARY].add_card(CardFactory.create_card("Forest", p1))
        p1.zones[ZoneType.LIBRARY].add_card(CardFactory.create_card("Grizzly Bears", p1))
        p2.zones[ZoneType.LIBRARY].add_card(CardFactory.create_card("Forest", p2))
        p2.zones[ZoneType.LIBRARY].add_card(CardFactory.create_card("Grizzly Bears", p2))

    # Initial Draw (7 cards) - Manual for now as we don't have Mulligan phase yet
    print("Drawing opening hands...")
    for _ in range(7):
        p1.draw_card()
        p2.draw_card()

    print_game_state(game)

    # --- Turn 1: Alice ---
    print("\n>>> Turn 1: Alice")
    # Untap -> Upkeep -> Draw
    advance_to_phase(game, PhaseType.MAIN1)
    print_game_state(game)
    
    # Alice plays a Forest
    forest = next((c for c in p1.zones[ZoneType.HAND].cards if c.name == "Forest"), None)
    if forest:
        print(f"Alice plays {forest.name}")
        game.game_action.change_zone(forest, p1.zones[ZoneType.HAND], p1.zones[ZoneType.BATTLEFIELD])
    
    # End Turn
    advance_to_phase(game, PhaseType.CLEANUP)
    game.next_step() # Finish Cleanup -> Turn 2 Untap

    # --- Turn 2: Bob ---
    print("\n>>> Turn 2: Bob")
    advance_to_phase(game, PhaseType.MAIN1)
    print_game_state(game)

    # Bob plays a Forest
    forest = next((c for c in p2.zones[ZoneType.HAND].cards if c.name == "Forest"), None)
    if forest:
        print(f"Bob plays {forest.name}")
        game.game_action.change_zone(forest, p2.zones[ZoneType.HAND], p2.zones[ZoneType.BATTLEFIELD])

    # End Turn
    advance_to_phase(game, PhaseType.CLEANUP)
    game.next_step() # Finish Cleanup -> Turn 3 Untap

    # --- Turn 3: Alice ---
    print("\n>>> Turn 3: Alice")
    advance_to_phase(game, PhaseType.MAIN1)
    print_game_state(game)

    # Alice plays Forest
    forest = next((c for c in p1.zones[ZoneType.HAND].cards if c.name == "Forest"), None)
    if forest:
        print(f"Alice plays {forest.name}")
        game.game_action.change_zone(forest, p1.zones[ZoneType.HAND], p1.zones[ZoneType.BATTLEFIELD])

    # Alice casts Grizzly Bears (Manual mana check skipped for now)
    bears = next((c for c in p1.zones[ZoneType.HAND].cards if c.name == "Grizzly Bears"), None)
    if bears:
        print(f"Alice casts {bears.name}")
        game.game_action.change_zone(bears, p1.zones[ZoneType.HAND], p1.zones[ZoneType.BATTLEFIELD])

    # End Turn
    advance_to_phase(game, PhaseType.CLEANUP)
    game.next_step()

    # --- Turn 4: Bob ---
    print("\n>>> Turn 4: Bob")
    advance_to_phase(game, PhaseType.MAIN1)
    print_game_state(game)

    # Bob plays Forest
    forest = next((c for c in p2.zones[ZoneType.HAND].cards if c.name == "Forest"), None)
    if forest:
        print(f"Bob plays {forest.name}")
        game.game_action.change_zone(forest, p2.zones[ZoneType.HAND], p2.zones[ZoneType.BATTLEFIELD])

    # Bob casts Grizzly Bears
    bears = next((c for c in p2.zones[ZoneType.HAND].cards if c.name == "Grizzly Bears"), None)
    if bears:
        print(f"Bob casts {bears.name}")
        game.game_action.change_zone(bears, p2.zones[ZoneType.HAND], p2.zones[ZoneType.BATTLEFIELD])

    # End Turn
    advance_to_phase(game, PhaseType.CLEANUP)
    game.next_step()

    # --- Turn 5: Alice ---
    print("\n>>> Turn 5: Alice (Combat!)")
    advance_to_phase(game, PhaseType.COMBAT_DECLARE_ATTACKERS)
    
    # Alice attacks with Bears
    alice_bears = next((c for c in p1.zones[ZoneType.BATTLEFIELD].cards if c.name == "Grizzly Bears"), None)
    if alice_bears:
        print(f"Alice attacks with {alice_bears.name}")
        game.combat.declare_attacker(alice_bears)

    game.next_step() # To Declare Blockers

    # Bob blocks with Bears
    bob_bears = next((c for c in p2.zones[ZoneType.BATTLEFIELD].cards if c.name == "Grizzly Bears"), None)
    if bob_bears:
        print(f"Bob blocks with {bob_bears.name}")
        game.combat.declare_blocker(bob_bears, alice_bears)

    game.next_step() # To Combat Damage
    # Damage happens automatically in perform_turn_based_actions inside next_step() if we were stepping INTO it, 
    # but next_step() calls next_phase() which sets the NEW phase then performs actions.
    # So calling next_step() from Blockers moves to Damage and executes damage logic.
    
    print("Resolving Combat Damage...")
    
    # Check state effects (SBA) happens at end of next_step automatically
    
    print_game_state(game)
    
    # Verify deaths
    if alice_bears in p1.zones[ZoneType.GRAVEYARD].cards:
        print("Alice's Bears died.")
    if bob_bears in p2.zones[ZoneType.GRAVEYARD].cards:
        print("Bob's Bears died.")

    print("\nSimulation Complete.")

if __name__ == "__main__":
    run_goldfish_simulation()
