import unittest
import sys
import os

# Add src to path
sys.path.append(os.path.join(os.path.dirname(__file__), '../src'))

from forge.game.game import Game
from forge.game.player import Player
from forge.game.card_factory import CardFactory
from forge.game.enums import ZoneType, PhaseType
from forge.game.effect import DamageEffect, GainLifeEffect, CreateTokenEffect
from forge.game.target import TargetCreature

class TestTriggers(unittest.TestCase):
    def setUp(self):
        self.game = Game()
        self.player1 = Player("Player 1")
        self.player2 = Player("Player 2")
        self.game.add_player(self.player1)
        self.game.add_player(self.player2)
        self.game_action = self.game.game_action
        
        self.game.phase_handler.current_phase = PhaseType.MAIN1
        self.game.phase_handler.active_player_index = 0
        self.game.phase_handler.priority_player_index = 0

    def test_etb_trigger(self):
        # Flametongue Kavu
        # Manually create card with trigger
        kavu = CardFactory.create_card("Grizzly Bears", self.player1) # Base
        kavu.name = "Flametongue Kavu"
        kavu.etb_effects = [DamageEffect(4)]
        kavu.etb_target_spec = TargetCreature()
        
        self.player1.zones[ZoneType.HAND].add_card(kavu)
        self.player1.add_mana("G", 1)
        self.player1.add_mana("C", 1)
        
        # Target creature for ETB
        target_creature = CardFactory.create_card("Grizzly Bears", self.player2)
        self.player2.zones[ZoneType.BATTLEFIELD].add_card(target_creature)
        
        # Cast Kavu
        self.game_action.cast_spell(kavu, self.player1)
        
        # Resolve Kavu
        self.game.phase_handler.pass_priority()
        self.game.phase_handler.pass_priority()
        
        # Kavu enters battlefield -> ETB Trigger on stack
        self.assertIn(kavu, self.player1.zones[ZoneType.BATTLEFIELD].cards)
        self.assertEqual(len(self.game.stack), 1)
        
        # Trigger is on stack. We need to set targets for it manually for now
        trigger = self.game.stack.top
        trigger.ability.targets = [target_creature]
        
        # Resolve Trigger
        self.game.phase_handler.pass_priority()
        self.game.phase_handler.pass_priority()
        
        # Damage dealt
        self.assertEqual(target_creature.damage, 4)

    def test_cast_trigger(self):
        # Ulamog (Cast Trigger)
        ulamog = CardFactory.create_card("Grizzly Bears", self.player1)
        ulamog.name = "Ulamog"
        ulamog.on_cast_effects = [GainLifeEffect(5)] # Dummy effect
        
        self.player1.zones[ZoneType.HAND].add_card(ulamog)
        self.player1.add_mana("G", 1)
        self.player1.add_mana("C", 1)
        
        # Cast Ulamog
        self.game_action.cast_spell(ulamog, self.player1)
        
        # Stack: [Ulamog, Trigger] (Trigger on top)
        self.assertEqual(len(self.game.stack), 2)
        
        # Resolve Trigger
        self.game.phase_handler.pass_priority()
        self.game.phase_handler.pass_priority()
        
        self.assertEqual(self.player1.life, 25)
        
        # Stack: [Ulamog]
        self.assertEqual(len(self.game.stack), 1)

    def test_ltb_trigger(self):
        # Thragtusk (LTB Token)
        thragtusk = CardFactory.create_card("Grizzly Bears", self.player1)
        thragtusk.name = "Thragtusk"
        thragtusk.ltb_effects = [CreateTokenEffect("Beast", 3, 3, ["G"], ["Creature", "Beast"])]
        
        self.player1.zones[ZoneType.BATTLEFIELD].add_card(thragtusk)
        
        # Move to Graveyard (Dies)
        self.game_action.change_zone(thragtusk, self.player1.zones[ZoneType.BATTLEFIELD], self.player1.zones[ZoneType.GRAVEYARD])
        
        # Stack: [Trigger]
        self.assertEqual(len(self.game.stack), 1)
        
        # Resolve Trigger
        self.game.phase_handler.pass_priority()
        self.game.phase_handler.pass_priority()
        
        # Token created
        battlefield = self.player1.zones[ZoneType.BATTLEFIELD].cards
        token = next((c for c in battlefield if c.name == "Beast"), None)
        self.assertIsNotNone(token)
        self.assertEqual(token.power, 3)
        self.assertEqual(token.toughness, 3)

if __name__ == '__main__':
    unittest.main()
