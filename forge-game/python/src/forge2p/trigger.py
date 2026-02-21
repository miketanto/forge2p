"""Minimal trigger system with delayed trigger support."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Callable, Dict, List, Optional

from .events import EventType, Event


@dataclass
class Trigger:
    """Describes a reaction to a specific event type."""

    event_type: EventType
    condition: Callable[[Event], bool]
    effect: Callable[[Event], None]
    description: str = ""


class DelayedTriggerDuration(Enum):
    """When a delayed trigger should fire and be removed."""

    UntilEndOfTurn = auto()      # Fires at next end step, then removed
    UntilYourNextUpkeep = auto() # Fires at controller's next upkeep, then removed
    OneShot = auto()             # Fires once when condition met, then removed


@dataclass
class DelayedTrigger:
    """A trigger that fires once and then auto-unregisters.

    Used for effects like "return at beginning of next end step" or
    "when you next cast an instant or sorcery, copy it".
    """

    event_type: EventType
    condition: Callable[[Event], bool]
    effect: Callable[[Event], None]
    duration: DelayedTriggerDuration
    controller_id: int
    description: str = ""


class TriggerHandler:
    """Registers and dispatches triggers."""

    def __init__(self) -> None:
        self._triggers: Dict[EventType, List[Trigger]] = {}
        self._delayed: List[DelayedTrigger] = []

    def register(self, trigger: Trigger) -> None:
        self._triggers.setdefault(trigger.event_type, []).append(trigger)

    def unregister(self, trigger: Trigger) -> None:
        triggers = self._triggers.get(trigger.event_type, [])
        if trigger in triggers:
            triggers.remove(trigger)
        if not triggers:
            self._triggers.pop(trigger.event_type, None)

    def register_delayed(self, dt: DelayedTrigger) -> None:
        """Register a delayed trigger that fires once then auto-removes."""
        self._delayed.append(dt)

    def clear_delayed(self) -> None:
        """Remove all pending delayed triggers."""
        self._delayed.clear()

    def dispatch(self, event: Event) -> None:
        # Fire regular triggers
        for trigger in list(self._triggers.get(event.type, [])):
            if trigger.condition(event):
                trigger.effect(event)

        # Fire matching delayed triggers and remove them
        to_remove: List[DelayedTrigger] = []
        for dt in list(self._delayed):
            if dt.event_type == event.type and dt.condition(event):
                dt.effect(event)
                to_remove.append(dt)
        for dt in to_remove:
            self._delayed.remove(dt)
