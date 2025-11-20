"""Zone abstractions mirroring the Forge engine at a high level."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Iterator, List, Optional, TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover - typing helper
    from .card import Card


class ZoneType(Enum):
    """Identifiers for the canonical game zones."""

    LIBRARY = auto()
    HAND = auto()
    BATTLEFIELD = auto()
    GRAVEYARD = auto()
    EXILE = auto()
    STACK = auto()
    COMMAND = auto()

    def is_public(self) -> bool:
        return self in {ZoneType.BATTLEFIELD, ZoneType.GRAVEYARD, ZoneType.EXILE, ZoneType.STACK, ZoneType.COMMAND}

    def is_hidden(self) -> bool:
        return self in {ZoneType.LIBRARY, ZoneType.HAND}


@dataclass
class Zone:
    """Container tracking cards for a single zone."""

    zone_type: ZoneType
    cards: List["Card"] = field(default_factory=list)

    def add(self, card: "Card", position: Optional[int] = None) -> None:
        if position is None or position >= len(self.cards):
            self.cards.append(card)
        else:
            self.cards.insert(max(position, 0), card)
        card.zone = self

    def remove(self, card: "Card") -> None:
        self.cards.remove(card)
        card.zone = None

    def top(self) -> Optional["Card"]:
        return self.cards[-1] if self.cards else None

    def __iter__(self) -> Iterator["Card"]:
        return iter(self.cards)

    def __len__(self) -> int:
        return len(self.cards)

    def serialize(self) -> list[dict[str, object]]:
        return [card.export_public_view() for card in self.cards]


class MagicStack(Zone):
    """Specialized zone representing the spell/ability stack."""

    def __init__(self) -> None:
        super().__init__(ZoneType.STACK)

    def push(self, card: "Card") -> None:
        self.add(card)

    def pop(self) -> "Card":
        card = self.cards.pop()
        card.zone = None
        return card


class CostPaymentStack:
    """Tracks nested cost payment contexts."""

    def __init__(self) -> None:
        self._frames: List[dict[str, int]] = []

    def push(self, frame: Optional[dict[str, int]] = None) -> None:
        self._frames.append(frame or {})

    def pop(self) -> dict[str, int]:
        return self._frames.pop()

    def peek(self) -> Optional[dict[str, int]]:
        return self._frames[-1] if self._frames else None

    def __len__(self) -> int:
        return len(self._frames)

    def clear(self) -> None:
        self._frames.clear()
