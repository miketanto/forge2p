import unittest
import sys
import os

# Add src to path
sys.path.append(os.path.join(os.path.dirname(__file__), '../src'))

from forge.game.card_factory import CardFactory
from forge.game.player import Player

class TestCardFactory(unittest.TestCase):
    def setUp(self):
        self.player = Player("Test Player")

    def test_create_grizzly_bears(self):
        card = CardFactory.create_card("Grizzly Bears", self.player)
        
        self.assertEqual(card.name, "Grizzly Bears")
        self.assertEqual(card.mana_cost, "1G")
        self.assertIn("Creature", card.types)
        self.assertEqual(card.power, 2)
        self.assertEqual(card.toughness, 2)
        self.assertEqual(card.owner, self.player)

    def test_create_forest(self):
        card = CardFactory.create_card("Forest", self.player)
        
        self.assertEqual(card.name, "Forest")
        self.assertEqual(card.mana_cost, "")
        self.assertIn("Land", card.types)
        self.assertIn("Basic", card.types)
        self.assertIn("Forest", card.types)
        self.assertEqual(card.power, 0)
        self.assertEqual(card.toughness, 0)
        self.assertEqual(card.owner, self.player)

    def test_unknown_card(self):
        with self.assertRaises(ValueError):
            CardFactory.create_card("Black Lotus", self.player)

    def test_unique_ids(self):
        c1 = CardFactory.create_card("Grizzly Bears")
        c2 = CardFactory.create_card("Grizzly Bears")
        self.assertNotEqual(c1.id, c2.id)

if __name__ == '__main__':
    unittest.main()
