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

    # Sprint 2 — W1: Fine-grained events for triggers
    CREATURE_ENTERS = auto()       # A creature entered the battlefield
    CREATURE_DIES = auto()         # A creature moved from battlefield to graveyard
    PERMANENT_LEAVES = auto()      # Any permanent left the battlefield
    DAMAGE_DEALT = auto()          # Damage was dealt to a creature or player
    LIFE_GAINED = auto()           # A player gained life
    LIFE_LOST = auto()             # A player lost life
    LAND_PLAYED = auto()           # A land was played (not cast)
    NONCREATURE_CAST = auto()      # A noncreature spell was cast
    ATTACK_DECLARED = auto()       # An attacker was declared
    COMBAT_DAMAGE_DEALT = auto()   # Combat damage was dealt to a player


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
