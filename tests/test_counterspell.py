import unittest
import sys
import os

# Add src to path
sys.path.append(os.path.join(os.path.dirname(__file__), '../src'))

from forge.game.game import Game
from forge.game.player import Player
from forge.game.card_factory import CardFactory
from forge.game.enums import ZoneType, PhaseType

class TestCounterspell(unittest.TestCase):
    def setUp(self):
        self.game = Game()
        self.player1 = Player("Player 1")
        self.player2 = Player("Player 2")
        self.game.add_player(self.player1)
        self.game.add_player(self.player2)
        self.game_action = self.game.game_action
        
        self.game.phase_handler.current_phase = PhaseType.MAIN1
        self.game.phase_handler.active_player_index = 0
        self.game.phase_handler.priority_player_index = 0

    def test_counterspell(self):
        # P1 casts Grizzly Bears
        bear = CardFactory.create_card("Grizzly Bears", self.player1)
        self.player1.zones[ZoneType.HAND].add_card(bear)
        self.player1.add_mana("G", 1)
        self.player1.add_mana("C", 1) # Use C for generic
        
        self.game_action.cast_spell(bear, self.player1)
        
        # Stack: [Bear]
        self.assertEqual(len(self.game.stack), 1)
        
        # P2 casts Counterspell targeting Bear
        counter = CardFactory.create_card("Counterspell", self.player2)
        self.player2.zones[ZoneType.HAND].add_card(counter)
        self.player2.add_mana("U", 2)
        
        # Give priority to P2
        self.game.phase_handler.priority_player_index = 1
        
        # Cast Counterspell
        # We need to pass targets
        success = self.game_action.cast_spell(counter, self.player2, targets=[bear])
        self.assertTrue(success)
        
        # Stack: [Bear, Counterspell]
        self.assertEqual(len(self.game.stack), 2)
        
        # Resolve Counterspell
        # P2 passes
        self.game.phase_handler.pass_priority()
        # P1 passes -> Resolve Counterspell
        self.game.phase_handler.pass_priority()
        
        # Counterspell resolves, removes Bear from stack
        # Stack should be empty (Counterspell goes to GY, Bear goes to GY)
        self.assertEqual(len(self.game.stack), 0)
        
        self.assertIn(bear, self.player1.zones[ZoneType.GRAVEYARD].cards)
        self.assertIn(counter, self.player2.zones[ZoneType.GRAVEYARD].cards)
        self.assertNotIn(bear, self.player1.zones[ZoneType.BATTLEFIELD].cards)

    def test_counterspell_fizzle(self):
        # P1 casts Bear
        bear = CardFactory.create_card("Grizzly Bears", self.player1)
        self.player1.zones[ZoneType.HAND].add_card(bear)
        self.player1.add_mana("G", 1)
        self.player1.add_mana("C", 1)
        self.game_action.cast_spell(bear, self.player1)
        
        # P2 casts Counterspell targeting Bear
        counter = CardFactory.create_card("Counterspell", self.player2)
        self.player2.zones[ZoneType.HAND].add_card(counter)
        self.player2.add_mana("U", 2)
        self.game.phase_handler.priority_player_index = 1
        self.game_action.cast_spell(counter, self.player2, targets=[bear])
        
        # Simulate Bear being removed
        self.game.stack.remove_card(bear)
        
        # Now resolve Counterspell
        self.game.phase_handler.pass_priority() # P2 passes
        self.game.phase_handler.pass_priority() # P1 passes -> Resolve
        
        # Counterspell should fizzle (targets invalid)
        self.assertIn(counter, self.player2.zones[ZoneType.GRAVEYARD].cards)

if __name__ == '__main__':
    unittest.main()
