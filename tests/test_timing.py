import unittest
from forge.game.game import Game
from forge.game.player import Player
from forge.game.card import Card
from forge.game.enums import ZoneType, PhaseType

class TestTiming(unittest.TestCase):
    def setUp(self):
        self.game = Game()
        self.p1 = Player("P1")
        self.p2 = Player("P2")
        self.game.add_player(self.p1)
        self.game.add_player(self.p2)
        self.game.phase_handler.active_player_index = 0
        self.game.phase_handler.priority_player_index = 0
        
        # Create cards
        self.sorcery = Card(1, "Sorcery", "1", {"Sorcery"})
        self.instant = Card(2, "Instant", "1", {"Instant"})
        self.creature = Card(3, "Creature", "1", {"Creature"})
        
        # Add to hand and give mana
        self.p1.zones[ZoneType.HAND].add_card(self.sorcery)
        self.p1.zones[ZoneType.HAND].add_card(self.instant)
        self.p1.zones[ZoneType.HAND].add_card(self.creature)
        self.p1.mana_pool = {"W": 10, "U": 10, "B": 10, "R": 10, "G": 10, "C": 10}

        self.p2.zones[ZoneType.HAND].add_card(self.instant)
        self.p2.mana_pool = {"W": 10, "U": 10, "B": 10, "R": 10, "G": 10, "C": 10}

    def test_sorcery_timing_main_phase_empty_stack(self):
        # Setup: Main Phase 1, Stack Empty, Active Player has priority
        self.game.phase_handler.current_phase = PhaseType.MAIN1
        self.game.stack.items.clear()
        
        # Should be able to cast Sorcery
        self.assertTrue(self.game.game_action.can_cast(self.sorcery, self.p1))
        
        # Should be able to cast Creature
        self.assertTrue(self.game.game_action.can_cast(self.creature, self.p1))

    def test_sorcery_timing_wrong_phase(self):
        # Setup: Combat Phase
        self.game.phase_handler.current_phase = PhaseType.COMBAT_DECLARE_ATTACKERS
        
        # Should NOT be able to cast Sorcery
        self.assertFalse(self.game.game_action.can_cast(self.sorcery, self.p1))

    def test_sorcery_timing_stack_not_empty(self):
        # Setup: Main Phase, Stack has an item
        self.game.phase_handler.current_phase = PhaseType.MAIN1
        self.game.stack.add_card(Card(99, "Dummy", "1", {"Instant"}))
        
        # Should NOT be able to cast Sorcery
        self.assertFalse(self.game.game_action.can_cast(self.sorcery, self.p1))

    def test_sorcery_timing_opponent_turn(self):
        # Setup: P2's turn
        self.game.phase_handler.active_player_index = 1
        self.game.phase_handler.priority_player_index = 0 # P1 has priority but it's P2's turn
        self.game.phase_handler.current_phase = PhaseType.MAIN1
        
        # Should NOT be able to cast Sorcery
        self.assertFalse(self.game.game_action.can_cast(self.sorcery, self.p1))

    def test_instant_timing(self):
        # Setup: Opponent's turn, Stack not empty
        self.game.phase_handler.active_player_index = 1
        self.game.phase_handler.priority_player_index = 0
        self.game.phase_handler.current_phase = PhaseType.COMBAT_DECLARE_ATTACKERS
        self.game.stack.add_card(Card(99, "Dummy", "1", {"Instant"}))
        
        # Should be able to cast Instant
        self.assertTrue(self.game.game_action.can_cast(self.instant, self.p1))

if __name__ == '__main__':
    unittest.main()
