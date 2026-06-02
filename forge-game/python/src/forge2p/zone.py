"""Zone abstractions mirroring the Forge engine at a high level."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Callable, Iterator, List, Optional, TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover - typing helper
    from .card import Card
    from .events import Event


@dataclass
class StackObject:
    """Represents a spell or ability on the stack."""

    object_type: str  # "spell" | "activated" | "triggered"
    source_card: "Card"  # Spell card, or permanent with the ability
    controller_id: int
    target: Optional[object] = None
    effect_fn: Optional[Callable] = None  # For abilities
    description: str = ""
    ability_key: str = ""  # For activated abilities
    event: Optional["Event"] = None  # For triggered abilities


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
    """Specialized zone representing the spell/ability stack.

    Maintains a parallel ``_stack_objects`` list so that abilities (which
    have no card) can live alongside spells.  The inherited ``cards`` list
    still holds spell cards for backward compatibility (``find_card`` etc.).
    """

    def __init__(self) -> None:
        super().__init__(ZoneType.STACK)
        self._stack_objects: List[StackObject] = []

    # -- override add/remove for auto-sync ----------------------------------

    def add(self, card: "Card", position: Optional[int] = None) -> None:
        """Add a card and create a matching StackObject automatically."""
        super().add(card, position)
        # Auto-create a StackObject if one doesn't already exist for this card
        if not any(so.source_card is card for so in self._stack_objects):
            so = StackObject(
                object_type="spell",
                source_card=card,
                controller_id=card.controller_id or card.owner_id,
                description=card.name,
            )
            self._stack_objects.append(so)

    def remove(self, card: "Card") -> None:
        """Remove a card and its StackObject."""
        super().remove(card)
        self._stack_objects = [
            so for so in self._stack_objects
            if not (so.object_type == "spell" and so.source_card is card)
        ]

    # -- push helpers -------------------------------------------------------

    def push_spell(self, card: "Card") -> None:
        """Push a spell card onto the stack."""
        self.add(card)

    def push_ability(self, stack_obj: StackObject) -> None:
        """Push an activated/triggered ability onto the stack (no card in zone)."""
        self._stack_objects.append(stack_obj)

    def push(self, card: "Card") -> None:
        """Backward-compatible push — delegates to :meth:`push_spell`."""
        self.push_spell(card)

    # -- pop / peek ---------------------------------------------------------

    def pop(self) -> StackObject:
        """Pop the top StackObject.  If it wraps a spell, also remove the card."""
        so = self._stack_objects.pop()
        if so.object_type == "spell":
            # Remove the spell card from the Zone card list
            if so.source_card in self.cards:
                self.cards.remove(so.source_card)
                so.source_card.zone = None
        return so

    def pop_card(self) -> Optional["Card"]:
        """Pop the top StackObject and return only the card (or ``None`` for abilities)."""
        so = self.pop()
        if so.object_type == "spell":
            return so.source_card
        return None

    def top(self) -> Optional[StackObject]:  # type: ignore[override]
        """Return the top StackObject without removing it."""
        return self._stack_objects[-1] if self._stack_objects else None

    def top_card(self) -> Optional["Card"]:
        """Return the card of the top-most spell, or ``None``."""
        for so in reversed(self._stack_objects):
            if so.object_type == "spell":
                return so.source_card
        return None

    # -- length / iteration --------------------------------------------------

    def __len__(self) -> int:
        return len(self._stack_objects)

    def stack_objects(self) -> List[StackObject]:
        """Return all StackObjects (for GUI serialization)."""
        return list(self._stack_objects)

    # -- serialization -------------------------------------------------------

    def serialize(self) -> list[dict[str, object]]:
        result: list[dict[str, object]] = []
        for so in self._stack_objects:
            if so.object_type == "spell":
                result.append(so.source_card.export_public_view())
            else:
                entry: dict[str, object] = {
                    "object_type": so.object_type,
                    "source_card_name": so.source_card.name,
                    "source_card_id": so.source_card.card_id,
                    "controller_id": so.controller_id,
                    "description": so.description,
                }
                if so.ability_key:
                    entry["ability_key"] = so.ability_key
                result.append(entry)
        return result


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
