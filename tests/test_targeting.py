import unittest
from forge.game.game import Game
from forge.game.player import Player
from forge.game.card import Card
from forge.game.enums import ZoneType, PhaseType
from forge.game.effect import DamageEffect, BuffEffect
from forge.game.target import TargetPlayer, TargetCreature

class TestTargeting(unittest.TestCase):
    def setUp(self):
        self.game = Game()
        self.p1 = Player("P1")
        self.p2 = Player("P2")
        self.game.add_player(self.p1)
        self.game.add_player(self.p2)
        self.game.phase_handler.active_player_index = 0
        self.game.phase_handler.priority_player_index = 0
        
        # Give mana
        self.p1.mana_pool = {"W": 0, "U": 0, "B": 0, "R": 10, "G": 10, "C": 0}
        
        # Lightning Bolt
        self.bolt = Card(1, "Lightning Bolt", "R", {"Instant"}, 
                         effects=[DamageEffect(3)], target_spec=TargetPlayer(), owner=self.p1)
        self.p1.zones[ZoneType.HAND].add_card(self.bolt)
        
        # Giant Growth
        self.growth = Card(2, "Giant Growth", "G", {"Instant"}, 
                           effects=[BuffEffect(3, 3)], target_spec=TargetCreature(), owner=self.p1)
        self.p1.zones[ZoneType.HAND].add_card(self.growth)
        
        # Creature
        self.creature = Card(3, "Bear", "1G", {"Creature"}, power=2, toughness=2, owner=self.p2)
        self.p2.zones[ZoneType.BATTLEFIELD].add_card(self.creature)

    def test_lightning_bolt(self):
        initial_life = self.p2.life
        
        # Cast Bolt targeting P2
        success = self.game.game_action.cast_spell(self.bolt, self.p1, targets=[self.p2])
        self.assertTrue(success)
        
        # Resolve
        self.game.resolve_stack()
        
        # Check damage
        self.assertEqual(self.p2.life, initial_life - 3)
        self.assertIn(self.bolt, self.p1.zones[ZoneType.GRAVEYARD].cards)

    def test_giant_growth(self):
        initial_power = self.creature.power
        initial_toughness = self.creature.toughness
        
        # Cast Growth targeting Creature
        success = self.game.game_action.cast_spell(self.growth, self.p1, targets=[self.creature])
        self.assertTrue(success)
        
        # Resolve
        self.game.resolve_stack()
        
        # Check buff
        self.assertEqual(self.creature.power, initial_power + 3)
        self.assertEqual(self.creature.toughness, initial_toughness + 3)

    def test_invalid_target_cast(self):
        # Try to cast Bolt on Creature (TargetPlayer required)
        success = self.game.game_action.cast_spell(self.bolt, self.p1, targets=[self.creature])
        self.assertFalse(success)
        
        # Try to cast Growth on Player (TargetCreature required)
        success = self.game.game_action.cast_spell(self.growth, self.p1, targets=[self.p2])
        self.assertFalse(success)

    def test_fizzle(self):
        # Cast Growth on Creature
        success = self.game.game_action.cast_spell(self.growth, self.p1, targets=[self.creature])
        self.assertTrue(success)
        
        # Remove creature from battlefield (make target illegal)
        self.p2.zones[ZoneType.BATTLEFIELD].remove_card(self.creature)
        
        # Resolve
        self.game.resolve_stack()
        
        # Check buff NOT applied
        # Since we removed it, we can check the object's stats.
        # If the effect ran, it would have +3/+3.
        # Initial was 2/2.
        self.assertEqual(self.creature.power, 2)
        self.assertEqual(self.creature.toughness, 2)
        
        # Check spell went to graveyard
        self.assertIn(self.growth, self.p1.zones[ZoneType.GRAVEYARD].cards)

if __name__ == '__main__':
    unittest.main()
