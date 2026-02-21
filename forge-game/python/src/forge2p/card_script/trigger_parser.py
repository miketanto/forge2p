"""Trigger parsing: convert Forge T: lines into engine Trigger objects.

Parses trigger parameters from Forge card scripts and maps them
to the existing TriggerHandler / EventType system.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, TYPE_CHECKING

from ..events import EventType, Event
from ..trigger import Trigger

if TYPE_CHECKING:
    from ..card import Card
    from ..game import Game


@dataclass
class ParsedTrigger:
    """Intermediate representation of a Forge T: line.

    This holds the key-value params extracted from the trigger line, e.g.:
      Mode$ ChangesZone | Destination$ Battlefield | ValidCard$ Creature.Other
    becomes:
      params = {"Mode": "ChangesZone", "Destination": "Battlefield", "ValidCard": "Creature.Other"}

    Note: W1's parser will provide these; this is a compatible stand-in.
    """

    params: Dict[str, str] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Phase 2: Trigger Mode -> EventType mapping
# ---------------------------------------------------------------------------

# Noncreature-indicative ValidCard$ values
_NONCREATURE_INDICATORS = {"nonCreature", "Instant", "Sorcery", "Instant,Sorcery"}


def map_trigger_mode(parsed: ParsedTrigger) -> EventType:
    """Map a Forge trigger's Mode$ (plus context params) to an EventType.

    Args:
        parsed: The parsed trigger with Mode$, Origin$, Destination$, ValidCard$, etc.

    Returns:
        The matching EventType for the engine's trigger system.
    """
    mode = parsed.params.get("Mode", "")
    origin = parsed.params.get("Origin", "")
    destination = parsed.params.get("Destination", "")
    valid_card = parsed.params.get("ValidCard", "")

    if mode == "ChangesZone":
        return _map_changes_zone(origin, destination, valid_card)
    elif mode == "SpellCast":
        return _map_spell_cast(valid_card)
    elif mode == "DamageDone":
        return EventType.DAMAGE_DEALT
    elif mode == "AttackersDeclared":
        return EventType.ATTACK_DECLARED
    elif mode == "LifeGained":
        return EventType.LIFE_GAINED
    elif mode == "LifeLost":
        return EventType.LIFE_LOST
    elif mode == "Phase":
        return EventType.PHASE_CHANGED
    else:
        # Default fallback
        return EventType.CARD_MOVED


def _map_changes_zone(origin: str, destination: str, valid_card: str) -> EventType:
    """Map ChangesZone trigger to specific EventType based on origin/destination/card type."""
    dest_lower = destination.lower()
    origin_lower = origin.lower()

    if dest_lower == "battlefield":
        # Something entering the battlefield
        base_type = valid_card.split(".")[0] if valid_card else ""
        if base_type.lower() == "land":
            return EventType.LAND_PLAYED
        # Default: creature enters (most common ETB trigger)
        return EventType.CREATURE_ENTERS

    if origin_lower == "battlefield" and dest_lower == "graveyard":
        return EventType.CREATURE_DIES

    if origin_lower == "battlefield":
        # Leaving battlefield to anywhere else
        return EventType.PERMANENT_LEAVES

    # Generic zone change
    return EventType.CARD_MOVED


def _map_spell_cast(valid_card: str) -> EventType:
    """Map SpellCast trigger to CARD_CAST or NONCREATURE_CAST."""
    if not valid_card:
        return EventType.CARD_CAST

    # Check if the ValidCard$ indicates noncreature spells
    base_type = valid_card.split(".")[0]
    # Check for explicit noncreature types
    if base_type in ("Instant", "Sorcery"):
        return EventType.NONCREATURE_CAST
    # Check for ".nonCreature" qualifier
    if "nonCreature" in valid_card:
        return EventType.NONCREATURE_CAST

    return EventType.CARD_CAST
