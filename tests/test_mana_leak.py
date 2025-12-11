import unittest
import sys
import os

# Add src to path
sys.path.append(os.path.join(os.path.dirname(__file__), '../src'))

from forge.game.game import Game
from forge.game.player import Player
from forge.game.card import Card
from forge.game.effect import CounterSpellEffect
from forge.game.enums import ZoneType, PhaseType
from forge.game.target import TargetSpell

class TestManaLeak(unittest.TestCase):
    def setUp(self):
        self.game = Game()
        self.player1 = Player("Player 1")
        self.player2 = Player("Player 2")
        self.game.add_player(self.player1)
        self.game.add_player(self.player2)
        self.game_action = self.game.game_action
        
        # Setup active player
        self.game.phase_handler.active_player_index = 0
        self.game.phase_handler.priority_player_index = 0
        self.game.phase_handler.current_phase = PhaseType.MAIN1

    def test_mana_leak_countered(self):
        # Player 1 casts a spell
        spell_card = Card(1, "Spell", "1G", {"Sorcery"}, owner=self.player1)
        self.player1.zones[ZoneType.HAND].add_card(spell_card)
        self.player1.add_mana("G", 1)
        self.player1.add_mana("C", 1)
        
        self.game_action.cast_spell(spell_card, self.player1)
        
        self.assertIn(spell_card, self.game.stack.cards)
        
        # Pass priority to Player 2
        self.game.phase_handler.priority_player_index = 1
        
        # Player 2 casts Mana Leak targeting the spell
        mana_leak = Card(2, "Mana Leak", "1U", {"Instant"}, owner=self.player2, 
                         effects=[CounterSpellEffect()], 
                         target_spec=TargetSpell(),
                         unless_cost="3")
        
        self.player2.zones[ZoneType.HAND].add_card(mana_leak)
        self.player2.add_mana("U", 1)
        self.player2.add_mana("C", 1)
        
        self.game_action.cast_spell(mana_leak, self.player2, targets=[spell_card])
        
        self.assertIn(mana_leak, self.game.stack.cards)
        
        # Resolve Mana Leak
        self.game.resolve_stack() 
        
        # Spell should be countered (removed from stack)
        self.assertNotIn(spell_card, self.game.stack.cards)
        self.assertIn(spell_card, self.player1.zones[ZoneType.GRAVEYARD].cards)
        
        # Mana Leak itself should be in graveyard
        self.assertIn(mana_leak, self.player2.zones[ZoneType.GRAVEYARD].cards)

    def test_mana_leak_paid(self):
        # Player 1 casts a spell
        spell_card = Card(1, "Spell", "1G", {"Sorcery"}, owner=self.player1)
        self.player1.zones[ZoneType.HAND].add_card(spell_card)
        self.player1.add_mana("G", 1)
        self.player1.add_mana("C", 1)
        
        # Give Player 1 extra mana to pay for leak
        self.player1.add_mana("C", 3)
        
        self.game_action.cast_spell(spell_card, self.player1)
        
        # Pass priority to Player 2
        self.game.phase_handler.priority_player_index = 1
        
        # Player 2 casts Mana Leak
        mana_leak = Card(2, "Mana Leak", "1U", {"Instant"}, owner=self.player2, 
                         effects=[CounterSpellEffect()], 
                         target_spec=TargetSpell(),
                         unless_cost="3")
        
        self.player2.zones[ZoneType.HAND].add_card(mana_leak)
        self.player2.add_mana("U", 1)
        self.player2.add_mana("C", 1)
        
        self.game_action.cast_spell(mana_leak, self.player2, targets=[spell_card])
        
        # Resolve Mana Leak
        self.game.resolve_stack() 
        
        # Spell should STILL be on stack
        self.assertIn(spell_card, self.game.stack.cards)
        
        # Mana Leak should be in graveyard
        self.assertIn(mana_leak, self.player2.zones[ZoneType.GRAVEYARD].cards)
        
        # Player 1 should have spent 3 mana
        # Initial: 1G + 1C + 3C = 1G + 4C
        # Spent on spell: 1G + 1C. Remaining: 3C.
        # Spent on leak: 3C. Remaining: 0.
        self.assertEqual(sum(self.player1.mana_pool.values()), 0)
