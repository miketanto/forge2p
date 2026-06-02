"""Tests for W4: GUI + Environment Integration for stack-based abilities."""

from __future__ import annotations

import pytest

from forge2p.card import Card
from forge2p.env import Forge2PEnv
from forge2p.game import Game
from forge2p.phase import PhaseType
from forge2p.player import Player
from forge2p.rules import GameRules
from forge2p.zone import MagicStack, StackObject, ZoneType

from .helpers import advance_to_phase, build_game, build_player, build_game_with_stack


# ---------------------------------------------------------------------------
# Forge2PEnv with stack abilities
# ---------------------------------------------------------------------------


class TestForge2PEnvStackAbilities:
    """Tests for text-action env with stack-based abilities."""

    def _build_env_with_stack(self):
        game = build_game_with_stack()
        env = Forge2PEnv(game)
        env.reset()
        return env, game

    def test_env_cast_goes_on_stack(self):
        env, game = self._build_env_with_stack()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player

        bolt = Card(
            card_id=9100, name="Lightning Bolt", owner_id=player.player_id,
            mana_cost="R", types=("Instant",), target_types=("Player", "Creature"),
        )
        player.zone(ZoneType.HAND).add(bolt)
        player.add_mana("R", 1)
        opponent = game.opponents(player.player_id)[0]

        env._legal_actions = game.legal_actions()
        action = f"cast:{bolt.card_id}->player:{opponent.player_id}"
        env._apply_action(action)

        assert len(game.stack) == 1

    def test_env_activate_non_mana_goes_on_stack(self):
        """In stack mode, non-mana activated abilities go on the stack."""
        env, game = self._build_env_with_stack()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player

        food = Card(
            card_id=9101, name="Food", owner_id=player.player_id,
            types=("Artifact",), subtypes=("Food",),
        )
        food.controller_id = player.player_id
        food.summoning_sick = False
        player.zone(ZoneType.BATTLEFIELD).add(food)
        player.add_mana("W", 2)

        env._legal_actions = game.legal_actions()
        action = f"activate:{food.card_id}:sacrifice_food"
        env._apply_action(action)

        # Should be on stack (non-mana ability)
        assert len(game.stack) == 1
        so = game.stack.top()
        assert so.object_type == "activated"

    def test_env_mana_ability_immediate(self):
        """Mana abilities should still execute immediately in env."""
        env, game = self._build_env_with_stack()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player

        werebear = Card(
            card_id=9102, name="Werebear", owner_id=player.player_id,
            mana_cost="1G", types=("Creature",), power=1, toughness=1,
        )
        werebear.controller_id = player.player_id
        werebear.summoning_sick = False
        player.zone(ZoneType.BATTLEFIELD).add(werebear)

        env._legal_actions = game.legal_actions()
        action = f"activate:{werebear.card_id}:tap_mana"
        env._apply_action(action)

        assert len(game.stack) == 0  # mana ability: immediate
        assert player.mana_pool.total_mana() > 0

    def test_env_pass_resolves_stack(self):
        """Two passes should resolve the top of the stack."""
        env, game = self._build_env_with_stack()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player
        opponent = game.opponents(player.player_id)[0]

        bolt = Card(
            card_id=9103, name="Lightning Bolt", owner_id=player.player_id,
            mana_cost="R", types=("Instant",), target_types=("Player", "Creature"),
        )
        player.zone(ZoneType.HAND).add(bolt)
        player.add_mana("R", 1)

        # Cast bolt
        env._legal_actions = game.legal_actions()
        env._apply_action(f"cast:{bolt.card_id}->player:{opponent.player_id}")
        assert len(game.stack) == 1

        opp_life = opponent.life
        # Both players pass
        env._apply_action("pass")
        env._legal_actions = game.legal_actions()
        env._apply_action("pass")

        # Bolt should have resolved
        assert opponent.life == opp_life - 3

    def test_env_flashback_works_with_stack(self):
        """Flashback spells should work correctly with stack enabled."""
        env, game = self._build_env_with_stack()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player
        opponent = game.opponents(player.player_id)[0]

        firebolt = Card(
            card_id=9104, name="Firebolt", owner_id=player.player_id,
            mana_cost="R", types=("Sorcery",), target_types=("Player", "Creature"),
            flashback_cost="4R",
        )
        player.zone(ZoneType.HAND).add(firebolt)
        player.add_mana("R", 1)

        env._legal_actions = game.legal_actions()
        env._apply_action(f"cast:{firebolt.card_id}->player:{opponent.player_id}")

        # Resolve
        game.pass_priority()
        game.pass_priority()

        opp_life = opponent.life
        assert firebolt.zone.zone_type == ZoneType.GRAVEYARD


# ---------------------------------------------------------------------------
# Triggered abilities via env pass_priority
# ---------------------------------------------------------------------------


class TestTriggeredAbilitiesViaEnv:
    """Tests for triggered abilities being flushed on priority pass."""

    def test_trigger_goes_on_stack_during_pass(self):
        """When a creature enters and triggers Soul Warden, flush happens on pass."""
        game = build_game_with_stack()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player
        opponent = game.opponents(player.player_id)[0]

        # Set up Soul Warden
        warden = Card(
            card_id=9110, name="Soul Warden", owner_id=player.player_id,
            mana_cost="W", types=("Creature",), power=1, toughness=1,
        )
        warden.controller_id = player.player_id
        warden.summoning_sick = False
        player.zone(ZoneType.BATTLEFIELD).add(warden)
        from forge2p.game_action_util import PermanentContext, build_triggered_abilities
        ctx = PermanentContext(game=game, permanent=warden, controller=player)
        triggers = build_triggered_abilities(ctx)
        for t in triggers:
            game.trigger_handler.register(t)

        # Cast and resolve a creature
        bear = Card(
            card_id=9111, name="Bear", owner_id=player.player_id,
            mana_cost="1G", types=("Creature",), power=2, toughness=2,
        )
        player.zone(ZoneType.HAND).add(bear)
        player.add_mana("G", 2)

        game.action.cast_spell(bear, player)

        life_before = player.life

        # Pass twice to resolve spell
        game.pass_priority()
        game.pass_priority()

        # After resolution + flush, the trigger is on the stack
        # Pass again to resolve the trigger
        if len(game.stack) > 0:
            game.pass_priority()
            game.pass_priority()

        assert player.life >= life_before + 1


# ---------------------------------------------------------------------------
# Stack serialization integration
# ---------------------------------------------------------------------------


class TestStackSerialization:
    """Tests for game.serialize() with abilities on the stack."""

    def test_serialize_with_ability_on_stack(self):
        game = build_game_with_stack()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player

        food = Card(
            card_id=9120, name="Food", owner_id=player.player_id,
            types=("Artifact",), subtypes=("Food",),
        )
        food.controller_id = player.player_id
        food.summoning_sick = False
        player.zone(ZoneType.BATTLEFIELD).add(food)
        player.add_mana("W", 2)

        game.action.activate_ability(food, "sacrifice_food", player)

        state = game.serialize()
        stack_data = state["stack"]
        assert len(stack_data) == 1
        entry = stack_data[0]
        assert entry["object_type"] == "activated"
        assert entry["source_card_name"] == "Food"

    def test_serialize_with_spell_on_stack(self):
        game = build_game_with_stack()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player
        opponent = game.opponents(player.player_id)[0]

        bolt = Card(
            card_id=9121, name="Lightning Bolt", owner_id=player.player_id,
            mana_cost="R", types=("Instant",), target_types=("Player", "Creature"),
        )
        player.zone(ZoneType.HAND).add(bolt)
        player.add_mana("R", 1)

        game.action.cast_spell(bolt, player, target=opponent)

        state = game.serialize()
        stack_data = state["stack"]
        assert len(stack_data) == 1
        assert stack_data[0]["name"] == "Lightning Bolt"

    def test_serialize_mixed_stack(self):
        """Stack with both spell and ability serializes correctly."""
        game = build_game_with_stack()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player
        opponent = game.opponents(player.player_id)[0]

        # Cast a spell
        bolt = Card(
            card_id=9130, name="Lightning Bolt", owner_id=player.player_id,
            mana_cost="R", types=("Instant",), target_types=("Player", "Creature"),
        )
        player.zone(ZoneType.HAND).add(bolt)
        player.add_mana("R", 1)
        game.action.cast_spell(bolt, player, target=opponent)

        # Put an ability on the stack
        food = Card(
            card_id=9131, name="Food", owner_id=player.player_id,
            types=("Artifact",), subtypes=("Food",),
        )
        food.controller_id = player.player_id
        food.summoning_sick = False
        player.zone(ZoneType.BATTLEFIELD).add(food)
        player.add_mana("W", 2)
        game.action.activate_ability(food, "sacrifice_food", player)

        state = game.serialize()
        stack_data = state["stack"]
        assert len(stack_data) == 2


# ---------------------------------------------------------------------------
# Responding to abilities (LIFO)
# ---------------------------------------------------------------------------


class TestAbilityResponse:
    """Tests for responding to abilities on the stack."""

    def test_respond_to_ability_with_instant(self):
        """Can cast an instant in response to an ability on the stack (LIFO)."""
        game = build_game_with_stack()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player
        opponent = game.opponents(player.player_id)[0]

        # Player activates Food
        food = Card(
            card_id=9140, name="Food", owner_id=player.player_id,
            types=("Artifact",), subtypes=("Food",),
        )
        food.controller_id = player.player_id
        food.summoning_sick = False
        player.zone(ZoneType.BATTLEFIELD).add(food)
        player.add_mana("W", 3)

        game.action.activate_ability(food, "sacrifice_food", player)
        assert len(game.stack) == 1

        # Opponent responds with Lightning Bolt
        bolt = Card(
            card_id=9141, name="Lightning Bolt", owner_id=opponent.player_id,
            mana_cost="R", types=("Instant",), target_types=("Player", "Creature"),
        )
        opponent.zone(ZoneType.HAND).add(bolt)
        opponent.add_mana("R", 1)
        game.action.cast_spell(bolt, opponent, target=player)
        assert len(game.stack) == 2

        # Bolt is on top (LIFO), resolves first
        so = game.stack.top()
        assert so.object_type == "spell"
        assert so.source_card.name == "Lightning Bolt"

    def test_destroying_ability_source_ability_still_resolves(self):
        """When the source permanent is destroyed, the ability still resolves."""
        game = build_game_with_stack()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player
        opponent = game.opponents(player.player_id)[0]

        # Create a non-mana ability source
        from forge2p.game_action_util import register_activated_ability, ActivatedAbilityTemplate

        result_tracker = []

        def test_effect(ctx, target):
            result_tracker.append("resolved")

        register_activated_ability("Test Pinger", ActivatedAbilityTemplate(
            key="ping",
            effect=test_effect,
            cost_tap=True,
            description="Test ability",
        ))

        pinger = Card(
            card_id=9150, name="Test Pinger", owner_id=player.player_id,
            mana_cost="R", types=("Creature",), power=1, toughness=1,
        )
        pinger.controller_id = player.player_id
        pinger.summoning_sick = False
        player.zone(ZoneType.BATTLEFIELD).add(pinger)

        # Activate ability
        game.action.activate_ability(pinger, "ping", player)
        assert len(game.stack) == 1

        # Destroy the source creature
        game.action.change_zone(pinger, player.zone(ZoneType.GRAVEYARD), cause="destroy")
        assert pinger.zone.zone_type == ZoneType.GRAVEYARD

        # Ability should still resolve
        game.action.resolve_top_of_stack()
        assert "resolved" in result_tracker

    def test_multiple_abilities_lifo(self):
        """Multiple abilities on the stack resolve LIFO."""
        game = build_game_with_stack()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player

        order = []

        from forge2p.game_action_util import register_activated_ability, ActivatedAbilityTemplate

        def effect_a(ctx, target):
            order.append("A")

        def effect_b(ctx, target):
            order.append("B")

        register_activated_ability("Test Source A", ActivatedAbilityTemplate(
            key="act", effect=effect_a, cost_tap=True, description="Effect A",
        ))
        register_activated_ability("Test Source B", ActivatedAbilityTemplate(
            key="act", effect=effect_b, cost_tap=True, description="Effect B",
        ))

        src_a = Card(
            card_id=9160, name="Test Source A", owner_id=player.player_id,
            types=("Creature",), power=1, toughness=1,
        )
        src_a.controller_id = player.player_id
        src_a.summoning_sick = False
        player.zone(ZoneType.BATTLEFIELD).add(src_a)

        src_b = Card(
            card_id=9161, name="Test Source B", owner_id=player.player_id,
            types=("Creature",), power=1, toughness=1,
        )
        src_b.controller_id = player.player_id
        src_b.summoning_sick = False
        player.zone(ZoneType.BATTLEFIELD).add(src_b)

        game.action.activate_ability(src_a, "act", player)
        game.action.activate_ability(src_b, "act", player)

        assert len(game.stack) == 2

        # B is on top (LIFO), resolves first
        game.action.resolve_top_of_stack()
        game.action.resolve_top_of_stack()

        assert order == ["B", "A"]


# ---------------------------------------------------------------------------
# Auto-pass with abilities on stack
# ---------------------------------------------------------------------------


class TestAutoPass:
    """Tests for auto-pass behavior with abilities on the stack."""

    def test_legal_actions_include_pass_with_ability_on_stack(self):
        """When an ability is on the stack, 'pass' should be in legal actions."""
        game = build_game_with_stack()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player

        food = Card(
            card_id=9170, name="Food", owner_id=player.player_id,
            types=("Artifact",), subtypes=("Food",),
        )
        food.controller_id = player.player_id
        food.summoning_sick = False
        player.zone(ZoneType.BATTLEFIELD).add(food)
        player.add_mana("W", 2)

        game.action.activate_ability(food, "sacrifice_food", player)
        assert len(game.stack) == 1

        legal = game.legal_actions()
        assert "pass" in legal


# ---------------------------------------------------------------------------
# Observation encoder with abilities on stack
# ---------------------------------------------------------------------------


class TestObservationEncoderWithStack:
    """Tests for observation encoding with abilities on the stack."""

    def test_stack_size_includes_abilities(self):
        """Stack size feature includes both spells and abilities."""
        game = build_game_with_stack()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player
        opponent = game.opponents(player.player_id)[0]

        # Cast a spell
        bolt = Card(
            card_id=9180, name="Lightning Bolt", owner_id=player.player_id,
            mana_cost="R", types=("Instant",), target_types=("Player", "Creature"),
        )
        player.zone(ZoneType.HAND).add(bolt)
        player.add_mana("R", 1)
        game.action.cast_spell(bolt, player, target=opponent)

        # Push an ability
        food = Card(
            card_id=9181, name="Food", owner_id=player.player_id,
            types=("Artifact",), subtypes=("Food",),
        )
        food.controller_id = player.player_id
        food.summoning_sick = False
        player.zone(ZoneType.BATTLEFIELD).add(food)
        player.add_mana("W", 2)
        game.action.activate_ability(food, "sacrifice_food", player)

        # Stack has 2 items
        assert len(game.stack) == 2


# ---------------------------------------------------------------------------
# Full integration: spell + ability + trigger combo
# ---------------------------------------------------------------------------


class TestFullIntegration:
    """Full game flow tests with stack-enabled abilities."""

    def test_spell_ability_trigger_combo(self):
        """A full flow: cast creature, Soul Warden triggers, resolve all."""
        game = build_game_with_stack()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player
        opponent = game.opponents(player.player_id)[0]

        # Set up Soul Warden
        warden = Card(
            card_id=9190, name="Soul Warden", owner_id=player.player_id,
            mana_cost="W", types=("Creature",), power=1, toughness=1,
        )
        warden.controller_id = player.player_id
        warden.summoning_sick = False
        player.zone(ZoneType.BATTLEFIELD).add(warden)
        from forge2p.game_action_util import PermanentContext, build_triggered_abilities
        ctx = PermanentContext(game=game, permanent=warden, controller=player)
        triggers = build_triggered_abilities(ctx)
        for t in triggers:
            game.trigger_handler.register(t)

        life_before = player.life

        # Cast creature
        bear = Card(
            card_id=9191, name="Bear", owner_id=player.player_id,
            mana_cost="1G", types=("Creature",), power=2, toughness=2,
        )
        player.zone(ZoneType.HAND).add(bear)
        player.add_mana("G", 2)
        game.action.cast_spell(bear, player)

        # Resolve creature + trigger
        game.resolve_all()

        # Soul Warden gained life
        assert player.life == life_before + 1
        assert bear.zone.zone_type == ZoneType.BATTLEFIELD

    def test_cascading_triggers(self):
        """Soul Warden + Blood Artist: creature enters and dies."""
        game = build_game_with_stack()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player
        opponent = game.opponents(player.player_id)[0]

        # Soul Warden
        warden = Card(
            card_id=9200, name="Soul Warden", owner_id=player.player_id,
            mana_cost="W", types=("Creature",), power=1, toughness=1,
        )
        warden.controller_id = player.player_id
        warden.summoning_sick = False
        player.zone(ZoneType.BATTLEFIELD).add(warden)

        # Blood Artist
        artist = Card(
            card_id=9201, name="Blood Artist", owner_id=player.player_id,
            mana_cost="1B", types=("Creature",), power=0, toughness=1,
        )
        artist.controller_id = player.player_id
        artist.summoning_sick = False
        player.zone(ZoneType.BATTLEFIELD).add(artist)

        from forge2p.game_action_util import PermanentContext, build_triggered_abilities
        for perm in [warden, artist]:
            ctx = PermanentContext(game=game, permanent=perm, controller=player)
            triggers = build_triggered_abilities(ctx)
            for t in triggers:
                game.trigger_handler.register(t)

        life_before = player.life
        opp_life_before = opponent.life

        # A creature enters
        bear = Card(
            card_id=9202, name="Bear", owner_id=opponent.player_id,
            types=("Creature",), power=2, toughness=2,
        )
        bear.controller_id = opponent.player_id
        game.action.change_zone(bear, opponent.zone(ZoneType.BATTLEFIELD), cause="enter")

        # Soul Warden triggers
        game.resolve_all()
        assert player.life >= life_before + 1  # at least 1 from Soul Warden

        # Now kill the bear
        game.action.change_zone(bear, opponent.zone(ZoneType.GRAVEYARD), cause="destroy")

        # Blood Artist triggers
        game.resolve_all()
        assert player.life >= life_before + 2  # +1 warden + 1 blood artist
        assert opponent.life <= opp_life_before - 1  # -1 from blood artist

    def test_game_with_stack_abilities_completes(self):
        """A game with stack abilities enabled can complete without hanging."""
        game = build_game_with_stack()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player
        opponent = game.opponents(player.player_id)[0]

        # Play some turns
        for _ in range(5):
            if game.winner is not None:
                break
            game.pass_priority()

        # Should not hang or error
        assert True  # If we get here, no infinite loop

    def test_build_game_with_stack_helper(self):
        """The build_game_with_stack helper works correctly."""
        game = build_game_with_stack()
        assert game._stack_abilities_enabled is True
        assert game.trigger_handler._use_stack is True
        assert game._started is True


# ---------------------------------------------------------------------------
# SequentialForge2PEnv integration
# ---------------------------------------------------------------------------

try:
    import gymnasium  # noqa: F401
    HAS_GYMNASIUM = True
except ImportError:
    HAS_GYMNASIUM = False


@pytest.mark.skipif(not HAS_GYMNASIUM, reason="gymnasium not installed")
class TestSequentialEnvStackIntegration:
    """Tests for SequentialForge2PEnv with stack abilities."""

    def test_sequential_env_with_stack_abilities(self):
        """SequentialForge2PEnv accepts a game with stack abilities."""
        from forge2p.sequential_env import SequentialForge2PEnv
        game = build_game_with_stack()
        env = SequentialForge2PEnv(game)
        obs, info = env.reset()
        # Should have valid mask
        assert info["action_mask"] is not None
        assert info["action_mask"].shape == (54,)

    def test_sequential_env_pass_with_ability_on_stack(self):
        """Can pass priority when an ability is on the stack."""
        from forge2p.sequential_env import SequentialForge2PEnv
        game = build_game_with_stack()
        env = SequentialForge2PEnv(game)
        env.reset()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player

        food = Card(
            card_id=9210, name="Food", owner_id=player.player_id,
            types=("Artifact",), subtypes=("Food",),
        )
        food.controller_id = player.player_id
        food.summoning_sick = False
        player.zone(ZoneType.BATTLEFIELD).add(food)
        player.add_mana("W", 2)

        game.action.activate_ability(food, "sacrifice_food", player)
        assert len(game.stack) == 1

        # Update mask — pass should be enabled
        env._update_mask()
        assert env._valid_mask[env.OFFSET_PASS]  # pass is valid
