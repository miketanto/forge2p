"""Game rules configuration."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class GameRules:
    """Minimal configuration object for a constructed game."""

    starting_life: int = 20
    starting_hand_size: int = 7
    mulligans_allowed: int = 1
    lands_per_turn: int = 1
    max_hand_size: int = 7
