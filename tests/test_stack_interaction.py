import unittest
from forge.game.game import Game
from forge.game.player import Player
from forge.game.card import Card
from forge.game.enums import ZoneType, PhaseType
from forge.game.effect import DamageEffect, BuffEffect
from forge.game.target import TargetCreature

class TestStackInteraction(unittest.TestCase):
    def setUp(self):
        self.game = Game()
        self.p1 = Player("P1")
        self.p2 = Player("P2")
        self.game.add_player(self.p1)
        self.game.add_player(self.p2)
        self.game.phase_handler.active_player_index = 0
        self.game.phase_handler.priority_player_index = 0
        
        # Give mana
        self.p1.mana_pool = {"W": 10, "U": 10, "B": 10, "R": 10, "G": 10, "C": 10}
        self.p2.mana_pool = {"W": 10, "U": 10, "B": 10, "R": 10, "G": 10, "C": 10}
        
        # Create Cards
        # P1 has Lightning Bolt
        self.bolt_p1 = Card(1, "Lightning Bolt", "R", {"Instant"}, 
                            effects=[DamageEffect(3)], target_spec=TargetCreature(), owner=self.p1)
        self.p1.zones[ZoneType.HAND].add_card(self.bolt_p1)
        
        # P1 has Giant Growth
        self.growth_p1 = Card(2, "Giant Growth", "G", {"Instant"}, 
                              effects=[BuffEffect(3, 3)], target_spec=TargetCreature(), owner=self.p1)
        self.p1.zones[ZoneType.HAND].add_card(self.growth_p1)

        # P2 has Lightning Bolt
        self.bolt_p2 = Card(3, "Lightning Bolt", "R", {"Instant"}, 
                            effects=[DamageEffect(3)], target_spec=TargetCreature(), owner=self.p2)
        self.p2.zones[ZoneType.HAND].add_card(self.bolt_p2)
        
        # P2 has Giant Growth
        self.growth_p2 = Card(4, "Giant Growth", "G", {"Instant"}, 
                              effects=[BuffEffect(3, 3)], target_spec=TargetCreature(), owner=self.p2)
        self.p2.zones[ZoneType.HAND].add_card(self.growth_p2)
        
        # Creature on Battlefield (P2's Bear)
        self.bear = Card(5, "Bear", "1G", {"Creature"}, power=2, toughness=2, owner=self.p2)
        self.p2.zones[ZoneType.BATTLEFIELD].add_card(self.bear)

    def test_save_creature_bolt_then_growth(self):
        # Scenario: P1 casts Bolt on Bear. P2 responds with Giant Growth.
        # Stack: [Bolt (bottom), Growth (top)]
        # Resolution: Growth (+3/+3) -> Bear is 5/5. Bolt (3 dmg) -> Bear is 5/5 with 3 dmg. Survives.
        
        # 1. P1 casts Bolt
        self.game.game_action.cast_spell(self.bolt_p1, self.p1, targets=[self.bear])
        
        # 2. P2 responds with Growth
        # We need to give P2 priority or just force cast for test
        # In real game, P1 passes, P2 gets priority.
        self.game.phase_handler.priority_player_index = 1
        self.game.game_action.cast_spell(self.growth_p2, self.p2, targets=[self.bear])
        
        # Check Stack
        self.assertEqual(len(self.game.stack.cards), 2)
        self.assertEqual(self.game.stack.cards[0], self.bolt_p1) # Bottom
        self.assertEqual(self.game.stack.cards[1], self.growth_p2) # Top
        
        # 3. Resolve Growth
        self.game.resolve_stack()
        self.assertEqual(self.bear.power, 5)
        self.assertEqual(self.bear.toughness, 5)
        self.assertEqual(self.bear.damage, 0)
        
        # 4. Resolve Bolt
        self.game.resolve_stack()
        self.assertEqual(self.bear.damage, 3)
        
        # Check survival (toughness > damage)
        self.assertGreater(self.bear.toughness, self.bear.damage)
        
        # Check state effects (should not die)
        self.game.game_action.check_state_effects()
        self.assertIn(self.bear, self.p2.zones[ZoneType.BATTLEFIELD].cards)

    def test_kill_creature_growth_then_bolt(self):
        # Scenario: P2 casts Growth on Bear. P1 responds with Bolt.
        # Stack: [Growth (bottom), Bolt (top)]
        # Resolution: Bolt (3 dmg) -> Bear is 2/2 with 3 dmg. Dies. Growth fizzles (target gone).
        
        # 1. P2 casts Growth
        self.game.phase_handler.priority_player_index = 1
        self.game.game_action.cast_spell(self.growth_p2, self.p2, targets=[self.bear])
        
        # 2. P1 responds with Bolt
        self.game.phase_handler.priority_player_index = 0
        self.game.game_action.cast_spell(self.bolt_p1, self.p1, targets=[self.bear])
        
        # Check Stack
        self.assertEqual(len(self.game.stack.cards), 2)
        self.assertEqual(self.game.stack.cards[0], self.growth_p2) # Bottom
        self.assertEqual(self.game.stack.cards[1], self.bolt_p1) # Top
        
        # 3. Resolve Bolt
        self.game.resolve_stack()
        self.assertEqual(self.bear.damage, 3)
        
        # Check death (toughness <= damage)
        # State effects should run automatically or we run them manually?
        # In Game.resolve_stack, we don't run check_state_effects automatically yet?
        # Usually SBA are checked before a player would receive priority.
        # Let's run it manually to simulate SBA check.
        self.game.game_action.check_state_effects()
        
        # Bear should be in graveyard
        self.assertIn(self.bear, self.p2.zones[ZoneType.GRAVEYARD].cards)
        self.assertNotIn(self.bear, self.p2.zones[ZoneType.BATTLEFIELD].cards)
        
        # 4. Resolve Growth
        # Target is now illegal (in graveyard, new object, or just gone from battlefield)
        # Our TargetCreature checks if it's on battlefield.
        self.game.resolve_stack()
        
        # Bear stats should NOT increase (it's in graveyard, but we hold reference)
        # Note: In real MTG, the card in GY is a new object. 
        # But our python object reference persists. 
        # However, the effect shouldn't run because target validation fails.
        self.assertEqual(self.bear.power, 2)
        self.assertEqual(self.bear.toughness, 2)

if __name__ == '__main__':
    unittest.main()
