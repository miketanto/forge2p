"""Static effect scaffolding."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, List, Protocol


class StaticEffect(Protocol):
    """Protocol for continuous effects applied every state update."""

    def apply(self) -> None:  # pragma: no cover - interface contract
        ...


@dataclass
class BoundStaticEffect:
    """Wraps an effect function together with an optional description."""

    apply_fn: Callable[[], None]
    description: str = ""

    def apply(self) -> None:
        self.apply_fn()


class StaticEffects:
    """Maintains a bag of continuous effects to be re-applied when needed."""

    def __init__(self) -> None:
        self._effects: List[StaticEffect] = []

    def add(self, effect: StaticEffect) -> None:
        self._effects.append(effect)

    def remove(self, effect: StaticEffect) -> None:
        self._effects.remove(effect)

    def apply_all(self) -> None:
        for effect in list(self._effects):
            effect.apply()
