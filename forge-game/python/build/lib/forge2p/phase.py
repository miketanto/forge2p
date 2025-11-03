"""Turn and phase management for the simplified engine."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum, auto
from typing import Iterator, List, Optional


class PhaseType(Enum):
    UNTAP = auto()
    UPKEEP = auto()
    DRAW = auto()
    MAIN_PRECOMBAT = auto()
    BEGIN_COMBAT = auto()
    DECLARE_ATTACKERS = auto()
    DECLARE_BLOCKERS = auto()
    COMBAT_DAMAGE = auto()
    END_COMBAT = auto()
    MAIN_POSTCOMBAT = auto()
    END = auto()
    CLEANUP = auto()

    @classmethod
    def default_sequence(cls) -> List["PhaseType"]:
        return [
            cls.UNTAP,
            cls.UPKEEP,
            cls.DRAW,
            cls.MAIN_PRECOMBAT,
            cls.BEGIN_COMBAT,
            cls.DECLARE_ATTACKERS,
            cls.DECLARE_BLOCKERS,
            cls.COMBAT_DAMAGE,
            cls.END_COMBAT,
            cls.MAIN_POSTCOMBAT,
            cls.END,
            cls.CLEANUP,
        ]


@dataclass
class PhaseState:
    phase: PhaseType
    active_player_id: int
    turn_number: int


class PhaseHandler:
    """Iterates through phases and handles turn changes."""

    def __init__(self, starting_player_id: int) -> None:
        self._sequence = PhaseType.default_sequence()
        self._index = 0
        self._turn_number = 1
        self._active_player_id = starting_player_id

    @property
    def current_phase(self) -> PhaseType:
        return self._sequence[self._index]

    @property
    def turn_number(self) -> int:
        return self._turn_number

    @property
    def active_player_id(self) -> int:
        return self._active_player_id

    def advance_phase(self, next_player_id: Optional[int] = None) -> PhaseState:
        prev_phase = self.current_phase
        self._index += 1
        if self._index >= len(self._sequence):
            self._index = 0
            self._turn_number += 1
            if next_player_id is not None:
                self._active_player_id = next_player_id
        elif next_player_id is not None and prev_phase == PhaseType.CLEANUP:
            self._active_player_id = next_player_id
        return PhaseState(self.current_phase, self._active_player_id, self._turn_number)

    def reset(self, starting_player_id: int) -> None:
        self._index = 0
        self._turn_number = 1
        self._active_player_id = starting_player_id

    def snapshot(self) -> PhaseState:
        return PhaseState(self.current_phase, self._active_player_id, self._turn_number)

    def __iter__(self) -> Iterator[PhaseType]:
        return iter(self._sequence)
