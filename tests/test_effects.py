import unittest
from forge.game.game import Game
from forge.game.player import Player
from forge.game.card import Card
from forge.game.enums import ZoneType
from forge.game.effect import DrawCardEffect

class TestEffects(unittest.TestCase):
    def setUp(self):
        self.game = Game()
        self.p1 = Player("P1")
        self.game.add_player(self.p1)
        
        # Create a "Divination" card (Draw 2 cards)
        self.divination = Card(1, "Divination", "2U", {"Sorcery"}, 
                               effects=[DrawCardEffect(2)], owner=self.p1)
        
        # Add to stack directly to test resolution
        self.game.stack.add_card(self.divination)
        
        # Setup deck for drawing
        for i in range(10):
            self.p1.zones[ZoneType.LIBRARY].add_card(Card(10+i, f"Card {i}", "1"))

    def test_draw_card_effect(self):
        initial_hand_size = len(self.p1.zones[ZoneType.HAND].cards)
        
        # Resolve stack
        self.game.resolve_stack()
        
        # Check hand size increased by 2
        self.assertEqual(len(self.p1.zones[ZoneType.HAND].cards), initial_hand_size + 2)
        
        # Check card moved to graveyard
        self.assertIn(self.divination, self.p1.zones[ZoneType.GRAVEYARD].cards)
        self.assertNotIn(self.divination, self.game.stack.cards)

if __name__ == '__main__':
    unittest.main()
