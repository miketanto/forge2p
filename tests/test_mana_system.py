import unittest
import sys
import os

# Add src to path
sys.path.append(os.path.join(os.path.dirname(__file__), '../src'))

from forge.game.player import Player
from forge.game.card import Card

class TestManaSystem(unittest.TestCase):
    def setUp(self):
        self.player = Player("Test Player")

    def test_initial_mana_pool(self):
        for color in ["W", "U", "B", "R", "G", "C"]:
            self.assertEqual(self.player.mana_pool[color], 0)

    def test_add_mana(self):
        self.player.add_mana("G", 1)
        self.assertEqual(self.player.mana_pool["G"], 1)
        self.player.add_mana("R", 2)
        self.assertEqual(self.player.mana_pool["R"], 2)

    def test_parse_mana_cost(self):
        cost = "1G"
        parsed = self.player._parse_mana_cost(cost)
        self.assertEqual(parsed["Generic"], 1)
        self.assertEqual(parsed["G"], 1)
        
        cost = "2RR"
        parsed = self.player._parse_mana_cost(cost)
        self.assertEqual(parsed["Generic"], 2)
        self.assertEqual(parsed["R"], 2)

        cost = "10U"
        parsed = self.player._parse_mana_cost(cost)
        self.assertEqual(parsed["Generic"], 10)
        self.assertEqual(parsed["U"], 1)

    def test_can_pay_mana(self):
        self.player.add_mana("G", 2)
        self.assertTrue(self.player.can_pay_mana("1G"))
        self.assertFalse(self.player.can_pay_mana("1R"))
        self.assertFalse(self.player.can_pay_mana("3G"))

    def test_pay_mana(self):
        self.player.add_mana("G", 2)
        self.assertTrue(self.player.pay_mana("1G"))
        self.assertEqual(self.player.mana_pool["G"], 0)
        
        self.player.add_mana("R", 1)
        self.assertFalse(self.player.pay_mana("1U"))
        self.assertEqual(self.player.mana_pool["R"], 1)

    def test_card_tap_untap(self):
        card = Card(1, "Test Card")
        self.assertFalse(card.is_tapped)
        card.tap()
        self.assertTrue(card.is_tapped)
        card.untap()
        self.assertFalse(card.is_tapped)
