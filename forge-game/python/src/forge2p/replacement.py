"""Replacement effect scaffolding."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Dict, List

from .events import Event


@dataclass
class ReplacementEffect:
    """Replaces or modifies an event before it is processed."""

    predicate: Callable[[Event], bool]
    handler: Callable[[Event], Event]
    description: str = ""


class ReplacementHandler:
    """Maintains active replacement effects."""

    def __init__(self) -> None:
        self._effects: List[ReplacementEffect] = []

    def add(self, effect: ReplacementEffect) -> None:
        self._effects.append(effect)

    def remove(self, effect: ReplacementEffect) -> None:
        if effect in self._effects:
            self._effects.remove(effect)

    def apply(self, event: Event) -> Event:
        replaced = event
        for effect in list(self._effects):
            if effect.predicate(replaced):
                replaced = effect.handler(replaced)
        return replaced
