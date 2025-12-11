import unittest
import sys
import os

# Add src to path
sys.path.append(os.path.join(os.path.dirname(__file__), '../src'))

from forge.game.game import Game
from forge.game.player import Player
from forge.game.card_factory import CardFactory
from forge.game.enums import ZoneType

class TestAdvancedCombat(unittest.TestCase):
    def setUp(self):
        self.game = Game()
        self.player1 = Player("Attacker")
        self.player2 = Player("Defender")
        self.game.add_player(self.player1)
        self.game.add_player(self.player2)
        self.combat = self.game.combat

    def test_double_block_kill_first(self):
        # Attacker: 3/3
        attacker = CardFactory.create_card("Grizzly Bears", self.player1)
        attacker.power = 3
        attacker.toughness = 3
        
        # Blockers: 2/2 and 2/2
        blocker1 = CardFactory.create_card("Grizzly Bears", self.player2)
        blocker2 = CardFactory.create_card("Grizzly Bears", self.player2)
        
        self.combat.declare_attacker(attacker)
        self.combat.declare_blocker(blocker1, attacker)
        self.combat.declare_blocker(blocker2, attacker)
        
        # Order: blocker1 then blocker2
        self.combat.order_blockers(attacker, [blocker1, blocker2])
        
        # Resolve damage
        self.game.phase_handler.resolve_combat_damage()
        
        # Attacker deals 2 to blocker1 (lethal) and 1 to blocker2
        self.assertEqual(blocker1.damage, 2)
        self.assertEqual(blocker2.damage, 1)
        
        # Blockers deal 2+2=4 to attacker
        self.assertEqual(attacker.damage, 4)

    def test_double_block_insufficient_power(self):
        # Attacker: 1/3
        attacker = CardFactory.create_card("Grizzly Bears", self.player1)
        attacker.power = 1
        attacker.toughness = 3
        
        # Blockers: 2/2 and 2/2
        blocker1 = CardFactory.create_card("Grizzly Bears", self.player2)
        blocker2 = CardFactory.create_card("Grizzly Bears", self.player2)
        
        self.combat.declare_attacker(attacker)
        self.combat.declare_blocker(blocker1, attacker)
        self.combat.declare_blocker(blocker2, attacker)
        
        # Order: blocker1 then blocker2
        self.combat.order_blockers(attacker, [blocker1, blocker2])
        
        # Resolve damage
        self.game.phase_handler.resolve_combat_damage()
        
        # Attacker deals 1 to blocker1 (not lethal) and 0 to blocker2
        self.assertEqual(blocker1.damage, 1)
        self.assertEqual(blocker2.damage, 0)
        
        # Blockers deal 2+2=4 to attacker
        self.assertEqual(attacker.damage, 4)

    def test_trample_simulation(self):
        # Simulating trample logic manually since we don't have keywords yet, 
        # but checking if we can assign excess damage to last blocker.
        # Actually, our logic assigns ALL remaining damage to last blocker.
        # So if we have 1 blocker and 5 power, blocker takes 5 damage.
        
        attacker = CardFactory.create_card("Grizzly Bears", self.player1)
        attacker.power = 5
        attacker.toughness = 5
        
        blocker = CardFactory.create_card("Grizzly Bears", self.player2)
        
        self.combat.declare_attacker(attacker)
        self.combat.declare_blocker(blocker, attacker)
        
        self.game.phase_handler.resolve_combat_damage()
        
        self.assertEqual(blocker.damage, 5)

if __name__ == '__main__':
    unittest.main()
