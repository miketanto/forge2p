"""Tests for Charm (modal spells) and Choice APIs (W2 Sprint 4)."""

import pytest

from forge2p.card import Card
from forge2p.card_script.api_types import ApiType
from forge2p.card_script.ability_engine import (
    AbilityEngine,
    AbilityContext,
    build_default_engine,
    _parse_svar_string,
)
from forge2p.sequential_env import InteractionState
from forge2p.zone import ZoneType
from .helpers import build_game


# ---------------------------------------------------------------------------
# Phase 1: Charm ApiType — Framework
# ---------------------------------------------------------------------------


class TestCharmApiType:
    """Verify Charm is in the ApiType enum."""

    def test_charm_enum_exists(self):
        assert hasattr(ApiType, "Charm")
        assert ApiType.Charm.value == "Charm"

    def test_charm_in_all_api_types(self):
        names = [e.name for e in ApiType]
        assert "Charm" in names


class TestCharmHandler:
    """Test the _handle_charm() handler."""

    def _make_engine_with_tracking(self):
        """Build a default engine with tracking for GainLife and DealDamage."""
        engine = build_default_engine()
        return engine

    def test_simple_2mode_charm_auto_picks_first(self):
        """A 2-mode Charm auto-picks mode 1 (DealDamage) when no RL interaction."""
        game = build_game()
        p1 = game.players[0]

        source = Card(card_id=900, name="Test Charm", owner_id=p1.player_id)

        # Create a creature target for deal damage
        target_creature = Card(
            card_id=901, name="Target Creature", owner_id=game.players[1].player_id,
            power=3, toughness=3, types=("Creature",),
        )
        game.players[1].zone(ZoneType.BATTLEFIELD).add(target_creature)

        engine = build_default_engine()

        # Charm params: choose one of two modes
        # Mode1 = DealDamage 3 to creature, Mode2 = GainLife 4
        params = {
            "api_type": "Charm",
            "CharmNum$": "1",
            "CharmChoice1$": "Mode1",
            "CharmChoice2$": "Mode2",
        }
        svars = {
            "Mode1": "DB$ DealDamage | NumDmg$ 3 | Defined$ TriggeredCard",
            "Mode2": "DB$ GainLife | Defined$ You | LifeAmount$ 4",
        }

        # Auto-pick should pick mode 1 → deal 3 damage to target_creature
        engine.execute_charm(params, game, p1, source, target=target_creature, svars=svars)

        assert target_creature.damage_marked == 3

    def test_3mode_charm_each_mode_selectable(self):
        """Verify each mode of a 3-mode Charm can be individually selected."""
        game = build_game()
        p1 = game.players[0]
        source = Card(card_id=910, name="Triple Charm", owner_id=p1.player_id)

        engine = build_default_engine()

        params = {
            "api_type": "Charm",
            "CharmNum$": "1",
            "CharmChoice1$": "ModeA",
            "CharmChoice2$": "ModeB",
            "CharmChoice3$": "ModeC",
        }
        svars = {
            "ModeA": "DB$ GainLife | Defined$ You | LifeAmount$ 2",
            "ModeB": "DB$ GainLife | Defined$ You | LifeAmount$ 5",
            "ModeC": "DB$ GainLife | Defined$ You | LifeAmount$ 10",
        }

        starting_life = p1.life

        # Force mode 2 (ModeB)
        engine.execute_charm(params, game, p1, source, target=None, svars=svars, chosen_mode=2)
        assert p1.life == starting_life + 5

    def test_charm_default_mode_is_1(self):
        """When no mode is explicitly chosen, default to mode 1."""
        game = build_game()
        p1 = game.players[0]
        source = Card(card_id=920, name="Default Charm", owner_id=p1.player_id)

        engine = build_default_engine()

        params = {
            "api_type": "Charm",
            "CharmNum$": "1",
            "CharmChoice1$": "M1",
            "CharmChoice2$": "M2",
        }
        svars = {
            "M1": "DB$ GainLife | Defined$ You | LifeAmount$ 7",
            "M2": "DB$ GainLife | Defined$ You | LifeAmount$ 3",
        }

        starting_life = p1.life
        engine.execute_charm(params, game, p1, source, target=None, svars=svars)
        assert p1.life == starting_life + 7


class TestCharmRegisteredInEngine:
    """Verify Charm handler is registered in the default engine."""

    def test_charm_registered(self):
        engine = build_default_engine()
        assert ApiType.Charm in engine._handlers

    def test_charm_via_execute_with_svars(self):
        """Cast a Charm spell through execute_with_svars, verify effect resolves."""
        game = build_game()
        p1 = game.players[0]
        source = Card(card_id=930, name="Charm Spell", owner_id=p1.player_id)

        engine = build_default_engine()

        params = {
            "api_type": "Charm",
            "CharmNum$": "1",
            "CharmChoice1$": "M1",
            "CharmChoice2$": "M2",
        }
        svars = {
            "M1": "DB$ GainLife | Defined$ You | LifeAmount$ 3",
            "M2": "DB$ DealDamage | NumDmg$ 2 | Defined$ You",
        }

        starting_life = p1.life
        engine.execute_with_svars(params, game, p1, source, target=None, svars=svars)
        # Auto-picks mode 1 → gain 3 life
        assert p1.life == starting_life + 3


# ---------------------------------------------------------------------------
# Phase 2: Charm RL Integration (InteractionState)
# ---------------------------------------------------------------------------


class TestCharmInteractionState:
    """Test SELECT_CHARM_MODE interaction state in RL env."""

    def test_select_charm_mode_enum_exists(self):
        """InteractionState should have SELECT_CHARM_MODE."""
        assert hasattr(InteractionState, "SELECT_CHARM_MODE")

    def test_pending_charm_sets_interaction_state(self):
        """When game has _pending_charm, env enters SELECT_CHARM_MODE."""
        game = build_game()
        p1 = game.players[0]

        # Set up a pending charm on the game
        game._pending_charm = {
            "modes": ["M1", "M2"],
            "svars": {
                "M1": "DB$ GainLife | Defined$ You | LifeAmount$ 3",
                "M2": "DB$ GainLife | Defined$ You | LifeAmount$ 5",
            },
            "controller": p1,
            "card": Card(card_id=940, name="Pending Charm", owner_id=p1.player_id),
            "target": None,
            "remaining_picks": 1,
            "chosen_modes": [],
        }

        from forge2p.sequential_env import SequentialForge2PEnv
        env = SequentialForge2PEnv(game)
        env._update_mask()

        assert env._interaction_state == InteractionState.SELECT_CHARM_MODE

    def test_charm_mode_action_mask(self):
        """In SELECT_CHARM_MODE, only mode hand slots should be valid."""
        game = build_game()
        p1 = game.players[0]

        game._pending_charm = {
            "modes": ["M1", "M2", "M3"],
            "svars": {
                "M1": "DB$ GainLife | Defined$ You | LifeAmount$ 3",
                "M2": "DB$ GainLife | Defined$ You | LifeAmount$ 5",
                "M3": "DB$ GainLife | Defined$ You | LifeAmount$ 7",
            },
            "controller": p1,
            "card": Card(card_id=941, name="3-Mode Charm", owner_id=p1.player_id),
            "target": None,
            "remaining_picks": 1,
            "chosen_modes": [],
        }

        from forge2p.sequential_env import SequentialForge2PEnv
        env = SequentialForge2PEnv(game)
        env._update_mask()

        # Only hand slots 0, 1, 2 should be valid (3 modes)
        assert env._valid_mask[0] == True   # mode 1
        assert env._valid_mask[1] == True   # mode 2
        assert env._valid_mask[2] == True   # mode 3
        assert env._valid_mask[3] == False  # no mode 4
        # All other slots should be masked
        assert env._valid_mask[env.OFFSET_PASS] == False
        assert env._valid_mask[env.OFFSET_CONFIRM] == False
        assert sum(env._valid_mask) == 3

    def test_charm_mode_selection_resolves_effect(self):
        """Agent picks mode 2 in SELECT_CHARM_MODE → mode 2 effect fires."""
        game = build_game()
        p1 = game.players[0]

        game._pending_charm = {
            "modes": ["M1", "M2"],
            "svars": {
                "M1": "DB$ GainLife | Defined$ You | LifeAmount$ 3",
                "M2": "DB$ GainLife | Defined$ You | LifeAmount$ 10",
            },
            "controller": p1,
            "card": Card(card_id=942, name="Choice Charm", owner_id=p1.player_id),
            "target": None,
            "remaining_picks": 1,
            "chosen_modes": [],
        }

        from forge2p.sequential_env import SequentialForge2PEnv
        env = SequentialForge2PEnv(game)
        env._update_mask()

        assert env._interaction_state == InteractionState.SELECT_CHARM_MODE

        starting_life = p1.life
        # Pick mode 2 (hand slot 1)
        env.step(1)

        assert p1.life == starting_life + 10
        assert not hasattr(game, "_pending_charm") or game._pending_charm is None

    def test_charm_choose_two_modes(self):
        """CharmNum$ 2 → pick mode 1, then mode 2, both effects fire."""
        game = build_game()
        p1 = game.players[0]

        game._pending_charm = {
            "modes": ["M1", "M2", "M3"],
            "svars": {
                "M1": "DB$ GainLife | Defined$ You | LifeAmount$ 3",
                "M2": "DB$ GainLife | Defined$ You | LifeAmount$ 5",
                "M3": "DB$ GainLife | Defined$ You | LifeAmount$ 7",
            },
            "controller": p1,
            "card": Card(card_id=943, name="Two-Pick Charm", owner_id=p1.player_id),
            "target": None,
            "remaining_picks": 2,
            "chosen_modes": [],
        }

        from forge2p.sequential_env import SequentialForge2PEnv
        env = SequentialForge2PEnv(game)
        env._update_mask()

        assert env._interaction_state == InteractionState.SELECT_CHARM_MODE
        assert sum(env._valid_mask) == 3  # all 3 modes available

        starting_life = p1.life

        # Pick mode 1 (hand slot 0)
        env.step(0)
        assert p1.life == starting_life + 3
        # Should still be in SELECT_CHARM_MODE for second pick
        assert env._interaction_state == InteractionState.SELECT_CHARM_MODE
        # Mode 1 (slot 0) should now be masked out
        assert env._valid_mask[0] == False
        assert env._valid_mask[1] == True
        assert env._valid_mask[2] == True

        # Pick mode 3 (hand slot 2)
        env.step(2)
        assert p1.life == starting_life + 3 + 7
        # Charm fully resolved
        assert not hasattr(game, "_pending_charm") or game._pending_charm is None
        assert env._interaction_state == InteractionState.NEUTRAL
