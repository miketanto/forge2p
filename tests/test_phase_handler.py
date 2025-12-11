import unittest
import sys
import os

# Add src to path
sys.path.append(os.path.join(os.path.dirname(__file__), '../src'))

from forge.game.game import Game
from forge.game.player import Player
from forge.game.enums import PhaseType, ZoneType
from forge.game.card import Card

class TestPhaseHandler(unittest.TestCase):
    def setUp(self):
        self.game = Game()
        self.p1 = Player("P1")
        self.p2 = Player("P2")
        self.game.add_player(self.p1)
        self.game.add_player(self.p2)
        
        # Add a card to P1's library for draw test
        self.card = Card(1, "Test Card")
        self.p1.zones[ZoneType.LIBRARY].add_card(self.card)

    def test_phase_cycle(self):
        ph = self.game.phase_handler
        self.assertEqual(ph.current_phase, PhaseType.UNTAP)
        
        # Cycle through all phases
        expected_phases = [
            PhaseType.UPKEEP,
            PhaseType.DRAW,
            PhaseType.MAIN1,
            PhaseType.COMBAT_BEGIN,
            PhaseType.COMBAT_DECLARE_ATTACKERS,
            PhaseType.COMBAT_DECLARE_BLOCKERS,
            PhaseType.COMBAT_DAMAGE,
            PhaseType.COMBAT_END,
            PhaseType.MAIN2,
            PhaseType.END_OF_TURN,
            PhaseType.CLEANUP,
            PhaseType.UNTAP # Back to start
        ]
        
        for phase in expected_phases:
            self.game.next_step()
            self.assertEqual(ph.current_phase, phase)

    def test_turn_rollover(self):
        ph = self.game.phase_handler
        self.assertEqual(ph.turn_count, 1)
        self.assertEqual(ph.active_player_index, 0)
        
        # Go to Cleanup
        while ph.current_phase != PhaseType.CLEANUP:
            self.game.next_step()
            
        # Go to next turn
        self.game.next_step()
        self.assertEqual(ph.current_phase, PhaseType.UNTAP)
        self.assertEqual(ph.turn_count, 2)
        self.assertEqual(ph.active_player_index, 1)

    def test_draw_step_action(self):
        ph = self.game.phase_handler
        
        # Advance to Draw step (Untap -> Upkeep -> Draw)
        # Note: next_step() advances phase THEN performs action.
        # So calling next_step() when in UPKEEP will move to DRAW and perform draw action.
        
        self.assertEqual(ph.current_phase, PhaseType.UNTAP)
        self.game.next_step() # UPKEEP
        self.game.next_step() # DRAW
        
        self.assertEqual(ph.current_phase, PhaseType.DRAW)
            
        # Check if card was drawn
        self.assertIn(self.card, self.p1.zones[ZoneType.HAND].cards)
        self.assertNotIn(self.card, self.p1.zones[ZoneType.LIBRARY].cards)

if __name__ == '__main__':
    unittest.main()
