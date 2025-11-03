"""Card representation used by the minimal engine."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Optional, Tuple, TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover - typing helper
    from .zone import Zone


@dataclass
class Card:
    """Mutable card instance tied to a game state."""

    card_id: int
    name: str
    owner_id: int
    mana_cost: Optional[str] = None
    types: Tuple[str, ...] = ()
    subtypes: Tuple[str, ...] = ()
    zone: Optional["Zone"] = None
    controller_id: Optional[int] = None
    tapped: bool = False
    counters: Dict[str, int] = field(default_factory=dict)

    def export_public_view(self) -> dict[str, str]:
        """Serialize public card information."""

        return {
            "id": str(self.card_id),
            "name": self.name,
            "zone": self.zone.zone_type.name if self.zone else "UNKNOWN",
            "controller": str(self.controller_id) if self.controller_id is not None else "",
        }

    def move_to(self, zone: "Zone", position: Optional[int] = None) -> None:
        """Move this card to a new zone."""

        if self.zone is zone:
            return
        if self.zone is not None:
            self.zone.remove(self)
        zone.add(self, position=position)

    def add_counters(self, counter_type: str, amount: int = 1) -> None:
        self.counters[counter_type] = self.counters.get(counter_type, 0) + amount

    def remove_counters(self, counter_type: str, amount: int = 1) -> None:
        existing = self.counters.get(counter_type, 0)
        if amount >= existing:
            self.counters.pop(counter_type, None)
        else:
            self.counters[counter_type] = existing - amount
