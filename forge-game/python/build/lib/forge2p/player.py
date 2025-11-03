"""Player support for the two-player minimal engine."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional

from .card import Card
from .zone import Zone, ZoneType


@dataclass
class Player:
    """Represents a participant in the game."""

    player_id: int
    name: str
    life: int = 20
    zones: Dict[ZoneType, Zone] = field(default_factory=dict)
    priority: bool = False

    def ensure_zones(self) -> None:
        personal_zones = [
            ZoneType.LIBRARY,
            ZoneType.HAND,
            ZoneType.BATTLEFIELD,
            ZoneType.GRAVEYARD,
            ZoneType.EXILE,
            ZoneType.COMMAND,
        ]
        for zone_type in personal_zones:
            self.zones.setdefault(zone_type, Zone(zone_type))

    def zone(self, zone_type: ZoneType) -> Zone:
        self.ensure_zones()
        return self.zones[zone_type]

    def draw(self, count: int = 1) -> List[Card]:
        drawn: List[Card] = []
        library = self.zone(ZoneType.LIBRARY)
        hand = self.zone(ZoneType.HAND)
        for _ in range(count):
            top = library.top()
            if top is None:
                break
            top.move_to(hand)
            drawn.append(top)
        return drawn

    def move_card(self, card: Card, zone_type: ZoneType) -> None:
        destination = self.zone(zone_type)
        card.move_to(destination)

    def reset_priority(self) -> None:
        self.priority = False

    def grant_priority(self) -> None:
        self.priority = True

    def lose_life(self, amount: int) -> None:
        self.life -= amount

    def gain_life(self, amount: int) -> None:
        self.life += amount
