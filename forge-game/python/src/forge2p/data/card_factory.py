"""Card Object Factory: create Card instances from replay card names.

Two tiers:
- Tier 1: Card exists in local CardDatabase (528 Forge scripts) → fully populated Card
- Tier 2: Card not in local DB → minimal Card from ArenaIdMapper cache (Scryfall data)

Usage:
    factory = ReplayCardFactory(mapper)
    card = factory.create_card("Aegis Turtle")
    assert card.is_creature()
"""

from __future__ import annotations

import logging
import os
import re
from typing import Any, Dict, Optional, Set, Tuple

from ..card import Card
from ..card_script.card_database import CardDatabase
from .arena_id_mapper import ArenaIdMapper

logger = logging.getLogger(__name__)

# Default path to cardsfolder relative to this file
_DEFAULT_CARDSFOLDER = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "..",
    "cardsfolder",
)

# Map Scryfall color letters to mana symbols
_COLOR_TO_MANA = {"W": "W", "U": "U", "B": "B", "R": "R", "G": "G"}

# Map basic land names to mana production
_BASIC_LAND_MANA = {
    "Plains": "W",
    "Island": "U",
    "Swamp": "B",
    "Mountain": "R",
    "Forest": "G",
}


def _parse_type_line(type_line: str) -> Tuple[Tuple[str, ...], Tuple[str, ...]]:
    """Parse a Scryfall type_line like 'Creature — Human Warrior' into (types, subtypes)."""
    if not type_line:
        return (), ()

    # Split on em-dash or double-hyphen
    parts = re.split(r"\s*[—–-]{1,2}\s*", type_line, maxsplit=1)
    type_part = parts[0].strip()
    subtype_part = parts[1].strip() if len(parts) > 1 else ""

    # Normalize: uppercase for type matching
    types = tuple(t.upper() for t in type_part.split() if t.strip())
    subtypes = tuple(s.strip() for s in subtype_part.split() if s.strip())

    # Remove supertypes that aren't card types
    card_types = {"CREATURE", "LAND", "ARTIFACT", "ENCHANTMENT", "INSTANT", "SORCERY", "PLANESWALKER", "BATTLE", "KINDRED"}
    # Keep supertypes like LEGENDARY, BASIC in the types tuple
    # but the existing code checks with is_type() which does upper comparison

    return types, subtypes


def _parse_scryfall_mana_cost(mana_cost: str) -> Optional[str]:
    """Convert Scryfall mana_cost '{2}{U}{B}' to Forge format '2 U B'."""
    if not mana_cost:
        return None
    # Remove braces and join with spaces
    symbols = re.findall(r"\{([^}]+)\}", mana_cost)
    if not symbols:
        return None
    return " ".join(symbols)


def _infer_mana_production(name: str, type_line: str) -> Optional[str]:
    """Infer mana production for lands."""
    # Basic lands
    if name in _BASIC_LAND_MANA:
        return _BASIC_LAND_MANA[name]
    # Check for basic land types in type_line (e.g., "Land — Island Swamp")
    for basic_name, color in _BASIC_LAND_MANA.items():
        if basic_name in type_line:
            return color
    return None


class ReplayCardFactory:
    """Creates Card instances from card names, with two-tier lookup.

    Tier 1: Uses CardDatabase (Forge card scripts) for full card data.
    Tier 2: Falls back to ArenaIdMapper cache (Scryfall data) for minimal Card.
    """

    def __init__(
        self,
        mapper: ArenaIdMapper,
        cardsfolder: Optional[str] = None,
        card_db: Optional[CardDatabase] = None,
    ) -> None:
        self._mapper = mapper
        self._card_db = card_db or CardDatabase()

        if card_db is None:
            folder = cardsfolder or _DEFAULT_CARDSFOLDER
            if os.path.isdir(folder):
                count = self._card_db.load_folder(folder)
                logger.info("Loaded %d card scripts from %s", count, folder)
            else:
                logger.warning("Cardsfolder not found: %s", folder)

        self._next_id = 1
        self._tier1_names: Set[str] = set(self._card_db.list_cards())
        self._name_to_arena: Dict[str, Dict[str, Any]] = {}

        # Build reverse lookup: card name → arena cache entry
        for aid_str, entry in mapper._cache.items():
            name = entry.get("name")
            if name and name not in self._name_to_arena:
                self._name_to_arena[name] = entry

    def create_card(
        self, card_name: str, card_id: int = 0, owner_id: int = 0
    ) -> Card:
        """Create a Card instance from a card name.

        Tries Tier 1 (CardDatabase) first, then Tier 2 (Scryfall cache).
        Returns a minimal Card if the name is completely unknown.
        """
        if card_id == 0:
            card_id = self._next_id
            self._next_id += 1

        # Tier 1: CardDatabase
        if card_name in self._tier1_names:
            try:
                card = self._card_db.create_card(card_name, card_id, owner_id)
                card.controller_id = owner_id
                return card
            except (KeyError, Exception) as e:
                logger.debug("Tier 1 failed for %s: %s", card_name, e)

        # Tier 2: Scryfall cache
        arena_entry = self._name_to_arena.get(card_name)
        if arena_entry is not None:
            return self._card_from_scryfall(card_name, arena_entry, card_id, owner_id)

        # Unknown card — return minimal stub
        logger.debug("Unknown card: %s", card_name)
        return Card(card_id=card_id, name=card_name, owner_id=owner_id, controller_id=owner_id)

    def _card_from_scryfall(
        self,
        name: str,
        entry: Dict[str, Any],
        card_id: int,
        owner_id: int,
    ) -> Card:
        """Create a Card from Scryfall cache data."""
        type_line = entry.get("type_line", "")
        types, subtypes = _parse_type_line(type_line)

        mana_cost = _parse_scryfall_mana_cost(entry.get("mana_cost", ""))

        # Power/toughness
        power = None
        toughness = None
        raw_power = entry.get("power")
        raw_toughness = entry.get("toughness")
        if raw_power is not None:
            try:
                power = int(raw_power)
            except (ValueError, TypeError):
                power = 0  # Handle '*' or 'X' as 0
        if raw_toughness is not None:
            try:
                toughness = int(raw_toughness)
            except (ValueError, TypeError):
                toughness = 0

        # Keywords
        keywords_raw = entry.get("keywords", [])
        keywords = {kw.upper() for kw in keywords_raw if isinstance(kw, str)}

        # Mana production for lands
        mana_production = _infer_mana_production(name, type_line)

        return Card(
            card_id=card_id,
            name=name,
            owner_id=owner_id,
            controller_id=owner_id,
            mana_cost=mana_cost,
            types=types,
            subtypes=subtypes,
            power=power,
            toughness=toughness,
            keywords=keywords,
            mana_production=mana_production,
        )

    def coverage_report(self) -> Dict[str, int]:
        """Report how many unique card names fall into each tier.

        Scans all card names in the ArenaIdMapper cache and checks availability.
        """
        tier1 = 0
        tier2 = 0
        unknown = 0

        for name in self._name_to_arena:
            if name in self._tier1_names:
                tier1 += 1
            else:
                tier2 += 1

        return {"tier1": tier1, "tier2": tier2, "unknown": unknown}

    @property
    def known_names(self) -> Set[str]:
        """All card names available (both tiers)."""
        return self._tier1_names | set(self._name_to_arena.keys())
