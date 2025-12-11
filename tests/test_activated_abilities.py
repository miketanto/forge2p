import unittest
import sys
import os

# Add src to path
sys.path.append(os.path.join(os.path.dirname(__file__), '../src'))

from forge.game.game import Game
from forge.game.player import Player
from forge.game.card import Card
from forge.game.ability import ActivatedAbility
from forge.game.enums import ZoneType, PhaseType

class TestActivatedAbilities(unittest.TestCase):
    def setUp(self):
        self.game = Game()
        self.player = Player("Test Player")
        self.game.add_player(self.player)
        self.game_action = self.game.game_action
        self.game.phase_handler.active_player_index = 0
        self.game.phase_handler.priority_player_index = 0
        self.game.phase_handler.current_phase = PhaseType.MAIN1

    def test_activate_mana_ability(self):
        card = Card(1, "Test Card", "1G", {"Creature"})
        ability = ActivatedAbility(card, [], cost="G")
        card.activated_abilities.append(ability)
        
        self.player.zones[ZoneType.BATTLEFIELD].add_card(card)
        self.player.add_mana("G", 1)
        
        result = self.game_action.activate_ability(ability, self.player)
        
        self.assertTrue(result)
        self.assertEqual(self.player.mana_pool["G"], 0)
        self.assertEqual(len(self.game.stack), 1)

    def test_activate_tap_ability(self):
        card = Card(1, "Test Card", "1G", {"Creature"})
        ability = ActivatedAbility(card, [], cost="", tap_cost=True)
        card.activated_abilities.append(ability)
        
        self.player.zones[ZoneType.BATTLEFIELD].add_card(card)
        
        result = self.game_action.activate_ability(ability, self.player)
        
        self.assertTrue(result)
        self.assertTrue(card.is_tapped)
        self.assertEqual(len(self.game.stack), 1)

    def test_activate_sacrifice_ability(self):
        card = Card(1, "Test Card", "1G", {"Creature"})
        ability = ActivatedAbility(card, [], cost="", sacrifice_cost=True)
        card.activated_abilities.append(ability)
        
        self.player.zones[ZoneType.BATTLEFIELD].add_card(card)
        
        result = self.game_action.activate_ability(ability, self.player)
        
        self.assertTrue(result)
        self.assertNotIn(card, self.player.zones[ZoneType.BATTLEFIELD].cards)
        self.assertIn(card, self.player.zones[ZoneType.GRAVEYARD].cards)
        self.assertEqual(len(self.game.stack), 1)

    def test_insufficient_mana(self):
        card = Card(1, "Test Card", "1G", {"Creature"})
        ability = ActivatedAbility(card, [], cost="G")
        card.activated_abilities.append(ability)
        
        self.player.zones[ZoneType.BATTLEFIELD].add_card(card)
        # No mana added
        
        result = self.game_action.activate_ability(ability, self.player)
        
        self.assertFalse(result)
        self.assertEqual(len(self.game.stack), 0)

    def test_already_tapped(self):
        card = Card(1, "Test Card", "1G", {"Creature"})
        ability = ActivatedAbility(card, [], cost="", tap_cost=True)
        card.activated_abilities.append(ability)
        
        self.player.zones[ZoneType.BATTLEFIELD].add_card(card)
        card.tap()
        
        result = self.game_action.activate_ability(ability, self.player)
        
        self.assertFalse(result)
        self.assertEqual(len(self.game.stack), 0)

    def test_sorcery_speed_timing(self):
        card = Card(1, "Test Card", "1G", {"Creature"})
        ability = ActivatedAbility(card, [], cost="", sorcery_speed=True)
        card.activated_abilities.append(ability)
        
        self.player.zones[ZoneType.BATTLEFIELD].add_card(card)
        
        # Case 1: Correct timing (Main Phase, Empty Stack, Active Player)
        # Setup in setUp is already correct for this
        
        result = self.game_action.activate_ability(ability, self.player)
        self.assertTrue(result)
        
        # Reset
        self.game.stack.items.clear()
        
        # Case 2: Wrong Phase
        self.game.phase_handler.current_phase = PhaseType.COMBAT_DECLARE_ATTACKERS
        result = self.game_action.activate_ability(ability, self.player)
        self.assertFalse(result)
        
        # Case 3: Stack not empty
        self.game.phase_handler.current_phase = PhaseType.MAIN1
        self.game.stack.push(object()) # Dummy object
        result = self.game_action.activate_ability(ability, self.player)
        self.assertFalse(result)
