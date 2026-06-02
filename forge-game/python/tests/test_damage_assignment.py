"""Tests for manual combat damage assignment."""

import unittest
from forge2p.game import Game
from forge2p.player import Player
from forge2p.card import Card
from forge2p.zone import ZoneType
from forge2p.phase import PhaseType
from forge2p.env import Forge2PEnv


class TestDamageAssignment(unittest.TestCase):
    """Test manual damage assignment for multi-blocker and trample scenarios."""

    def _create_game(self):
        p1 = Player(1, "Alice")
        p2 = Player(2, "Bob")
        for i in range(20):
            p1.zone(ZoneType.LIBRARY).add(
                Card(card_id=1000 + i, owner_id=1, name="Filler", types=("Land",))
            )
            p2.zone(ZoneType.LIBRARY).add(
                Card(card_id=2000 + i, owner_id=2, name="Filler", types=("Land",))
            )
        return Game([p1, p2]), p1, p2

    def _advance_to_phase(self, game, phase):
        while game.phase_handler.current_phase != phase:
            game.pass_priority()

    def _advance_to_combat_damage(self, game):
        """Advance from DECLARE_BLOCKERS to COMBAT_DAMAGE by passing priority."""
        # From blockers phase, both players need to pass to advance
        while game.phase_handler.current_phase == PhaseType.DECLARE_BLOCKERS:
            game.pass_priority()

    # -- Single blocker no trample: auto-assigns, no prompt --

    def test_single_blocker_no_trample_auto_assigns(self):
        """Single blocker without trample should auto-assign damage (no prompt)."""
        game, p1, p2 = self._create_game()

        attacker = Card(card_id=101, owner_id=1, name="Bear", types=("Creature",),
                        power=2, toughness=2)
        attacker.controller_id = 1
        attacker.summoning_sick = False
        p1.zone(ZoneType.BATTLEFIELD).add(attacker)

        blocker = Card(card_id=201, owner_id=2, name="Goblin", types=("Creature",),
                       power=1, toughness=1)
        blocker.controller_id = 2
        blocker.summoning_sick = False
        p2.zone(ZoneType.BATTLEFIELD).add(blocker)

        game.start()
        self._advance_to_phase(game, PhaseType.DECLARE_ATTACKERS)
        game.declare_attackers([101])
        # Pass priority for both players through attackers phase
        game.pass_priority()
        game.pass_priority()
        # Now in DECLARE_BLOCKERS
        self.assertEqual(game.phase_handler.current_phase, PhaseType.DECLARE_BLOCKERS)
        game.declare_blocker(101, 201)
        game.pass_priority()
        game.pass_priority()

        # Should have auto-resolved to COMBAT_DAMAGE → END_COMBAT
        # Damage was auto-assigned: no _damage_assignment_pending
        self.assertFalse(game._damage_assignment_pending)
        # Blocker should be dead (2 damage vs 1 toughness)
        self.assertEqual(blocker.zone.zone_type, ZoneType.GRAVEYARD)

    # -- Multi-blocker no trample: manual assignment needed --

    def test_multi_blocker_no_trample_needs_assignment(self):
        """5/5 blocked by two 2/2s should require manual damage assignment."""
        game, p1, p2 = self._create_game()

        attacker = Card(card_id=101, owner_id=1, name="Wurm", types=("Creature",),
                        power=5, toughness=5)
        attacker.controller_id = 1
        attacker.summoning_sick = False
        p1.zone(ZoneType.BATTLEFIELD).add(attacker)

        blocker1 = Card(card_id=201, owner_id=2, name="Bear A", types=("Creature",),
                        power=2, toughness=2)
        blocker1.controller_id = 2
        blocker1.summoning_sick = False
        p2.zone(ZoneType.BATTLEFIELD).add(blocker1)

        blocker2 = Card(card_id=202, owner_id=2, name="Bear B", types=("Creature",),
                        power=2, toughness=2)
        blocker2.controller_id = 2
        blocker2.summoning_sick = False
        p2.zone(ZoneType.BATTLEFIELD).add(blocker2)

        game.start()
        self._advance_to_phase(game, PhaseType.DECLARE_ATTACKERS)
        game.declare_attackers([101])
        game.pass_priority()
        game.pass_priority()
        # DECLARE_BLOCKERS
        game.declare_blocker(101, 201)
        game.declare_blocker(101, 202)
        game.pass_priority()
        game.pass_priority()

        # Should be pending damage assignment
        self.assertTrue(game._damage_assignment_pending)
        self.assertEqual(game._damage_assignment_queue, [101])
        self.assertEqual(game.phase_handler.current_phase, PhaseType.COMBAT_DAMAGE)

        # Legal actions should be assign-damage: actions only
        actions = game.legal_actions()
        self.assertTrue(all(a.startswith("assign-damage:") for a in actions))
        self.assertNotIn("pass", actions)

    def test_multi_blocker_no_trample_assign_all_damage_distributions(self):
        """5/5 blocked by two 2/2s: verify valid distributions exist."""
        game, p1, p2 = self._create_game()

        attacker = Card(card_id=101, owner_id=1, name="Wurm", types=("Creature",),
                        power=5, toughness=5)
        attacker.controller_id = 1
        attacker.summoning_sick = False
        p1.zone(ZoneType.BATTLEFIELD).add(attacker)

        blocker1 = Card(card_id=201, owner_id=2, name="Bear A", types=("Creature",),
                        power=2, toughness=2)
        blocker1.controller_id = 2
        blocker1.summoning_sick = False
        p2.zone(ZoneType.BATTLEFIELD).add(blocker1)

        blocker2 = Card(card_id=202, owner_id=2, name="Bear B", types=("Creature",),
                        power=2, toughness=2)
        blocker2.controller_id = 2
        blocker2.summoning_sick = False
        p2.zone(ZoneType.BATTLEFIELD).add(blocker2)

        game.start()
        self._advance_to_phase(game, PhaseType.DECLARE_ATTACKERS)
        game.declare_attackers([101])
        game.pass_priority()
        game.pass_priority()
        game.declare_blocker(101, 201)
        game.declare_blocker(101, 202)
        game.pass_priority()
        game.pass_priority()

        actions = game.legal_actions()
        # Should have 6 distributions: (0,5), (1,4), (2,3), (3,2), (4,1), (5,0)
        self.assertEqual(len(actions), 6)

    def test_multi_blocker_no_trample_apply_assignment(self):
        """Assign 3 to Bear A, 2 to Bear B via assign-damage action."""
        game, p1, p2 = self._create_game()

        attacker = Card(card_id=101, owner_id=1, name="Wurm", types=("Creature",),
                        power=5, toughness=5)
        attacker.controller_id = 1
        attacker.summoning_sick = False
        p1.zone(ZoneType.BATTLEFIELD).add(attacker)

        blocker1 = Card(card_id=201, owner_id=2, name="Bear A", types=("Creature",),
                        power=2, toughness=2)
        blocker1.controller_id = 2
        blocker1.summoning_sick = False
        p2.zone(ZoneType.BATTLEFIELD).add(blocker1)

        blocker2 = Card(card_id=202, owner_id=2, name="Bear B", types=("Creature",),
                        power=2, toughness=2)
        blocker2.controller_id = 2
        blocker2.summoning_sick = False
        p2.zone(ZoneType.BATTLEFIELD).add(blocker2)

        game.start()
        env = Forge2PEnv(game)
        env.reset()
        self._advance_to_phase(game, PhaseType.DECLARE_ATTACKERS)
        env._update_legal_actions()
        game.declare_attackers([101])
        game.pass_priority()
        game.pass_priority()
        game.declare_blocker(101, 201)
        game.declare_blocker(101, 202)
        game.pass_priority()
        game.pass_priority()

        # Now pending
        self.assertTrue(game._damage_assignment_pending)
        env._update_legal_actions()

        # Apply assignment: 3 to Bear A, 2 to Bear B
        action = "assign-damage:101->201:3,202:2"
        self.assertIn(action, env._legal_actions)
        env.step(action)

        # Both bears should be dead (3 >= 2 toughness and 2 >= 2 toughness)
        self.assertEqual(blocker1.zone.zone_type, ZoneType.GRAVEYARD)
        self.assertEqual(blocker2.zone.zone_type, ZoneType.GRAVEYARD)
        # Pending should be cleared
        self.assertFalse(game._damage_assignment_pending)

    def test_multi_blocker_no_trample_uneven_split(self):
        """Assign all 5 damage to Bear A, 0 to Bear B."""
        game, p1, p2 = self._create_game()

        attacker = Card(card_id=101, owner_id=1, name="Wurm", types=("Creature",),
                        power=5, toughness=5)
        attacker.controller_id = 1
        attacker.summoning_sick = False
        p1.zone(ZoneType.BATTLEFIELD).add(attacker)

        blocker1 = Card(card_id=201, owner_id=2, name="Bear A", types=("Creature",),
                        power=2, toughness=2)
        blocker1.controller_id = 2
        blocker1.summoning_sick = False
        p2.zone(ZoneType.BATTLEFIELD).add(blocker1)

        blocker2 = Card(card_id=202, owner_id=2, name="Bear B", types=("Creature",),
                        power=2, toughness=2)
        blocker2.controller_id = 2
        blocker2.summoning_sick = False
        p2.zone(ZoneType.BATTLEFIELD).add(blocker2)

        game.start()
        self._advance_to_phase(game, PhaseType.DECLARE_ATTACKERS)
        game.declare_attackers([101])
        game.pass_priority()
        game.pass_priority()
        game.declare_blocker(101, 201)
        game.declare_blocker(101, 202)
        game.pass_priority()
        game.pass_priority()

        # Assign all 5 to Bear A
        game.assign_damage(101, {201: 5, 202: 0})
        # Bear A dead, Bear B alive
        self.assertEqual(blocker1.zone.zone_type, ZoneType.GRAVEYARD)
        self.assertEqual(blocker2.zone.zone_type, ZoneType.BATTLEFIELD)
        self.assertFalse(game._damage_assignment_pending)

    # -- Trample with blockers: manual assignment --

    def test_trample_with_blocker_needs_assignment(self):
        """4/4 trample blocked by 2/2 should require manual assignment."""
        game, p1, p2 = self._create_game()

        attacker = Card(card_id=101, owner_id=1, name="Trampler", types=("Creature",),
                        power=4, toughness=4, keywords={"TRAMPLE"})
        attacker.controller_id = 1
        attacker.summoning_sick = False
        p1.zone(ZoneType.BATTLEFIELD).add(attacker)

        blocker = Card(card_id=201, owner_id=2, name="Bear", types=("Creature",),
                       power=2, toughness=2)
        blocker.controller_id = 2
        blocker.summoning_sick = False
        p2.zone(ZoneType.BATTLEFIELD).add(blocker)

        game.start()
        self._advance_to_phase(game, PhaseType.DECLARE_ATTACKERS)
        game.declare_attackers([101])
        game.pass_priority()
        game.pass_priority()
        game.declare_blocker(101, 201)
        game.pass_priority()
        game.pass_priority()

        self.assertTrue(game._damage_assignment_pending)
        self.assertEqual(game.phase_handler.current_phase, PhaseType.COMBAT_DAMAGE)

        actions = game.legal_actions()
        self.assertTrue(all(a.startswith("assign-damage:") for a in actions))

    def test_trample_assign_lethal_plus_trample(self):
        """4/4 trample blocked by 2/2: assign 2 to blocker, 2 to player."""
        game, p1, p2 = self._create_game()

        attacker = Card(card_id=101, owner_id=1, name="Trampler", types=("Creature",),
                        power=4, toughness=4, keywords={"TRAMPLE"})
        attacker.controller_id = 1
        attacker.summoning_sick = False
        p1.zone(ZoneType.BATTLEFIELD).add(attacker)

        blocker = Card(card_id=201, owner_id=2, name="Bear", types=("Creature",),
                       power=2, toughness=2)
        blocker.controller_id = 2
        blocker.summoning_sick = False
        p2.zone(ZoneType.BATTLEFIELD).add(blocker)

        starting_life = p2.life
        game.start()
        self._advance_to_phase(game, PhaseType.DECLARE_ATTACKERS)
        game.declare_attackers([101])
        game.pass_priority()
        game.pass_priority()
        game.declare_blocker(101, 201)
        game.pass_priority()
        game.pass_priority()

        # Assign 2 to blocker (lethal), 2 to player
        game.assign_damage(101, {201: 2, -1: 2})

        self.assertEqual(blocker.zone.zone_type, ZoneType.GRAVEYARD)
        self.assertEqual(p2.life, starting_life - 2)
        self.assertFalse(game._damage_assignment_pending)

    def test_trample_assign_excess_to_blocker(self):
        """4/4 trample blocked by 2/2: assign 4 to blocker, 0 to player."""
        game, p1, p2 = self._create_game()

        attacker = Card(card_id=101, owner_id=1, name="Trampler", types=("Creature",),
                        power=4, toughness=4, keywords={"TRAMPLE"})
        attacker.controller_id = 1
        attacker.summoning_sick = False
        p1.zone(ZoneType.BATTLEFIELD).add(attacker)

        blocker = Card(card_id=201, owner_id=2, name="Bear", types=("Creature",),
                       power=2, toughness=2)
        blocker.controller_id = 2
        blocker.summoning_sick = False
        p2.zone(ZoneType.BATTLEFIELD).add(blocker)

        starting_life = p2.life
        game.start()
        self._advance_to_phase(game, PhaseType.DECLARE_ATTACKERS)
        game.declare_attackers([101])
        game.pass_priority()
        game.pass_priority()
        game.declare_blocker(101, 201)
        game.pass_priority()
        game.pass_priority()

        # Assign all 4 to blocker, 0 to player (legal: >= lethal to blocker)
        game.assign_damage(101, {201: 4, -1: 0})

        self.assertEqual(blocker.zone.zone_type, ZoneType.GRAVEYARD)
        self.assertEqual(p2.life, starting_life)  # no trample damage
        self.assertFalse(game._damage_assignment_pending)

    def test_trample_distributions(self):
        """4/4 trample blocked by 2/2: should have 3 valid distributions."""
        game, p1, p2 = self._create_game()

        attacker = Card(card_id=101, owner_id=1, name="Trampler", types=("Creature",),
                        power=4, toughness=4, keywords={"TRAMPLE"})
        attacker.controller_id = 1
        attacker.summoning_sick = False
        p1.zone(ZoneType.BATTLEFIELD).add(attacker)

        blocker = Card(card_id=201, owner_id=2, name="Bear", types=("Creature",),
                       power=2, toughness=2)
        blocker.controller_id = 2
        blocker.summoning_sick = False
        p2.zone(ZoneType.BATTLEFIELD).add(blocker)

        game.start()
        self._advance_to_phase(game, PhaseType.DECLARE_ATTACKERS)
        game.declare_attackers([101])
        game.pass_priority()
        game.pass_priority()
        game.declare_blocker(101, 201)
        game.pass_priority()
        game.pass_priority()

        actions = game.legal_actions()
        # Minimum 2 to blocker, remaining 2 can go to blocker or player:
        # (2 blocker, 2 player), (3 blocker, 1 player), (4 blocker, 0 player)
        self.assertEqual(len(actions), 3)

    # -- Validation errors --

    def test_validation_wrong_total(self):
        """Assignment total != power should fail."""
        game, p1, p2 = self._create_game()

        attacker = Card(card_id=101, owner_id=1, name="Wurm", types=("Creature",),
                        power=5, toughness=5)
        attacker.controller_id = 1
        attacker.summoning_sick = False
        p1.zone(ZoneType.BATTLEFIELD).add(attacker)

        blocker1 = Card(card_id=201, owner_id=2, name="Bear A", types=("Creature",),
                        power=2, toughness=2)
        blocker1.controller_id = 2
        blocker1.summoning_sick = False
        p2.zone(ZoneType.BATTLEFIELD).add(blocker1)

        blocker2 = Card(card_id=202, owner_id=2, name="Bear B", types=("Creature",),
                        power=2, toughness=2)
        blocker2.controller_id = 2
        blocker2.summoning_sick = False
        p2.zone(ZoneType.BATTLEFIELD).add(blocker2)

        game.start()
        self._advance_to_phase(game, PhaseType.DECLARE_ATTACKERS)
        game.declare_attackers([101])
        game.pass_priority()
        game.pass_priority()
        game.declare_blocker(101, 201)
        game.declare_blocker(101, 202)
        game.pass_priority()
        game.pass_priority()

        with self.assertRaises(ValueError):
            game.assign_damage(101, {201: 3, 202: 3})  # total 6 != 5

    def test_validation_no_trample_cant_assign_to_player(self):
        """Without trample, assigning damage to player should fail."""
        game, p1, p2 = self._create_game()

        attacker = Card(card_id=101, owner_id=1, name="Wurm", types=("Creature",),
                        power=5, toughness=5)
        attacker.controller_id = 1
        attacker.summoning_sick = False
        p1.zone(ZoneType.BATTLEFIELD).add(attacker)

        blocker1 = Card(card_id=201, owner_id=2, name="Bear A", types=("Creature",),
                        power=2, toughness=2)
        blocker1.controller_id = 2
        blocker1.summoning_sick = False
        p2.zone(ZoneType.BATTLEFIELD).add(blocker1)

        blocker2 = Card(card_id=202, owner_id=2, name="Bear B", types=("Creature",),
                        power=2, toughness=2)
        blocker2.controller_id = 2
        blocker2.summoning_sick = False
        p2.zone(ZoneType.BATTLEFIELD).add(blocker2)

        game.start()
        self._advance_to_phase(game, PhaseType.DECLARE_ATTACKERS)
        game.declare_attackers([101])
        game.pass_priority()
        game.pass_priority()
        game.declare_blocker(101, 201)
        game.declare_blocker(101, 202)
        game.pass_priority()
        game.pass_priority()

        with self.assertRaises(ValueError):
            game.assign_damage(101, {201: 2, 202: 1, -1: 2})  # no trample

    def test_validation_trample_insufficient_lethal(self):
        """Trample: assigning less than lethal to a blocker should fail."""
        game, p1, p2 = self._create_game()

        attacker = Card(card_id=101, owner_id=1, name="Trampler", types=("Creature",),
                        power=6, toughness=6, keywords={"TRAMPLE"})
        attacker.controller_id = 1
        attacker.summoning_sick = False
        p1.zone(ZoneType.BATTLEFIELD).add(attacker)

        blocker = Card(card_id=201, owner_id=2, name="Knight", types=("Creature",),
                       power=3, toughness=3)
        blocker.controller_id = 2
        blocker.summoning_sick = False
        p2.zone(ZoneType.BATTLEFIELD).add(blocker)

        game.start()
        self._advance_to_phase(game, PhaseType.DECLARE_ATTACKERS)
        game.declare_attackers([101])
        game.pass_priority()
        game.pass_priority()
        game.declare_blocker(101, 201)
        game.pass_priority()
        game.pass_priority()

        with self.assertRaises(ValueError):
            # Only 1 to blocker (needs 3 lethal), 5 to player
            game.assign_damage(101, {201: 1, -1: 5})

    # -- Unblocked attacker: auto-assigns --

    def test_unblocked_attacker_auto_assigns(self):
        """Unblocked attacker should auto-assign all damage to defending player."""
        game, p1, p2 = self._create_game()

        attacker = Card(card_id=101, owner_id=1, name="Bear", types=("Creature",),
                        power=3, toughness=3)
        attacker.controller_id = 1
        attacker.summoning_sick = False
        p1.zone(ZoneType.BATTLEFIELD).add(attacker)

        starting_life = p2.life
        game.start()
        self._advance_to_phase(game, PhaseType.DECLARE_ATTACKERS)
        game.declare_attackers([101])
        game.pass_priority()
        game.pass_priority()
        # No blockers declared, pass through blockers
        game.pass_priority()
        game.pass_priority()

        # Should auto-resolve, no assignment pending
        self.assertFalse(game._damage_assignment_pending)
        self.assertEqual(p2.life, starting_life - 3)

    # -- Env integration test --

    def test_env_assign_damage_action_parsing(self):
        """Verify assign-damage action is parsed correctly by Forge2PEnv."""
        game, p1, p2 = self._create_game()

        attacker = Card(card_id=101, owner_id=1, name="Trampler", types=("Creature",),
                        power=4, toughness=4, keywords={"TRAMPLE"})
        attacker.controller_id = 1
        attacker.summoning_sick = False
        p1.zone(ZoneType.BATTLEFIELD).add(attacker)

        blocker = Card(card_id=201, owner_id=2, name="Bear", types=("Creature",),
                       power=2, toughness=2)
        blocker.controller_id = 2
        blocker.summoning_sick = False
        p2.zone(ZoneType.BATTLEFIELD).add(blocker)

        game.start()
        env = Forge2PEnv(game)
        env.reset()

        self._advance_to_phase(game, PhaseType.DECLARE_ATTACKERS)
        game.declare_attackers([101])
        game.pass_priority()
        game.pass_priority()
        game.declare_blocker(101, 201)
        game.pass_priority()
        game.pass_priority()

        self.assertTrue(game._damage_assignment_pending)
        env._update_legal_actions()

        # Pick the action that assigns 2 to blocker, 2 to player
        action = "assign-damage:101->201:2,player:2:2"
        self.assertIn(action, env._legal_actions)

        starting_life = p2.life
        env.step(action)

        self.assertEqual(blocker.zone.zone_type, ZoneType.GRAVEYARD)
        self.assertEqual(p2.life, starting_life - 2)
        self.assertFalse(game._damage_assignment_pending)

    # -- CombatState.needs_manual_assignment tests --

    def test_needs_manual_assignment_multi_blocker(self):
        """Two blockers without trample should need manual assignment."""
        game, p1, p2 = self._create_game()

        attacker = Card(card_id=101, owner_id=1, name="Wurm", types=("Creature",),
                        power=5, toughness=5)
        attacker.controller_id = 1
        attacker.summoning_sick = False
        p1.zone(ZoneType.BATTLEFIELD).add(attacker)

        b1 = Card(card_id=201, owner_id=2, name="Bear A", types=("Creature",),
                  power=2, toughness=2)
        b1.controller_id = 2
        b1.summoning_sick = False
        p2.zone(ZoneType.BATTLEFIELD).add(b1)

        b2 = Card(card_id=202, owner_id=2, name="Bear B", types=("Creature",),
                  power=2, toughness=2)
        b2.controller_id = 2
        b2.summoning_sick = False
        p2.zone(ZoneType.BATTLEFIELD).add(b2)

        game.start()
        game.combat.declare_attacker(attacker, p2)
        game.combat.declare_blocker(101, b1)
        game.combat.declare_blocker(101, b2)

        needs = game.combat.needs_manual_assignment()
        self.assertEqual(needs, [101])

    def test_needs_manual_assignment_single_blocker_no_trample(self):
        """Single blocker without trample should NOT need manual assignment."""
        game, p1, p2 = self._create_game()

        attacker = Card(card_id=101, owner_id=1, name="Bear", types=("Creature",),
                        power=2, toughness=2)
        attacker.controller_id = 1
        attacker.summoning_sick = False
        p1.zone(ZoneType.BATTLEFIELD).add(attacker)

        b1 = Card(card_id=201, owner_id=2, name="Goblin", types=("Creature",),
                  power=1, toughness=1)
        b1.controller_id = 2
        b1.summoning_sick = False
        p2.zone(ZoneType.BATTLEFIELD).add(b1)

        game.start()
        game.combat.declare_attacker(attacker, p2)
        game.combat.declare_blocker(101, b1)

        needs = game.combat.needs_manual_assignment()
        self.assertEqual(needs, [])

    def test_needs_manual_assignment_trample_single_blocker(self):
        """Single blocker WITH trample should need manual assignment."""
        game, p1, p2 = self._create_game()

        attacker = Card(card_id=101, owner_id=1, name="Trampler", types=("Creature",),
                        power=4, toughness=4, keywords={"TRAMPLE"})
        attacker.controller_id = 1
        attacker.summoning_sick = False
        p1.zone(ZoneType.BATTLEFIELD).add(attacker)

        b1 = Card(card_id=201, owner_id=2, name="Bear", types=("Creature",),
                  power=2, toughness=2)
        b1.controller_id = 2
        b1.summoning_sick = False
        p2.zone(ZoneType.BATTLEFIELD).add(b1)

        game.start()
        game.combat.declare_attacker(attacker, p2)
        game.combat.declare_blocker(101, b1)

        needs = game.combat.needs_manual_assignment()
        self.assertEqual(needs, [101])


if __name__ == "__main__":
    unittest.main()
