"""Event primitives used by the minimal Forge-inspired engine."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum, auto
from typing import Any, Optional


class EventType(Enum):
    """Enumerates the core event categories understood by the engine."""

    CARD_MOVED = auto()
    CARD_CAST = auto()
    PHASE_CHANGED = auto()
    TURN_CHANGED = auto()
    GAME_STARTED = auto()
    GAME_FINISHED = auto()


@dataclass(frozen=True)
class Event:
    """Base event payload broadcast through handlers."""

    type: EventType
    payload: dict[str, Any]


@dataclass(frozen=True)
class PhaseChanged(Event):
    previous_phase: Optional[str]
    current_phase: str

    def __init__(self, previous_phase: Optional[str], current_phase: str) -> None:
        super().__init__(EventType.PHASE_CHANGED, {"previous": previous_phase, "current": current_phase})
        object.__setattr__(self, "previous_phase", previous_phase)
        object.__setattr__(self, "current_phase", current_phase)


@dataclass(frozen=True)
class TurnChanged(Event):
    previous_player_id: Optional[int]
    current_player_id: int

    def __init__(self, previous_player_id: Optional[int], current_player_id: int) -> None:
        super().__init__(EventType.TURN_CHANGED, {"previous": previous_player_id, "current": current_player_id})
        object.__setattr__(self, "previous_player_id", previous_player_id)
        object.__setattr__(self, "current_player_id", current_player_id)
