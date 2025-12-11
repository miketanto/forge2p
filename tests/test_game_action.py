import unittest
import sys
import os

# Add src to path
sys.path.append(os.path.join(os.path.dirname(__file__), '../src'))

from forge.game.game import Game
from forge.game.player import Player
from forge.game.card_factory import CardFactory
from forge.game.enums import ZoneType

class TestGameAction(unittest.TestCase):
    def setUp(self):
        self.game = Game()
        self.player = Player("Test Player")
        self.game.add_player(self.player)
        self.game_action = self.game.game_action

    def test_change_zone(self):
        card = CardFactory.create_card("Grizzly Bears", self.player)
        hand = self.player.zones[ZoneType.HAND]
        battlefield = self.player.zones[ZoneType.BATTLEFIELD]
        
        hand.add_card(card)
        self.assertIn(card, hand.cards)
        self.assertNotIn(card, battlefield.cards)
        
        self.game_action.change_zone(card, hand, battlefield)
        
        self.assertNotIn(card, hand.cards)
        self.assertIn(card, battlefield.cards)

    def test_sba_zero_toughness(self):
        # Create a 0/0 creature (simulated by modifying a card or creating a custom one)
        # Since CardFactory doesn't have a 0/0 creature, let's make a custom one or modify one
        card = CardFactory.create_card("Grizzly Bears", self.player)
        card.toughness = 0 # Modify toughness to 0
        
        battlefield = self.player.zones[ZoneType.BATTLEFIELD]
        graveyard = self.player.zones[ZoneType.GRAVEYARD]
        
        battlefield.add_card(card)
        
        self.assertIn(card, battlefield.cards)
        self.assertNotIn(card, graveyard.cards)
        
        # Run SBA check
        died = self.game_action.check_state_effects()
        
        self.assertTrue(died)
        self.assertNotIn(card, battlefield.cards)
        self.assertIn(card, graveyard.cards)

    def test_sba_positive_toughness(self):
        card = CardFactory.create_card("Grizzly Bears", self.player)
        # Toughness is 2
        
        battlefield = self.player.zones[ZoneType.BATTLEFIELD]
        graveyard = self.player.zones[ZoneType.GRAVEYARD]
        
        battlefield.add_card(card)
        
        # Run SBA check
        died = self.game_action.check_state_effects()
        
        self.assertFalse(died)
        self.assertIn(card, battlefield.cards)
        self.assertNotIn(card, graveyard.cards)

    def test_tap_untap_action(self):
        card = CardFactory.create_card("Grizzly Bears", self.player)
        self.assertFalse(card.is_tapped)
        
        self.game_action.tap_card(card)
        self.assertTrue(card.is_tapped)
        
        self.game_action.untap_card(card)
        self.assertFalse(card.is_tapped)

    def test_play_land(self):
        card = CardFactory.create_card("Forest", self.player)
        hand = self.player.zones[ZoneType.HAND]
        battlefield = self.player.zones[ZoneType.BATTLEFIELD]
        
        hand.add_card(card)
        
        result = self.game_action.play_land(card, self.player)
        self.assertTrue(result)
        self.assertIn(card, battlefield.cards)
        self.assertNotIn(card, hand.cards)
        
    def test_play_land_fail_not_land(self):
        card = CardFactory.create_card("Grizzly Bears", self.player)
        hand = self.player.zones[ZoneType.HAND]
        
        hand.add_card(card)
        
        result = self.game_action.play_land(card, self.player)
        self.assertFalse(result)
        self.assertIn(card, hand.cards)

if __name__ == '__main__':
    unittest.main()
