"""Minimal two-player game engine core inspired by Forge.

This package hosts the core runtime components needed to model a
constructed two-player game with a Gym-friendly API surface.
"""

from .game import Game, GameRules
from .player import Player
from .phase import PhaseHandler, PhaseType
from .zone import ZoneType

__all__ = [
    "Game",
    "GameRules",
    "Player",
    "PhaseHandler",
    "PhaseType",
    "ZoneType",
]
