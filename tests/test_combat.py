import unittest
import sys
import os

# Add src to path
sys.path.append(os.path.join(os.path.dirname(__file__), '../src'))

from forge.game.game import Game
from forge.game.player import Player
from forge.game.card_factory import CardFactory
from forge.game.enums import PhaseType, ZoneType

class TestCombat(unittest.TestCase):
    def setUp(self):
        self.game = Game()
        self.p1 = Player("P1", life=20)
        self.p2 = Player("P2", life=20)
        self.game.add_player(self.p1)
        self.game.add_player(self.p2)
        
        self.attacker = CardFactory.create_card("Grizzly Bears", self.p1)
        self.blocker = CardFactory.create_card("Grizzly Bears", self.p2)
        
        self.p1.zones[ZoneType.BATTLEFIELD].add_card(self.attacker)
        self.p2.zones[ZoneType.BATTLEFIELD].add_card(self.blocker)

    def test_unblocked_attack(self):
        # Setup combat
        self.game.combat.declare_attacker(self.attacker)
        
        # Advance to damage phase
        ph = self.game.phase_handler
        ph.current_phase = PhaseType.COMBAT_DAMAGE
        ph.perform_turn_based_actions()
        
        # Check damage
        self.assertEqual(self.p2.life, 18) # 20 - 2
        self.assertEqual(self.p1.life, 20)

    def test_blocked_attack(self):
        # Setup combat
        self.game.combat.declare_attacker(self.attacker)
        self.game.combat.declare_blocker(self.blocker, self.attacker)
        
        # Advance to damage phase
        ph = self.game.phase_handler
        ph.current_phase = PhaseType.COMBAT_DAMAGE
        ph.perform_turn_based_actions()
        
        # Check damage on creatures
        self.assertEqual(self.attacker.damage, 2)
        self.assertEqual(self.blocker.damage, 2)
        
        # Check players took no damage
        self.assertEqual(self.p1.life, 20)
        self.assertEqual(self.p2.life, 20)
        
        # Check SBA (both should die)
        self.game.game_action.check_state_effects()
        
        self.assertIn(self.attacker, self.p1.zones[ZoneType.GRAVEYARD].cards)
        self.assertIn(self.blocker, self.p2.zones[ZoneType.GRAVEYARD].cards)

    def test_damage_cleanup(self):
        # Setup combat where creature survives
        weak_attacker = CardFactory.create_card("Grizzly Bears", self.p1)
        weak_attacker.power = 1 # Modify power to 1
        self.p1.zones[ZoneType.BATTLEFIELD].add_card(weak_attacker)
        
        self.game.combat.declare_attacker(weak_attacker)
        self.game.combat.declare_blocker(self.blocker, weak_attacker)
        
        # Advance to damage phase
        ph = self.game.phase_handler
        ph.current_phase = PhaseType.COMBAT_DAMAGE
        ph.perform_turn_based_actions()
        
        self.assertEqual(self.blocker.damage, 1)
        
        # Advance to Cleanup
        ph.current_phase = PhaseType.CLEANUP
        ph.perform_turn_based_actions()
        
        self.assertEqual(self.blocker.damage, 0)

if __name__ == '__main__':
    unittest.main()
