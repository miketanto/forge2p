"""Tests for W4 Sprint 4: Delayed Triggers, Copy, Misc APIs, Keywords."""

from __future__ import annotations

import pytest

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
