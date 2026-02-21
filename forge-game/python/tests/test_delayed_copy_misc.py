"""Tests for W4 Sprint 4: Delayed Triggers, Copy, Misc APIs, Keywords."""

from __future__ import annotations

import pytest

from forge2p.card import Card
from forge2p.card_script.ability_engine import AbilityContext, build_default_engine
from forge2p.card_script.api_types import ApiType
from forge2p.events import Event, EventType
from forge2p.trigger import (
    DelayedTrigger,
    DelayedTriggerDuration,
    Trigger,
    TriggerHandler,
)


# ---------------------------------------------------------------------------
# Phase 1: Delayed Trigger Infrastructure
# ---------------------------------------------------------------------------


class TestDelayedTriggerEndOfTurn:
    """Delayed trigger that fires at end of turn, then auto-removes."""

    def test_fires_at_end_step(self):
        handler = TriggerHandler()
        fired = []

        dt = DelayedTrigger(
            event_type=EventType.PHASE_CHANGED,
            condition=lambda e: e.payload.get("current") == "END",
            effect=lambda e: fired.append("end_step_fired"),
            duration=DelayedTriggerDuration.UntilEndOfTurn,
            controller_id=0,
            description="fire at end of turn",
        )
        handler.register_delayed(dt)

        # Simulate end step phase change
        handler.dispatch(Event(EventType.PHASE_CHANGED, {"current": "END"}))
        assert fired == ["end_step_fired"]

    def test_auto_removes_after_firing(self):
        handler = TriggerHandler()
        fired = []

        dt = DelayedTrigger(
            event_type=EventType.PHASE_CHANGED,
            condition=lambda e: e.payload.get("current") == "END",
            effect=lambda e: fired.append("fired"),
            duration=DelayedTriggerDuration.UntilEndOfTurn,
            controller_id=0,
        )
        handler.register_delayed(dt)

        # First dispatch: fires
        handler.dispatch(Event(EventType.PHASE_CHANGED, {"current": "END"}))
        assert len(fired) == 1

        # Second dispatch: should NOT fire (auto-removed)
        handler.dispatch(Event(EventType.PHASE_CHANGED, {"current": "END"}))
        assert len(fired) == 1

    def test_does_not_fire_on_wrong_phase(self):
        handler = TriggerHandler()
        fired = []

        dt = DelayedTrigger(
            event_type=EventType.PHASE_CHANGED,
            condition=lambda e: e.payload.get("current") == "END",
            effect=lambda e: fired.append("fired"),
            duration=DelayedTriggerDuration.UntilEndOfTurn,
            controller_id=0,
        )
        handler.register_delayed(dt)

        # Main phase — should not trigger
        handler.dispatch(Event(EventType.PHASE_CHANGED, {"current": "MAIN_PRECOMBAT"}))
        assert fired == []


class TestDelayedTriggerNextUpkeep:
    """Delayed trigger that fires at controller's next upkeep, then auto-removes."""

    def test_fires_at_upkeep(self):
        handler = TriggerHandler()
        fired = []

        dt = DelayedTrigger(
            event_type=EventType.PHASE_CHANGED,
            condition=lambda e: e.payload.get("current") == "UPKEEP",
            effect=lambda e: fired.append("upkeep_fired"),
            duration=DelayedTriggerDuration.UntilYourNextUpkeep,
            controller_id=0,
        )
        handler.register_delayed(dt)

        # Simulate upkeep
        handler.dispatch(Event(EventType.PHASE_CHANGED, {"current": "UPKEEP"}))
        assert fired == ["upkeep_fired"]

    def test_auto_removes_after_upkeep(self):
        handler = TriggerHandler()
        fired = []

        dt = DelayedTrigger(
            event_type=EventType.PHASE_CHANGED,
            condition=lambda e: e.payload.get("current") == "UPKEEP",
            effect=lambda e: fired.append("fired"),
            duration=DelayedTriggerDuration.UntilYourNextUpkeep,
            controller_id=0,
        )
        handler.register_delayed(dt)

        handler.dispatch(Event(EventType.PHASE_CHANGED, {"current": "UPKEEP"}))
        assert len(fired) == 1

        # Second upkeep: should not fire
        handler.dispatch(Event(EventType.PHASE_CHANGED, {"current": "UPKEEP"}))
        assert len(fired) == 1


class TestDelayedTriggerOneShot:
    """OneShot delayed trigger: fires once when condition met, then removes."""

    def test_fires_on_matching_event(self):
        handler = TriggerHandler()
        fired = []

        dt = DelayedTrigger(
            event_type=EventType.CARD_CAST,
            condition=lambda e: True,
            effect=lambda e: fired.append("cast_fired"),
            duration=DelayedTriggerDuration.OneShot,
            controller_id=0,
        )
        handler.register_delayed(dt)

        handler.dispatch(Event(EventType.CARD_CAST, {"card_id": 1}))
        assert fired == ["cast_fired"]

    def test_auto_removes_after_one_fire(self):
        handler = TriggerHandler()
        fired = []

        dt = DelayedTrigger(
            event_type=EventType.CARD_CAST,
            condition=lambda e: True,
            effect=lambda e: fired.append("fired"),
            duration=DelayedTriggerDuration.OneShot,
            controller_id=0,
        )
        handler.register_delayed(dt)

        handler.dispatch(Event(EventType.CARD_CAST, {"card_id": 1}))
        handler.dispatch(Event(EventType.CARD_CAST, {"card_id": 2}))
        assert len(fired) == 1


class TestDelayedTriggerCoexistence:
    """Delayed triggers coexist with regular triggers."""

    def test_regular_and_delayed_both_fire(self):
        handler = TriggerHandler()
        regular_fired = []
        delayed_fired = []

        # Regular trigger (fires every time)
        reg = Trigger(
            event_type=EventType.CARD_CAST,
            condition=lambda e: True,
            effect=lambda e: regular_fired.append("regular"),
        )
        handler.register(reg)

        # Delayed trigger (fires once)
        dt = DelayedTrigger(
            event_type=EventType.CARD_CAST,
            condition=lambda e: True,
            effect=lambda e: delayed_fired.append("delayed"),
            duration=DelayedTriggerDuration.OneShot,
            controller_id=0,
        )
        handler.register_delayed(dt)

        handler.dispatch(Event(EventType.CARD_CAST, {"card_id": 1}))
        assert regular_fired == ["regular"]
        assert delayed_fired == ["delayed"]

        handler.dispatch(Event(EventType.CARD_CAST, {"card_id": 2}))
        assert regular_fired == ["regular", "regular"]
        assert delayed_fired == ["delayed"]  # still only once

    def test_multiple_delayed_triggers(self):
        handler = TriggerHandler()
        fired_a = []
        fired_b = []

        dt_a = DelayedTrigger(
            event_type=EventType.PHASE_CHANGED,
            condition=lambda e: e.payload.get("current") == "END",
            effect=lambda e: fired_a.append("a"),
            duration=DelayedTriggerDuration.UntilEndOfTurn,
            controller_id=0,
        )
        dt_b = DelayedTrigger(
            event_type=EventType.PHASE_CHANGED,
            condition=lambda e: e.payload.get("current") == "END",
            effect=lambda e: fired_b.append("b"),
            duration=DelayedTriggerDuration.UntilEndOfTurn,
            controller_id=1,
        )
        handler.register_delayed(dt_a)
        handler.register_delayed(dt_b)

        handler.dispatch(Event(EventType.PHASE_CHANGED, {"current": "END"}))
        assert fired_a == ["a"]
        assert fired_b == ["b"]

        # Both should be removed
        handler.dispatch(Event(EventType.PHASE_CHANGED, {"current": "END"}))
        assert fired_a == ["a"]
        assert fired_b == ["b"]

    def test_clear_delayed_triggers(self):
        handler = TriggerHandler()
        fired = []

        dt = DelayedTrigger(
            event_type=EventType.CARD_CAST,
            condition=lambda e: True,
            effect=lambda e: fired.append("fired"),
            duration=DelayedTriggerDuration.OneShot,
            controller_id=0,
        )
        handler.register_delayed(dt)
        handler.clear_delayed()

        handler.dispatch(Event(EventType.CARD_CAST, {"card_id": 1}))
        assert fired == []


# ---------------------------------------------------------------------------
# Phase 1 Task 2: DelayedTrigger ApiType Handler
# ---------------------------------------------------------------------------


def _make_game_with_trigger_handler():
    """Create a minimal game-like object with trigger_handler for testing."""
    from forge2p.game import Game
    from forge2p.player import Player

    p0 = Player(player_id=0, name="P0")
    p1 = Player(player_id=1, name="P1")
    game = Game(players=[p0, p1], random_seed=42)
    return game


class TestDelayedTriggerApiType:
    """Test the DelayedTrigger ApiType enum and handler."""

    def test_api_type_exists(self):
        assert ApiType.DelayedTrigger.value == "DelayedTrigger"

    def test_handler_registered_in_default_engine(self):
        engine = build_default_engine()
        assert ApiType.DelayedTrigger in engine._handlers

    def test_phase_end_of_turn_registers_delayed_trigger(self):
        """Handler creates a delayed trigger that fires at end of turn."""
        game = _make_game_with_trigger_handler()
        engine = build_default_engine()

        source = Card(card_id=100, name="Test Card", owner_id=0, types=("Creature",))
        fired = []

        # The handler should register a delayed trigger
        # We'll use a simplified Execute$ that we track via a patched resolver
        params = {
            "api_type": "DelayedTrigger",
            "Mode$": "Phase",
            "Phase$": "End of Turn",
            "Execute$": "TrigReturn",
            "TriggerDescription$": "Return at end of turn",
        }

        ctx = AbilityContext(
            game=game,
            controller=game.players[0],
            card=source,
            target=None,
            params=params,
        )

        # Track that a delayed trigger was registered
        initial_delayed_count = len(game.trigger_handler._delayed)
        engine._handlers[ApiType.DelayedTrigger](ctx)
        assert len(game.trigger_handler._delayed) == initial_delayed_count + 1

        # The delayed trigger should fire on END phase
        dt = game.trigger_handler._delayed[-1]
        assert dt.event_type == EventType.PHASE_CHANGED
        assert dt.controller_id == 0

        # Verify condition matches END phase
        end_event = Event(EventType.PHASE_CHANGED, {"current": "END"})
        assert dt.condition(end_event) is True

        # Verify condition doesn't match other phases
        main_event = Event(EventType.PHASE_CHANGED, {"current": "MAIN_PRECOMBAT"})
        assert dt.condition(main_event) is False

    def test_spell_cast_mode_registers_delayed_trigger(self):
        """Handler creates a OneShot delayed trigger for spell cast mode."""
        game = _make_game_with_trigger_handler()
        engine = build_default_engine()

        source = Card(card_id=101, name="Teach by Example", owner_id=0, types=("Instant",))

        params = {
            "api_type": "DelayedTrigger",
            "Mode$": "SpellCast",
            "Execute$": "EffTrigCopy",
            "ThisTurn$": "True",
            "ValidCard$": "Instant,Sorcery",
            "ValidActivatingPlayer$": "You",
        }

        ctx = AbilityContext(
            game=game,
            controller=game.players[0],
            card=source,
            target=None,
            params=params,
        )

        initial_count = len(game.trigger_handler._delayed)
        engine._handlers[ApiType.DelayedTrigger](ctx)
        assert len(game.trigger_handler._delayed) == initial_count + 1

        dt = game.trigger_handler._delayed[-1]
        assert dt.event_type == EventType.CARD_CAST
        assert dt.duration == DelayedTriggerDuration.OneShot

    def test_delayed_trigger_fires_and_removes_via_dispatch(self):
        """End-to-end: handler registers trigger, trigger fires at END, then is removed."""
        game = _make_game_with_trigger_handler()
        engine = build_default_engine()

        source = Card(card_id=102, name="Flicker", owner_id=0, types=("Instant",))

        params = {
            "api_type": "DelayedTrigger",
            "Mode$": "Phase",
            "Phase$": "End of Turn",
            "Execute$": "TrigReturn",
        }

        ctx = AbilityContext(
            game=game,
            controller=game.players[0],
            card=source,
            target=None,
            params=params,
        )

        engine._handlers[ApiType.DelayedTrigger](ctx)
        assert len(game.trigger_handler._delayed) == 1

        # Fire END phase event
        game.trigger_handler.dispatch(Event(EventType.PHASE_CHANGED, {"current": "END"}))
        # Should be auto-removed
        assert len(game.trigger_handler._delayed) == 0


# ---------------------------------------------------------------------------
# Phase 1 Task 3: ImmediateTrigger ApiType Handler
# ---------------------------------------------------------------------------


class TestImmediateTriggerApiType:
    """Test the ImmediateTrigger ApiType enum and handler."""

    def test_api_type_exists(self):
        assert ApiType.ImmediateTrigger.value == "ImmediateTrigger"

    def test_handler_registered_in_default_engine(self):
        engine = build_default_engine()
        assert ApiType.ImmediateTrigger in engine._handlers

    def test_handler_does_not_register_delayed_trigger(self):
        """ImmediateTrigger fires now, so no delayed trigger is registered."""
        game = _make_game_with_trigger_handler()
        engine = build_default_engine()

        source = Card(card_id=200, name="Faebloom Trick", owner_id=0, types=("Instant",))

        params = {
            "api_type": "ImmediateTrigger",
            "Execute$": "TrigTap",
            "TriggerDescription$": "When you do, tap target creature",
        }

        ctx = AbilityContext(
            game=game,
            controller=game.players[0],
            card=source,
            target=None,
            params=params,
        )

        initial_delayed_count = len(game.trigger_handler._delayed)
        engine._handlers[ApiType.ImmediateTrigger](ctx)
        # ImmediateTrigger should NOT register a delayed trigger
        assert len(game.trigger_handler._delayed) == initial_delayed_count


# ---------------------------------------------------------------------------
# Phase 2: CopySpellAbility
# ---------------------------------------------------------------------------


class TestCopySpellAbility:
    """Test the CopySpellAbility ApiType enum and handler."""

    def test_api_type_exists(self):
        assert ApiType.CopySpellAbility.value == "CopySpellAbility"

    def test_handler_registered_in_default_engine(self):
        engine = build_default_engine()
        assert ApiType.CopySpellAbility in engine._handlers

    def test_copy_spell_on_stack(self):
        """Copy a spell on the stack creates a second copy."""
        game = _make_game_with_trigger_handler()
        engine = build_default_engine()

        # Put a Lightning Bolt on the stack
        bolt = Card(
            card_id=300, name="Lightning Bolt", owner_id=0,
            mana_cost="R", types=("Instant",),
            target_types=("Creature", "Player"),
            controller_id=0,
        )
        game.stack.push(bolt)
        assert len(game.stack) == 1

        # Copy it
        source = Card(card_id=301, name="Copy Source", owner_id=0, types=("Instant",))
        params = {
            "api_type": "CopySpellAbility",
            "Defined$": "TriggeredSpellAbility",
        }

        ctx = AbilityContext(
            game=game,
            controller=game.players[0],
            card=source,
            target=bolt,
            params=params,
        )

        engine._handlers[ApiType.CopySpellAbility](ctx)
        # Stack should now have 2 items: original + copy
        assert len(game.stack) == 2

    def test_copy_has_same_name_and_properties(self):
        """The copy has the same name, types, and stats as the original."""
        game = _make_game_with_trigger_handler()
        engine = build_default_engine()

        bolt = Card(
            card_id=310, name="Lightning Bolt", owner_id=0,
            mana_cost="R", types=("Instant",),
            target_types=("Creature", "Player"),
            controller_id=0,
        )
        game.stack.push(bolt)

        source = Card(card_id=311, name="Copy Source", owner_id=0, types=("Instant",))
        params = {"api_type": "CopySpellAbility"}

        ctx = AbilityContext(
            game=game,
            controller=game.players[0],
            card=source,
            target=bolt,
            params=params,
        )

        engine._handlers[ApiType.CopySpellAbility](ctx)
        copy = game.stack.cards[-1]  # top of stack = newest
        assert copy.name == "Lightning Bolt"
        assert copy.types == ("Instant",)
        assert copy.mana_cost == "R"
        assert copy.card_id != bolt.card_id  # different card_id
        assert copy.is_token  # copies are treated as tokens

    def test_copy_default_targets_top_of_stack(self):
        """Without explicit target, copies the top spell on the stack."""
        game = _make_game_with_trigger_handler()
        engine = build_default_engine()

        bolt = Card(
            card_id=320, name="Lightning Bolt", owner_id=0,
            mana_cost="R", types=("Instant",),
            controller_id=0,
        )
        growth = Card(
            card_id=321, name="Giant Growth", owner_id=0,
            mana_cost="G", types=("Instant",),
            controller_id=0,
        )
        game.stack.push(bolt)
        game.stack.push(growth)

        source = Card(card_id=322, name="Copy Source", owner_id=0, types=("Instant",))
        params = {"api_type": "CopySpellAbility"}

        ctx = AbilityContext(
            game=game,
            controller=game.players[0],
            card=source,
            target=None,  # no explicit target
            params=params,
        )

        engine._handlers[ApiType.CopySpellAbility](ctx)
        assert len(game.stack) == 3
        copy = game.stack.cards[-1]
        # Should copy the top of stack (growth), not the bottom (bolt)
        assert copy.name == "Giant Growth"


# ---------------------------------------------------------------------------
# Phase 3: Counter Manipulation APIs
# ---------------------------------------------------------------------------


def _make_creature_with_counters(card_id, name, owner_id, counter_type, count, game=None):
    """Helper: create a creature and optionally add to a game's battlefield."""
    from forge2p.zone import ZoneType
    card = Card(
        card_id=card_id, name=name, owner_id=owner_id,
        types=("Creature",), power=2, toughness=2,
        controller_id=owner_id,
    )
    card.add_counters(counter_type, count)
    if game is not None:
        game.players[owner_id].zone(ZoneType.BATTLEFIELD).add(card)
    return card


class TestMultiplyCounter:
    """Test MultiplyCounter ApiType: double/multiply counters on a permanent."""

    def test_api_type_exists(self):
        assert ApiType.MultiplyCounter.value == "MultiplyCounter"

    def test_double_counters(self):
        game = _make_game_with_trigger_handler()
        engine = build_default_engine()

        creature = _make_creature_with_counters(400, "Target", 0, "P1P1", 3, game)
        source = Card(card_id=401, name="Doubler", owner_id=0, types=("Instant",))

        params = {
            "api_type": "MultiplyCounter",
            "CounterType$": "P1P1",
            "Multiplier$": "2",
        }
        ctx = AbilityContext(game=game, controller=game.players[0],
                            card=source, target=creature, params=params)
        engine._handlers[ApiType.MultiplyCounter](ctx)
        assert creature.counters.get("P1P1") == 6

    def test_multiply_zero_counters(self):
        game = _make_game_with_trigger_handler()
        engine = build_default_engine()

        creature = Card(card_id=402, name="Empty", owner_id=0,
                       types=("Creature",), power=1, toughness=1, controller_id=0)
        from forge2p.zone import ZoneType
        game.players[0].zone(ZoneType.BATTLEFIELD).add(creature)

        source = Card(card_id=403, name="Doubler", owner_id=0, types=("Instant",))
        params = {
            "api_type": "MultiplyCounter",
            "CounterType$": "P1P1",
        }
        ctx = AbilityContext(game=game, controller=game.players[0],
                            card=source, target=creature, params=params)
        engine._handlers[ApiType.MultiplyCounter](ctx)
        assert creature.counters.get("P1P1", 0) == 0

    def test_triple_counters(self):
        game = _make_game_with_trigger_handler()
        engine = build_default_engine()

        creature = _make_creature_with_counters(404, "Target", 0, "P1P1", 2, game)
        source = Card(card_id=405, name="Tripler", owner_id=0, types=("Instant",))

        params = {
            "api_type": "MultiplyCounter",
            "CounterType$": "P1P1",
            "Multiplier$": "3",
        }
        ctx = AbilityContext(game=game, controller=game.players[0],
                            card=source, target=creature, params=params)
        engine._handlers[ApiType.MultiplyCounter](ctx)
        assert creature.counters.get("P1P1") == 6


class TestPutCounterAll:
    """Test PutCounterAll ApiType: put counters on all matching cards."""

    def test_api_type_exists(self):
        assert ApiType.PutCounterAll.value == "PutCounterAll"

    def test_put_counter_on_all_your_creatures(self):
        game = _make_game_with_trigger_handler()
        engine = build_default_engine()
        from forge2p.zone import ZoneType

        c1 = Card(card_id=410, name="Bear", owner_id=0, types=("Creature",),
                  power=2, toughness=2, controller_id=0)
        c2 = Card(card_id=411, name="Elk", owner_id=0, types=("Creature",),
                  power=3, toughness=3, controller_id=0)
        c3 = Card(card_id=412, name="Opp Bear", owner_id=1, types=("Creature",),
                  power=2, toughness=2, controller_id=1)
        game.players[0].zone(ZoneType.BATTLEFIELD).add(c1)
        game.players[0].zone(ZoneType.BATTLEFIELD).add(c2)
        game.players[1].zone(ZoneType.BATTLEFIELD).add(c3)

        source = Card(card_id=413, name="Source", owner_id=0, types=("Enchantment",))
        params = {
            "api_type": "PutCounterAll",
            "ValidCards$": "Creature.YouCtrl",
            "CounterType$": "P1P1",
            "CounterNum$": "1",
        }
        ctx = AbilityContext(game=game, controller=game.players[0],
                            card=source, target=None, params=params)
        engine._handlers[ApiType.PutCounterAll](ctx)
        assert c1.counters.get("P1P1") == 1
        assert c2.counters.get("P1P1") == 1
        assert c3.counters.get("P1P1", 0) == 0  # opponent's creature unaffected

    def test_put_multiple_counters(self):
        game = _make_game_with_trigger_handler()
        engine = build_default_engine()
        from forge2p.zone import ZoneType

        c1 = Card(card_id=414, name="Bear", owner_id=0, types=("Creature",),
                  power=2, toughness=2, controller_id=0)
        game.players[0].zone(ZoneType.BATTLEFIELD).add(c1)

        source = Card(card_id=415, name="Source", owner_id=0, types=("Sorcery",))
        params = {
            "api_type": "PutCounterAll",
            "ValidCards$": "Creature",
            "CounterType$": "P1P1",
            "CounterNum$": "3",
        }
        ctx = AbilityContext(game=game, controller=game.players[0],
                            card=source, target=None, params=params)
        engine._handlers[ApiType.PutCounterAll](ctx)
        assert c1.counters.get("P1P1") == 3


class TestRemoveCounterHandler:
    """Test RemoveCounter handler improvements."""

    def test_remove_counter_from_target(self):
        game = _make_game_with_trigger_handler()
        engine = build_default_engine()

        creature = _make_creature_with_counters(420, "Target", 0, "P1P1", 5, game)
        source = Card(card_id=421, name="Source", owner_id=0, types=("Instant",))

        params = {
            "api_type": "RemoveCounter",
            "CounterType$": "P1P1",
            "CounterNum$": "2",
        }
        ctx = AbilityContext(game=game, controller=game.players[0],
                            card=source, target=creature, params=params)
        engine._handlers[ApiType.RemoveCounter](ctx)
        assert creature.counters.get("P1P1") == 3

    def test_remove_all_counters(self):
        game = _make_game_with_trigger_handler()
        engine = build_default_engine()

        creature = _make_creature_with_counters(422, "Target", 0, "P1P1", 2, game)
        source = Card(card_id=423, name="Source", owner_id=0, types=("Instant",))

        params = {
            "api_type": "RemoveCounter",
            "CounterType$": "P1P1",
            "CounterNum$": "5",  # more than available
        }
        ctx = AbilityContext(game=game, controller=game.players[0],
                            card=source, target=creature, params=params)
        engine._handlers[ApiType.RemoveCounter](ctx)
        assert creature.counters.get("P1P1", 0) == 0


# ---------------------------------------------------------------------------
# Phase 4: Zone + Combat + Game State APIs
# ---------------------------------------------------------------------------


class TestSacrificeAll:
    """Test SacrificeAll ApiType: sacrifice all matching permanents."""

    def test_api_type_exists(self):
        assert ApiType.SacrificeAll.value == "SacrificeAll"

    def test_sacrifice_all_opponent_creatures(self):
        game = _make_game_with_trigger_handler()
        engine = build_default_engine()
        from forge2p.zone import ZoneType

        # Opponent has 2 creatures
        c1 = Card(card_id=500, name="Bear", owner_id=1, types=("Creature",),
                  power=2, toughness=2, controller_id=1)
        c2 = Card(card_id=501, name="Elk", owner_id=1, types=("Creature",),
                  power=3, toughness=3, controller_id=1)
        game.players[1].zone(ZoneType.BATTLEFIELD).add(c1)
        game.players[1].zone(ZoneType.BATTLEFIELD).add(c2)

        # Player 0 casts SacrificeAll on opponent creatures
        source = Card(card_id=502, name="Wrath", owner_id=0, types=("Sorcery",))
        params = {
            "api_type": "SacrificeAll",
            "ValidCards$": "Creature.OppCtrl",
        }
        ctx = AbilityContext(game=game, controller=game.players[0],
                            card=source, target=None, params=params)
        engine._handlers[ApiType.SacrificeAll](ctx)

        # Opponent's creatures should be in graveyard
        bf = game.players[1].zone(ZoneType.BATTLEFIELD)
        gy = game.players[1].zone(ZoneType.GRAVEYARD)
        assert len([c for c in bf if c.is_creature()]) == 0
        assert len(gy) == 2

    def test_sacrifice_all_preserves_own_creatures(self):
        game = _make_game_with_trigger_handler()
        engine = build_default_engine()
        from forge2p.zone import ZoneType

        own = Card(card_id=503, name="Own Bear", owner_id=0, types=("Creature",),
                   power=2, toughness=2, controller_id=0)
        opp = Card(card_id=504, name="Opp Bear", owner_id=1, types=("Creature",),
                   power=2, toughness=2, controller_id=1)
        game.players[0].zone(ZoneType.BATTLEFIELD).add(own)
        game.players[1].zone(ZoneType.BATTLEFIELD).add(opp)

        source = Card(card_id=505, name="Source", owner_id=0, types=("Sorcery",))
        params = {
            "api_type": "SacrificeAll",
            "ValidCards$": "Creature.OppCtrl",
        }
        ctx = AbilityContext(game=game, controller=game.players[0],
                            card=source, target=None, params=params)
        engine._handlers[ApiType.SacrificeAll](ctx)

        # Own creature preserved
        assert len(game.players[0].zone(ZoneType.BATTLEFIELD)) == 1
        assert len(game.players[1].zone(ZoneType.BATTLEFIELD)) == 0


class TestUntapAll:
    """Test UntapAll ApiType: untap all matching cards."""

    def test_api_type_exists(self):
        assert ApiType.UntapAll.value == "UntapAll"

    def test_untap_all_your_creatures(self):
        game = _make_game_with_trigger_handler()
        engine = build_default_engine()
        from forge2p.zone import ZoneType

        c1 = Card(card_id=510, name="Bear", owner_id=0, types=("Creature",),
                  power=2, toughness=2, controller_id=0)
        c2 = Card(card_id=511, name="Elk", owner_id=0, types=("Creature",),
                  power=3, toughness=3, controller_id=0)
        c1.tapped = True
        c2.tapped = True
        game.players[0].zone(ZoneType.BATTLEFIELD).add(c1)
        game.players[0].zone(ZoneType.BATTLEFIELD).add(c2)

        source = Card(card_id=512, name="Untapper", owner_id=0, types=("Sorcery",))
        params = {
            "api_type": "UntapAll",
            "ValidCards$": "Creature.YouCtrl",
        }
        ctx = AbilityContext(game=game, controller=game.players[0],
                            card=source, target=None, params=params)
        engine._handlers[ApiType.UntapAll](ctx)

        assert c1.tapped is False
        assert c2.tapped is False


class TestAttach:
    """Test Attach ApiType: auto-attach equipment/aura."""

    def test_api_type_exists(self):
        assert ApiType.Attach.value == "Attach"

    def test_auto_attach_to_target(self):
        game = _make_game_with_trigger_handler()
        engine = build_default_engine()
        from forge2p.zone import ZoneType

        creature = Card(card_id=520, name="Bear", owner_id=0, types=("Creature",),
                       power=2, toughness=2, controller_id=0)
        equipment = Card(card_id=521, name="Sword", owner_id=0,
                        types=("Artifact",), subtypes=("Equipment",), controller_id=0)
        game.players[0].zone(ZoneType.BATTLEFIELD).add(creature)
        game.players[0].zone(ZoneType.BATTLEFIELD).add(equipment)

        params = {
            "api_type": "Attach",
            "Object$": "Self",
        }
        ctx = AbilityContext(game=game, controller=game.players[0],
                            card=equipment, target=creature, params=params)
        engine._handlers[ApiType.Attach](ctx)

        assert equipment.attached_to == creature.card_id
        assert creature.card_id in [equipment.attached_to]


class TestAddPhase:
    """Test AddPhase ApiType: add extra combat phase."""

    def test_api_type_exists(self):
        assert ApiType.AddPhase.value == "AddPhase"

    def test_handler_registered(self):
        engine = build_default_engine()
        assert ApiType.AddPhase in engine._handlers


# ---------------------------------------------------------------------------
# Phase 5: Game-Ending + Control APIs
# ---------------------------------------------------------------------------


class TestLosesGame:
    """Test LosesGame ApiType."""

    def test_api_type_exists(self):
        assert ApiType.LosesGame.value == "LosesGame"

    def test_player_loses_game(self):
        game = _make_game_with_trigger_handler()
        engine = build_default_engine()

        source = Card(card_id=600, name="Pact", owner_id=0, types=("Sorcery",))
        params = {
            "api_type": "LosesGame",
            "Defined$": "You",
        }
        ctx = AbilityContext(game=game, controller=game.players[0],
                            card=source, target=None, params=params)
        engine._handlers[ApiType.LosesGame](ctx)
        # Game should be over with opponent as winner
        assert game._game_over is True
        assert game.winner == 1


class TestWinsGame:
    """Test WinsGame ApiType."""

    def test_api_type_exists(self):
        assert ApiType.WinsGame.value == "WinsGame"

    def test_player_wins_game(self):
        game = _make_game_with_trigger_handler()
        engine = build_default_engine()

        source = Card(card_id=601, name="Maze", owner_id=0, types=("Land",))
        params = {
            "api_type": "WinsGame",
            "Defined$": "You",
        }
        ctx = AbilityContext(game=game, controller=game.players[0],
                            card=source, target=None, params=params)
        engine._handlers[ApiType.WinsGame](ctx)
        assert game._game_over is True
        assert game.winner == 0


class TestEndTurn:
    """Test EndTurn ApiType."""

    def test_api_type_exists(self):
        assert ApiType.EndTurn.value == "EndTurn"

    def test_handler_registered(self):
        engine = build_default_engine()
        assert ApiType.EndTurn in engine._handlers


class TestChangeTargets:
    """Test ChangeTargets ApiType."""

    def test_api_type_exists(self):
        assert ApiType.ChangeTargets.value == "ChangeTargets"

    def test_handler_registered(self):
        engine = build_default_engine()
        assert ApiType.ChangeTargets in engine._handlers


class TestRevealHandNameCard:
    """Test RevealHand and NameCard ApiTypes."""

    def test_reveal_hand_exists(self):
        assert ApiType.RevealHand.value == "RevealHand"

    def test_name_card_exists(self):
        assert ApiType.NameCard.value == "NameCard"

    def test_handlers_registered(self):
        engine = build_default_engine()
        assert ApiType.RevealHand in engine._handlers
        assert ApiType.NameCard in engine._handlers


class TestPoison:
    """Test Poison ApiType: give poison counters."""

    def test_api_type_exists(self):
        assert ApiType.Poison.value == "Poison"

    def test_give_poison_counters(self):
        game = _make_game_with_trigger_handler()
        engine = build_default_engine()

        source = Card(card_id=610, name="Fynn", owner_id=0, types=("Creature",))
        params = {
            "api_type": "Poison",
            "Defined$": "Opponent",
            "Num$": "3",
        }
        ctx = AbilityContext(game=game, controller=game.players[0],
                            card=source, target=None, params=params)
        engine._handlers[ApiType.Poison](ctx)
        assert game.players[1].poison_counters == 3

    def test_accumulate_poison(self):
        game = _make_game_with_trigger_handler()
        engine = build_default_engine()

        source = Card(card_id=611, name="Fynn", owner_id=0, types=("Creature",))
        params = {
            "api_type": "Poison",
            "Defined$": "Opponent",
            "Num$": "2",
        }
        ctx = AbilityContext(game=game, controller=game.players[0],
                            card=source, target=None, params=params)
        engine._handlers[ApiType.Poison](ctx)
        engine._handlers[ApiType.Poison](ctx)
        assert game.players[1].poison_counters == 4


# ---------------------------------------------------------------------------
# Phase 6: Missing Keywords (Coverage Recognition)
# ---------------------------------------------------------------------------


class TestKeywordCoverage:
    """Test that new keywords are recognized in the coverage tool."""

    def test_affinity_recognized(self):
        """Affinity keyword is in SUPPORTED_KEYWORDS base set."""
        from tools.card_coverage import SUPPORTED_KEYWORDS
        kw_bases = {k.split(":")[0] for k in SUPPORTED_KEYWORDS}
        assert "Affinity" in kw_bases

    def test_crew_recognized(self):
        from tools.card_coverage import SUPPORTED_KEYWORDS
        kw_bases = {k.split(":")[0] for k in SUPPORTED_KEYWORDS}
        assert "Crew" in kw_bases

    def test_protection_recognized(self):
        from tools.card_coverage import SUPPORTED_KEYWORDS
        kw_bases = {k.split(":")[0] for k in SUPPORTED_KEYWORDS}
        assert "Protection" in kw_bases

    def test_may_flash_cost_recognized(self):
        from tools.card_coverage import SUPPORTED_KEYWORDS
        kw_bases = {k.split(":")[0] for k in SUPPORTED_KEYWORDS}
        assert "MayFlashCost" in kw_bases

    def test_alternate_additional_cost_recognized(self):
        from tools.card_coverage import SUPPORTED_KEYWORDS
        kw_bases = {k.split(":")[0] for k in SUPPORTED_KEYWORDS}
        assert "AlternateAdditionalCost" in kw_bases

    def test_card_has_keyword_affinity(self):
        """Card can have Affinity keyword set."""
        card = Card(card_id=700, name="Frogmite", owner_id=0, types=("Creature",))
        card.keywords.add("AFFINITY")
        assert card.has_keyword("AFFINITY")

    def test_card_has_keyword_protection(self):
        card = Card(card_id=701, name="Progenitus", owner_id=0, types=("Creature",))
        card.keywords.add("PROTECTION")
        assert card.has_keyword("PROTECTION")


# ---------------------------------------------------------------------------
# Phase 7: Missing Statics + Trigger Modes
# ---------------------------------------------------------------------------


class TestNewTriggerModes:
    """Test new trigger modes map to EventTypes."""

    def test_untaps_mode(self):
        from forge2p.card_script.trigger_parser import map_trigger_mode, ParsedTrigger
        pt = ParsedTrigger(params={"Mode": "Untaps"})
        event_type = map_trigger_mode(pt)
        # Untaps should map to PHASE_CHANGED (untap step) or a relevant event
        assert event_type is not None

    def test_always_mode(self):
        from forge2p.card_script.trigger_parser import map_trigger_mode, ParsedTrigger
        pt = ParsedTrigger(params={"Mode": "Always"})
        event_type = map_trigger_mode(pt)
        assert event_type is not None

    def test_damage_dealt_once_mode(self):
        from forge2p.card_script.trigger_parser import map_trigger_mode, ParsedTrigger
        pt = ParsedTrigger(params={"Mode": "DamageDealtOnce"})
        event_type = map_trigger_mode(pt)
        assert event_type is not None


class TestNewStaticModes:
    """Test new static modes are handled by static parser."""

    def test_cant_gain_life_in_coverage(self):
        from tools.card_coverage import SUPPORTED_STATIC_MODES
        assert "CantGainLife" in SUPPORTED_STATIC_MODES

    def test_cast_with_flash_in_coverage(self):
        from tools.card_coverage import SUPPORTED_STATIC_MODES
        assert "CastWithFlash" in SUPPORTED_STATIC_MODES

    def test_cant_be_activated_in_coverage(self):
        from tools.card_coverage import SUPPORTED_STATIC_MODES
        assert "CantBeActivated" in SUPPORTED_STATIC_MODES

    def test_mana_convert_in_coverage(self):
        from tools.card_coverage import SUPPORTED_STATIC_MODES
        assert "ManaConvert" in SUPPORTED_STATIC_MODES

    def test_alternative_cost_in_coverage(self):
        from tools.card_coverage import SUPPORTED_STATIC_MODES
        assert "AlternativeCost" in SUPPORTED_STATIC_MODES

    def test_new_trigger_modes_in_coverage(self):
        from tools.card_coverage import SUPPORTED_TRIGGER_MODES
        assert "Untaps" in SUPPORTED_TRIGGER_MODES
        assert "Always" in SUPPORTED_TRIGGER_MODES
        assert "DamageDealtOnce" in SUPPORTED_TRIGGER_MODES


class TestMayEffectFromOpeningHand:
    """Test MayEffectFromOpeningHand (leyline) keyword recognition."""

    def test_keyword_in_supported_set(self):
        from tools.card_coverage import SUPPORTED_KEYWORDS
        kw_bases = {k.split(":")[0] for k in SUPPORTED_KEYWORDS}
        assert "MayEffectFromOpeningHand" in kw_bases


# ---------------------------------------------------------------------------
# Phase 8: Integration Tests
# ---------------------------------------------------------------------------


class TestCoverageAnalysis:
    """Verify the coverage analysis tool produces expected results."""

    def test_coverage_report_exists(self):
        from pathlib import Path
        report_path = Path(__file__).parent.parent / "data" / "foundations_coverage.json"
        assert report_path.exists()

    def test_coverage_at_target(self):
        """Coverage should be 95%+ (target) — currently 100%."""
        import json
        from pathlib import Path
        report_path = Path(__file__).parent.parent / "data" / "foundations_coverage.json"
        data = json.loads(report_path.read_text())
        total = data["total_cards"]
        supported = data["fully_supported"]
        pct = supported / total * 100 if total > 0 else 0
        assert pct >= 95, f"Coverage is {pct:.1f}%, expected >= 95%"


class TestIntegrationDelayedTrigger:
    """Integration: delayed trigger fires via game phase advancement."""

    def test_delayed_trigger_fires_at_end_step_in_game(self):
        """Register a delayed trigger, advance to END phase, verify it fires."""
        game = _make_game_with_trigger_handler()
        game.start()
        fired = []

        from forge2p.trigger import DelayedTrigger, DelayedTriggerDuration
        dt = DelayedTrigger(
            event_type=EventType.PHASE_CHANGED,
            condition=lambda e: e.payload.get("current") == "END",
            effect=lambda e: fired.append("end_fired"),
            duration=DelayedTriggerDuration.UntilEndOfTurn,
            controller_id=0,
        )
        game.trigger_handler.register_delayed(dt)

        # Advance through phases until END
        max_advances = 20
        for _ in range(max_advances):
            game.pass_priority()
            game.pass_priority()
            from forge2p.phase import PhaseType
            if game.phase_handler.current_phase == PhaseType.CLEANUP:
                break

        assert len(fired) >= 1, "Delayed trigger should have fired at END phase"


class TestIntegrationCopySpell:
    """Integration: copy a spell on the stack."""

    def test_copy_creates_second_entry_on_stack(self):
        game = _make_game_with_trigger_handler()
        engine = build_default_engine()

        bolt = Card(card_id=800, name="Lightning Bolt", owner_id=0,
                   mana_cost="R", types=("Instant",), controller_id=0)
        game.stack.push(bolt)

        source = Card(card_id=801, name="Copy Effect", owner_id=0, types=("Instant",))
        params = {"api_type": "CopySpellAbility"}
        ctx = AbilityContext(game=game, controller=game.players[0],
                            card=source, target=bolt, params=params)
        engine._handlers[ApiType.CopySpellAbility](ctx)

        assert len(game.stack) == 2
        assert game.stack.cards[0].name == "Lightning Bolt"
        assert game.stack.cards[1].name == "Lightning Bolt"
        assert game.stack.cards[0].card_id != game.stack.cards[1].card_id


class TestIntegrationCounterDoubling:
    """Integration: double counters on a creature."""

    def test_biogenic_upgrade_pattern(self):
        """Put 3 counters, then double → 6 total."""
        game = _make_game_with_trigger_handler()
        engine = build_default_engine()
        from forge2p.zone import ZoneType

        creature = Card(card_id=810, name="Target Creature", owner_id=0,
                       types=("Creature",), power=2, toughness=2, controller_id=0)
        game.players[0].zone(ZoneType.BATTLEFIELD).add(creature)

        # Step 1: Put 3 counters
        source = Card(card_id=811, name="Biogenic Upgrade", owner_id=0, types=("Sorcery",))
        put_params = {
            "api_type": "PutCounter",
            "CounterType$": "P1P1",
            "CounterNum$": "3",
        }
        ctx = AbilityContext(game=game, controller=game.players[0],
                            card=source, target=creature, params=put_params)
        engine._handlers[ApiType.PutCounter](ctx)
        assert creature.counters.get("P1P1") == 3

        # Step 2: Double
        double_params = {
            "api_type": "MultiplyCounter",
            "CounterType$": "P1P1",
            "Multiplier$": "2",
        }
        ctx2 = AbilityContext(game=game, controller=game.players[0],
                             card=source, target=creature, params=double_params)
        engine._handlers[ApiType.MultiplyCounter](ctx2)
        assert creature.counters.get("P1P1") == 6
        assert creature.effective_power == 8  # 2 base + 6 counters
        assert creature.effective_toughness == 8


class TestIntegrationPoisonDeath:
    """Integration: poison counters accumulate."""

    def test_accumulate_to_lethal(self):
        game = _make_game_with_trigger_handler()
        engine = build_default_engine()

        source = Card(card_id=820, name="Fynn", owner_id=0, types=("Creature",))
        params = {
            "api_type": "Poison",
            "Defined$": "Opponent",
            "Num$": "5",
        }
        ctx = AbilityContext(game=game, controller=game.players[0],
                            card=source, target=None, params=params)

        # Apply poison twice → 10 counters
        engine._handlers[ApiType.Poison](ctx)
        assert game.players[1].poison_counters == 5
        engine._handlers[ApiType.Poison](ctx)
        assert game.players[1].poison_counters == 10
