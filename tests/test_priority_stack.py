import unittest
import sys
import os

# Add src to path
sys.path.append(os.path.join(os.path.dirname(__file__), '../src'))

from forge.game.game import Game
from forge.game.player import Player
from forge.game.card_factory import CardFactory
from forge.game.enums import ZoneType, PhaseType
from forge.game.stack import SpellStackObject

class TestPriorityAndStack(unittest.TestCase):
    def setUp(self):
        self.game = Game()
        self.player1 = Player("Player 1")
        self.player2 = Player("Player 2")
        self.game.add_player(self.player1)
        self.game.add_player(self.player2)
        self.game_action = self.game.game_action
        
        # Setup Main Phase
        self.game.phase_handler.current_phase = PhaseType.MAIN1
        self.game.phase_handler.active_player_index = 0
        self.game.phase_handler.priority_player_index = 0

    def test_hold_priority(self):
        # Player 1 casts a spell, holds priority, casts another (Instant)
        
        # Create cards
        spell1 = CardFactory.create_card("Grizzly Bears", self.player1) # Creature
        spell2 = CardFactory.create_card("Lightning Bolt", self.player1) # Instant
        
        self.player1.zones[ZoneType.HAND].add_card(spell1)
        self.player1.zones[ZoneType.HAND].add_card(spell2)
        
        self.player1.add_mana("G", 1)
        self.player1.add_mana("C", 1)
        self.player1.add_mana("R", 1)
        
        # Cast Spell 1
        success1 = self.game_action.cast_spell(spell1, self.player1)
        self.assertTrue(success1)
        
        # Priority should still be with Player 1 (active player gets priority after casting)
        self.assertEqual(self.game.phase_handler.priority_player_index, 0)
        self.assertEqual(self.game.phase_handler.priority_passed_count, 0)
        
        # Stack should have 1 item
        self.assertEqual(len(self.game.stack), 1)
        
        # Cast Spell 2 (Instant)
        # Lightning Bolt requires a target
        success2 = self.game_action.cast_spell(spell2, self.player1, targets=[self.player2])
        self.assertTrue(success2)
        
        # Stack should have 2 items
        self.assertEqual(len(self.game.stack), 2)
        self.assertEqual(self.game.stack.top.card.name, "Lightning Bolt")
        
    def test_priority_passing_resolution(self):
        # Cast a spell
        spell = CardFactory.create_card("Grizzly Bears", self.player1)
        self.player1.zones[ZoneType.HAND].add_card(spell)
        self.player1.add_mana("G", 1)
        self.player1.add_mana("C", 1)
        
        self.game_action.cast_spell(spell, self.player1)
        
        # P1 passes
        self.game.phase_handler.pass_priority()
        self.assertEqual(self.game.phase_handler.priority_player_index, 1)
        self.assertEqual(self.game.phase_handler.priority_passed_count, 1)
        
        # P2 passes -> Resolve
        self.game.phase_handler.pass_priority()
        
        # Stack should be empty (resolved)
        self.assertEqual(len(self.game.stack), 0)
        self.assertIn(spell, self.player1.zones[ZoneType.BATTLEFIELD].cards)
        
        # Priority resets to active player (P1)
        self.assertEqual(self.game.phase_handler.priority_player_index, 0)
        self.assertEqual(self.game.phase_handler.priority_passed_count, 0)

    def test_phase_change_only_when_empty(self):
        # Cast a spell
        spell = CardFactory.create_card("Grizzly Bears", self.player1)
        self.player1.zones[ZoneType.HAND].add_card(spell)
        self.player1.add_mana("G", 1)
        self.player1.add_mana("C", 1)
        
        self.game_action.cast_spell(spell, self.player1)
        
        # P1 passes
        self.game.phase_handler.pass_priority()
        # P2 passes -> Resolve
        self.game.phase_handler.pass_priority()
        
        # Stack empty, priority reset
        self.assertEqual(len(self.game.stack), 0)
        self.assertEqual(self.game.phase_handler.current_phase, PhaseType.MAIN1)
        
        # Now P1 passes again (empty stack)
        self.game.phase_handler.pass_priority()
        # P2 passes again (empty stack) -> Next Phase
        self.game.phase_handler.pass_priority()
        
        self.assertEqual(self.game.phase_handler.current_phase, PhaseType.COMBAT_BEGIN)

if __name__ == '__main__':
    unittest.main()
