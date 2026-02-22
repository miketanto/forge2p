"""Card representation used by the minimal engine."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple, TYPE_CHECKING

from .zone import ZoneType

if TYPE_CHECKING:  # pragma: no cover - typing helper
    from .zone import Zone


@dataclass(frozen=True)
class AlternateCost:
    """Describes an alternate casting cost (e.g. Flashback, Escape, Jump-start)."""

    cost_str: str                   # Mana cost string (e.g., "4R")
    source_zone: ZoneType           # Zone the card must be in (e.g., GRAVEYARD)
    post_resolve_zone: ZoneType     # Where card goes after resolution (e.g., EXILE)
    label: str                      # Name of the mechanic (e.g., "Flashback")


@dataclass
class TemporaryEffect:
    """A temporary modifier that expires at end of turn cleanup."""

    power_mod: int = 0
    toughness_mod: int = 0
    keywords_granted: Set[str] = field(default_factory=set)


@dataclass
class Card:
    """Mutable card instance tied to a game state."""

    card_id: int
    name: str
    owner_id: int
    mana_cost: Optional[str] = None
    types: Tuple[str, ...] = ()
    subtypes: Tuple[str, ...] = ()
    power: Optional[int] = None
    toughness: Optional[int] = None
    mana_production: Optional[str] = None
    zone: Optional["Zone"] = None
    controller_id: Optional[int] = None
    tapped: bool = False
    counters: Dict[str, int] = field(default_factory=dict)
    summoning_sick: bool = True
    damage_marked: int = 0
    deathtouch_damage: bool = False
    target_types: Tuple[str, ...] = ()
    keywords: Set[str] = field(default_factory=set)
    enters_tapped: bool = False
    temporary_effects: List[TemporaryEffect] = field(default_factory=list)
    attached_to: Optional[int] = None
    attachments: List[int] = field(default_factory=list)
    is_token: bool = False
    flashback_cost: Optional[str] = None
    kicker_cost: Optional[str] = None
    was_kicked: bool = False
    x_value: int = 0
    card_script: Optional[Any] = None  # CardScript reference for script-based ability lookup
    chosen_type: Optional[str] = None   # For ChooseType (e.g., "Goblin")
    chosen_color: Optional[str] = None  # For ChooseColor (e.g., "R")

    def get_alternate_costs(self) -> List[AlternateCost]:
        """Return alternate casting costs derived from card attributes."""
        costs: List[AlternateCost] = []
        if self.flashback_cost is not None:
            costs.append(AlternateCost(
                cost_str=self.flashback_cost,
                source_zone=ZoneType.GRAVEYARD,
                post_resolve_zone=ZoneType.EXILE,
                label="Flashback",
            ))
        return costs

    def has_keyword(self, kw: str) -> bool:
        upper = kw.upper()
        if upper in self.keywords:
            return True
        for effect in self.temporary_effects:
            if upper in effect.keywords_granted:
                return True
        return False

    def add_keyword(self, kw: str) -> None:
        self.keywords.add(kw.upper())

    def remove_keyword(self, kw: str) -> None:
        self.keywords.discard(kw.upper())

    def is_aura(self) -> bool:
        return self.is_enchantment() and "AURA" in (s.upper() for s in self.subtypes)

    def export_public_view(self) -> dict[str, object]:
        """Serialize public card information for observations."""

        return {
            "id": str(self.card_id),
            "name": self.name,
            "zone": self.zone.zone_type.name if self.zone else "UNKNOWN",
            "controller": str(self.controller_id) if self.controller_id is not None else "",
            "owner": str(self.owner_id),
            "mana_cost": self.mana_cost or "",
            "mana_production": self.mana_production or "",
            "types": list(self.types),
            "subtypes": list(self.subtypes),
            "power": self.power,
            "toughness": self.toughness,
            "tapped": self.tapped,
            "summoning_sick": self.summoning_sick,
            "damage_marked": self.damage_marked,
            "counters": dict(self.counters),
            "target_types": list(self.target_types),
            "keywords": sorted(self.keywords),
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

    # --- Combat/state helpers -------------------------------------------------

    def is_type(self, type_name: str) -> bool:
        return type_name.upper() in (t.upper() for t in self.types)

    def is_creature(self) -> bool:
        return self.is_type("CREATURE") and self.power is not None and self.toughness is not None

    def is_land(self) -> bool:
        return self.is_type("LAND")

    def is_enchantment(self) -> bool:
        return self.is_type("ENCHANTMENT")

    def is_artifact(self) -> bool:
        return self.is_type("ARTIFACT")

    def is_permanent(self) -> bool:
        """Return True if this card is a permanent type (creature, enchantment, artifact, land)."""
        return self.is_creature() or self.is_enchantment() or self.is_artifact() or self.is_land()

    def is_wall(self) -> bool:
        return self.is_type("WALL")


    def can_attack(self) -> bool:
        sick = self.summoning_sick and not self.has_keyword("HASTE")
        return (self.is_creature() and not self.tapped and not sick
                and not self.is_wall() and not self.has_keyword("DEFENDER"))

    def can_block(self) -> bool:
        return self.is_creature() and not self.tapped

    def can_block_attacker(self, attacker: "Card") -> bool:
        """Check if this creature can legally block the given attacker (evasion checks)."""
        if not self.can_block():
            return False
        if attacker.has_keyword("FLYING"):
            if not (self.has_keyword("FLYING") or self.has_keyword("REACH")):
                return False
        return True

    def produces_mana(self) -> bool:
        return bool(self.mana_production)

    def tap(self) -> None:
        self.tapped = True

    def untap(self) -> None:
        self.tapped = False

    def mark_damage(self, amount: int) -> None:
        self.damage_marked += amount

    def reset_damage(self) -> None:
        self.damage_marked = 0
        self.deathtouch_damage = False

    def lethal_damage_received(self) -> bool:
        if not self.is_creature():
            return False
        if self.deathtouch_damage and self.damage_marked > 0:
            return True
        return self.damage_marked >= self.effective_toughness

    @property
    def effective_power(self) -> int:
        base = self.power or 0
        bonus = self.counters.get("P1P1", 0)
        penalty = self.counters.get("M1M1", 0)
        temp = sum(e.power_mod for e in self.temporary_effects)
        return max(0, base + bonus - penalty + temp)

    @property
    def effective_toughness(self) -> int:
        base = self.toughness or 0
        bonus = self.counters.get("P1P1", 0)
        penalty = self.counters.get("M1M1", 0)
        temp = sum(e.toughness_mod for e in self.temporary_effects)
        return max(0, base + bonus - penalty + temp)

    def cleanup_temporary_effects(self) -> None:
        self.temporary_effects.clear()

