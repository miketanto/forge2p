"""Player support for the two-player minimal engine."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Dict, Iterable, List, Optional

from .card import Card
from .zone import Zone, ZoneType
from .mana import ManaPool, ManaCost


@dataclass
class Player:
    """Represents a participant in the game."""

    player_id: int
    name: str
    life: int = 20
    zones: Dict[ZoneType, Zone] = field(default_factory=dict)
    priority: bool = False
    mana_pool: ManaPool = field(default_factory=ManaPool)
    poison_counters: int = 0
    # Sprint 2 — W1: optional callback for life change events
    _life_event_callback: Optional[Callable[["Player", str, int], None]] = field(
        default=None, repr=False, compare=False
    )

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
        if self._life_event_callback is not None:
            self._life_event_callback(self, "lose", amount)

    def gain_life(self, amount: int) -> None:
        self.life += amount
        if self._life_event_callback is not None:
            self._life_event_callback(self, "gain", amount)

    def add_mana(self, symbol: str, amount: int = 1) -> None:
        self.mana_pool.add(symbol, amount)

    def pay_cost(self, cost: ManaCost) -> bool:
        return self.mana_pool.pay(cost)

    def clear_mana_pool(self) -> None:
        self.mana_pool.clear()

    def untap_step(self) -> None:
        battlefield = self.zone(ZoneType.BATTLEFIELD)
        for permanent in battlefield:
            if permanent.tapped and permanent.counters.get("STUN", 0) > 0:
                permanent.remove_counters("STUN", 1)
            else:
                permanent.untap()
        self.clear_mana_pool()

    def upkeep_step(self) -> None:
        pass

    def end_step(self) -> None:
        battlefield = self.zone(ZoneType.BATTLEFIELD)
        for permanent in battlefield:
            permanent.summoning_sick = False
            permanent.reset_damage()
