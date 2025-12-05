import unittest
from forge2p.game import Game
from forge2p.player import Player
from forge2p.card import Card
from forge2p.zone import ZoneType
from forge2p.phase import PhaseType
from forge2p.sequential_env import SequentialForge2PEnv, InteractionState
from forge2p.game_action_util import register_spell_effect, SpellContext, deal_damage

# Define Effects
def lightning_bolt_effect(context: SpellContext, target: object):
    if target:
        deal_damage(target, 3)

# Register Effects
register_spell_effect("Lightning Bolt", lightning_bolt_effect)

class TestManualMana(unittest.TestCase):
    def _create_game(self):
        p1 = Player(1, "Alice")
        p2 = Player(2, "Bob")
        # Fill Libraries
        for i in range(20):
            p1.zone(ZoneType.LIBRARY).add(Card(card_id=1000+i, owner_id=1, name="Filler", types=("Land",)))
            p2.zone(ZoneType.LIBRARY).add(Card(card_id=2000+i, owner_id=2, name="Filler", types=("Land",)))
        return Game([p1, p2]), p1, p2

    def test_manual_mana_tapping(self):
        game, p1, p2 = self._create_game()
        
        # Setup Hand
        bolt = Card(card_id=101, owner_id=1, name="Lightning Bolt", types=("Instant",), mana_cost="R")
        bolt.target_types = ("Player", "Creature")
        p1.zone(ZoneType.HAND).add(bolt)
        
        mountain = Card(card_id=102, owner_id=1, name="Mountain", types=("Land",), mana_production="R")
        p1.zone(ZoneType.HAND).add(mountain)
        
        game.start()
        
        # Advance to Main Phase
        while game.phase_handler.current_phase != PhaseType.MAIN_PRECOMBAT:
            game.pass_priority()
            
        env = SequentialForge2PEnv(game)
        env.reset(options={"manual_mana_tapping": True})
        
        # 1. Play Mountain
        # Find Mountain slot
        hand = p1.zone(ZoneType.HAND)
        mountain_slot = -1
        bolt_slot = -1
        for i, card in enumerate(hand):
            if card.card_id == 102: mountain_slot = i
            if card.card_id == 101: bolt_slot = i
            
        self.assertNotEqual(mountain_slot, -1)
        self.assertNotEqual(bolt_slot, -1)
        
        env.step(env.OFFSET_HAND + mountain_slot)
        
        # Verify Mountain on Battlefield
        self.assertEqual(len(p1.zone(ZoneType.BATTLEFIELD)), 1)
        mountain_on_board = p1.zone(ZoneType.BATTLEFIELD).cards[0]
        self.assertFalse(mountain_on_board.tapped)
        
        # 2. Cast Bolt
        # Select Bolt
        env.step(env.OFFSET_HAND + bolt_slot)
        
        # Select Target (Opponent Player)
        # This should trigger Manual Mana Check because pool is empty
        env.step(env.OFFSET_OPP_PLAYER)
        
        # Verify State is PAY_MANA
        self.assertEqual(env._interaction_state, InteractionState.PAY_MANA)
        
        # 3. Tap Mountain
        # Find Mountain board slot
        # It's the only card on board, so slot 0 (OFFSET_MY_BOARD + 0)
        env.step(env.OFFSET_MY_BOARD + 0)
        
        # Verify Bolt Cast
        # Stack should have Bolt
        self.assertEqual(len(game.stack), 1)
        self.assertEqual(game.stack.cards[0].name, "Lightning Bolt")
        
        # Verify Mountain Tapped
        self.assertTrue(mountain_on_board.tapped)
        
        # Verify State Reset
        self.assertEqual(env._interaction_state, InteractionState.NEUTRAL)

    def test_auto_mana_tapping(self):
        game, p1, p2 = self._create_game()
        
        # Setup Hand
        bolt = Card(card_id=101, owner_id=1, name="Lightning Bolt", types=("Instant",), mana_cost="R")
        bolt.target_types = ("Player", "Creature")
        p1.zone(ZoneType.HAND).add(bolt)
        
        mountain = Card(card_id=102, owner_id=1, name="Mountain", types=("Land",), mana_production="R")
        p1.zone(ZoneType.HAND).add(mountain)
        
        game.start()
        
        # Advance to Main Phase
        while game.phase_handler.current_phase != PhaseType.MAIN_PRECOMBAT:
            game.pass_priority()
            
        env = SequentialForge2PEnv(game)
        env.reset(options={"manual_mana_tapping": False}) # Default
        
        # 1. Play Mountain
        hand = p1.zone(ZoneType.HAND)
        mountain_slot = -1
        bolt_slot = -1
        for i, card in enumerate(hand):
            if card.card_id == 102: mountain_slot = i
            if card.card_id == 101: bolt_slot = i
            
        env.step(env.OFFSET_HAND + mountain_slot)
        
        # 2. Cast Bolt (Auto-Tap)
        env.step(env.OFFSET_HAND + bolt_slot)
        env.step(env.OFFSET_OPP_PLAYER)
        
        # Verify Bolt Cast
        self.assertEqual(len(game.stack), 1)
        self.assertEqual(game.stack.cards[0].name, "Lightning Bolt")
        
        # Verify Mountain Tapped
        mountain_on_board = p1.zone(ZoneType.BATTLEFIELD).cards[0]
        self.assertTrue(mountain_on_board.tapped)
        
        # Verify State is NEUTRAL (not PAY_MANA)
        self.assertEqual(env._interaction_state, InteractionState.NEUTRAL)

if __name__ == '__main__':
    unittest.main()
