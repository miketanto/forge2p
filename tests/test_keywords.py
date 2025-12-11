import unittest
import sys
import os

# Add src to path
sys.path.append(os.path.join(os.path.dirname(__file__), '../src'))

from forge.game.game import Game
from forge.game.player import Player
from forge.game.card import Card
from forge.game.enums import ZoneType, PhaseType

class TestKeywords(unittest.TestCase):
    def setUp(self):
        self.game = Game()
        self.player1 = Player("Player 1")
        self.player2 = Player("Player 2")
        self.game.add_player(self.player1)
        self.game.add_player(self.player2)
        self.game_action = self.game.game_action
        self.combat = self.game.combat
        # Setup active player
        self.game.phase_handler.active_player_index = 0

    def test_flying(self):
        flyer = Card(1, "Flyer", "1U", {"Creature"}, power=2, toughness=2, keywords={"Flying"}, owner=self.player1)
        ground = Card(2, "Ground", "1G", {"Creature"}, power=2, toughness=2, owner=self.player2)
        
        self.player1.zones[ZoneType.BATTLEFIELD].add_card(flyer)
        self.player2.zones[ZoneType.BATTLEFIELD].add_card(ground)
        
        self.game_action.declare_attacker(flyer)
        
        # Ground cannot block Flyer
        can_block = self.combat.can_block(flyer, ground)
        self.assertFalse(can_block)
        
        result = self.combat.declare_blocker(ground, flyer)
        self.assertFalse(result)

    def test_reach(self):
        flyer = Card(1, "Flyer", "1U", {"Creature"}, power=2, toughness=2, keywords={"Flying"}, owner=self.player1)
        reach = Card(2, "Reach", "1G", {"Creature"}, power=2, toughness=2, keywords={"Reach"}, owner=self.player2)
        
        self.player1.zones[ZoneType.BATTLEFIELD].add_card(flyer)
        self.player2.zones[ZoneType.BATTLEFIELD].add_card(reach)
        
        self.game_action.declare_attacker(flyer)
        
        # Reach can block Flyer
        can_block = self.combat.can_block(flyer, reach)
        self.assertTrue(can_block)
        
        result = self.combat.declare_blocker(reach, flyer)
        self.assertTrue(result)

    def test_vigilance(self):
        vigilant = Card(1, "Vigilant", "1W", {"Creature"}, power=2, toughness=2, keywords={"Vigilance"}, owner=self.player1)
        normal = Card(2, "Normal", "1G", {"Creature"}, power=2, toughness=2, owner=self.player1)
        
        self.player1.zones[ZoneType.BATTLEFIELD].add_card(vigilant)
        self.player1.zones[ZoneType.BATTLEFIELD].add_card(normal)
        
        # Declare attackers via GameAction to test tapping
        self.game_action.declare_attacker(vigilant)
        self.game_action.declare_attacker(normal)
        
        self.assertFalse(vigilant.is_tapped)
        self.assertTrue(normal.is_tapped)

    def test_deathtouch(self):
        deathtouch = Card(1, "Deathtouch", "1B", {"Creature"}, power=1, toughness=1, keywords={"Deathtouch"}, owner=self.player1)
        wall = Card(2, "Wall", "1W", {"Creature"}, power=0, toughness=5, owner=self.player2)
        
        self.player1.zones[ZoneType.BATTLEFIELD].add_card(deathtouch)
        self.player2.zones[ZoneType.BATTLEFIELD].add_card(wall)
        
        self.game_action.declare_attacker(deathtouch)
        self.combat.declare_blocker(wall, deathtouch)
        
        # Resolve damage
        self.game.phase_handler.resolve_combat_damage()
        
        # Wall should have taken 1 damage
        self.assertEqual(wall.damage, 1)
        self.assertTrue(wall.received_deathtouch_damage)
        
        # Check SBA
        died = self.game_action.check_state_effects()
        
        self.assertTrue(died)
        self.assertIn(wall, self.player2.zones[ZoneType.GRAVEYARD].cards)

    def test_indestructible(self):
        indestructible = Card(1, "Indestructible", "1W", {"Creature"}, power=2, toughness=2, keywords={"Indestructible"}, owner=self.player1)
        
        self.player1.zones[ZoneType.BATTLEFIELD].add_card(indestructible)
        
        indestructible.damage = 2
        
        died = self.game_action.check_state_effects()
        
        self.assertFalse(died)
        self.assertIn(indestructible, self.player1.zones[ZoneType.BATTLEFIELD].cards)
        
        # 0 toughness should still kill it
        indestructible.toughness = 0
        died = self.game_action.check_state_effects()
        self.assertTrue(died)
