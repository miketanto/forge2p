import unittest
import sys
import os

# Add src to path
sys.path.append(os.path.join(os.path.dirname(__file__), '../src'))

from forge.game.game import Game
from forge.game.player import Player
from forge.game.card_factory import CardFactory
from forge.game.enums import ZoneType

class TestStackAndCasting(unittest.TestCase):
    def setUp(self):
        self.game = Game()
        self.player1 = Player("Player 1")
        self.player2 = Player("Player 2")
        self.game.add_player(self.player1)
        self.game.add_player(self.player2)
        self.game_action = self.game.game_action

    def test_cast_spell_creature(self):
        # Setup: Player 1 has a creature card and enough mana
        card = CardFactory.create_card("Grizzly Bears", self.player1)
        self.player1.zones[ZoneType.HAND].add_card(card)
        self.player1.add_mana("G", 1)
        self.player1.add_mana("C", 1)
        
        # Ensure Player 1 has priority
        self.game.phase_handler.priority_player_index = 0
        # Set phase to MAIN1 for creature spell
        from forge.game.enums import PhaseType
        self.game.phase_handler.current_phase = PhaseType.MAIN1
        
        # Action: Cast spell
        success = self.game_action.cast_spell(card, self.player1)
        
        # Assertions
        self.assertTrue(success)
        self.assertIn(card, self.game.stack.cards)
        self.assertNotIn(card, self.player1.zones[ZoneType.HAND].cards)
        self.assertEqual(self.player1.mana_pool["G"], 0)
        self.assertEqual(self.player1.mana_pool["C"], 0)

    def test_cast_spell_insufficient_mana(self):
        card = CardFactory.create_card("Grizzly Bears", self.player1)
        self.player1.zones[ZoneType.HAND].add_card(card)
        # No mana added
        
        success = self.game_action.cast_spell(card, self.player1)
        
        self.assertFalse(success)
        self.assertNotIn(card, self.game.stack.cards)
        self.assertIn(card, self.player1.zones[ZoneType.HAND].cards)

    def test_cast_spell_no_priority(self):
        card = CardFactory.create_card("Grizzly Bears", self.player1)
        self.player1.zones[ZoneType.HAND].add_card(card)
        self.player1.add_mana("G", 1)
        self.player1.add_mana("C", 1)
        
        # Give priority to Player 2
        self.game.phase_handler.priority_player_index = 1
        
        success = self.game_action.cast_spell(card, self.player1)
        
        self.assertFalse(success)
        self.assertNotIn(card, self.game.stack.cards)

    def test_resolve_stack_creature(self):
        card = CardFactory.create_card("Grizzly Bears", self.player1)
        self.game.stack.add_card(card)
        
        self.game.resolve_stack()
        
        self.assertNotIn(card, self.game.stack.cards)
        self.assertIn(card, self.player1.zones[ZoneType.BATTLEFIELD].cards)

    def test_pass_priority(self):
        self.assertEqual(self.game.phase_handler.priority_player_index, 0)
        self.game.phase_handler.pass_priority()
        self.assertEqual(self.game.phase_handler.priority_player_index, 1)
        self.game.phase_handler.pass_priority()
        self.assertEqual(self.game.phase_handler.priority_player_index, 0)

if __name__ == '__main__':
    unittest.main()
