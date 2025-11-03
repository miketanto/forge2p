"""Minimal trigger system."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Dict, List

from .events import EventType, Event


@dataclass
class Trigger:
    """Describes a reaction to a specific event type."""

    event_type: EventType
    condition: Callable[[Event], bool]
    effect: Callable[[Event], None]
    description: str = ""


class TriggerHandler:
    """Registers and dispatches triggers."""

    def __init__(self) -> None:
        self._triggers: Dict[EventType, List[Trigger]] = {}

    def register(self, trigger: Trigger) -> None:
        self._triggers.setdefault(trigger.event_type, []).append(trigger)

    def unregister(self, trigger: Trigger) -> None:
        triggers = self._triggers.get(trigger.event_type, [])
        if trigger in triggers:
            triggers.remove(trigger)
        if not triggers:
            self._triggers.pop(trigger.event_type, None)

    def dispatch(self, event: Event) -> None:
        for trigger in list(self._triggers.get(event.type, [])):
            if trigger.condition(event):
                trigger.effect(event)
