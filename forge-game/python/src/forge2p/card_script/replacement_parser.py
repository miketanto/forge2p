"""Replacement effect parsing: convert Forge R: lines into ReplacementEffect objects.

Handles:
- Event$ Moved: zone change interception (ETB tapped, exile-instead-of-graveyard, etc.)
- Event$ DamageDone: damage modification (doubling, prevention, etc.)
"""

from __future__ import annotations

from typing import List, TYPE_CHECKING

from ..events import Event, EventType
from ..replacement import ReplacementEffect, ReplacementHandler

if TYPE_CHECKING:
    from ..card import Card
    from .parser import ParsedReplacement


def build_replacement_from_parsed(
    parsed: "ParsedReplacement",
    source_card: "Card",
) -> ReplacementEffect:
    """Build a ReplacementEffect from a parsed R: line.

    Args:
        parsed: The parsed replacement with Event$, Destination$, ReplaceWith$, etc.
        source_card: The card that owns this replacement effect.

    Returns:
        A ReplacementEffect with predicate and handler functions.
    """
    event_type = parsed.event
    description = parsed.description or f"{source_card.name} replacement effect"

    if event_type == "Moved":
        return _build_moved_replacement(parsed, source_card, description)
    elif event_type == "DamageDone":
        return _build_damage_done_replacement(parsed, source_card, description)

    # Fallback: no-op replacement
    return ReplacementEffect(
        predicate=lambda event: False,
        handler=lambda event: event,
        description=description,
    )


def _build_moved_replacement(
    parsed: "ParsedReplacement",
    source_card: "Card",
    description: str,
) -> ReplacementEffect:
    """Build a replacement effect for Event$ Moved (zone change interception)."""
    destination = parsed.params.get("Destination", "")
    origin = parsed.params.get("Origin", "")
    valid_card = parsed.params.get("ValidCard", "")
    replace_with = parsed.params.get("ReplaceWith", "")

    # Determine if this is a self-referencing replacement
    is_self = "Card.Self" in valid_card or "Self" in valid_card
    card_id = source_card.card_id

    # Normalize destination/origin for matching
    dest_upper = destination.upper() if destination else ""
    origin_upper = origin.upper() if origin else ""

    def predicate(event: Event) -> bool:
        if event.type != EventType.CARD_MOVED:
            return False
        # Check destination
        if dest_upper and event.payload.get("to", "") != dest_upper:
            return False
        # Check origin
        if origin_upper and event.payload.get("from", "") != origin_upper:
            return False
        # Check card filter
        if is_self and event.payload.get("card_id") != card_id:
            return False
        return True

    # Build handler based on ReplaceWith$
    if replace_with == "ETBTapped":
        handler = _make_etb_tapped_handler(source_card)
    elif replace_with == "ExileInstead":
        handler = _make_zone_redirect_handler("EXILE")
    elif replace_with == "ShuffleIntoLibrary":
        handler = _make_zone_redirect_handler("LIBRARY")
    else:
        # Default: pass-through
        handler = lambda event: event

    return ReplacementEffect(predicate=predicate, handler=handler, description=description)


def _build_damage_done_replacement(
    parsed: "ParsedReplacement",
    source_card: "Card",
    description: str,
) -> ReplacementEffect:
    """Build a replacement effect for Event$ DamageDone (damage modification)."""
    valid_source = parsed.params.get("ValidSource", "")
    replace_with = parsed.params.get("ReplaceWith", "")
    controller_id = source_card.controller_id

    # Parse ValidSource to determine which sources trigger the replacement
    # Common patterns:
    # - Creature.YouCtrl+inZoneBattlefield (Gratuitous Violence)
    # - Card.YouCtrl,Emblem.YouCtrl (Twinflame Tyrant)
    requires_you_ctrl = "YouCtrl" in valid_source
    requires_creature = valid_source.startswith("Creature")

    def predicate(event: Event) -> bool:
        if event.type != EventType.DAMAGE_DEALT:
            return False
        # Check controller filter
        if requires_you_ctrl:
            src_controller = event.payload.get("source_controller_id")
            if src_controller is not None and src_controller != controller_id:
                return False
        return True

    # Build handler based on ReplaceWith$
    if replace_with == "DmgTwice":
        handler = _make_double_damage_handler()
    else:
        handler = lambda event: event

    return ReplacementEffect(predicate=predicate, handler=handler, description=description)


def _make_double_damage_handler():
    """Create a handler that doubles the damage amount."""
    def handler(event: Event) -> Event:
        new_payload = dict(event.payload)
        new_payload["amount"] = new_payload.get("amount", 0) * 2
        return Event(event.type, new_payload)
    return handler


def _make_etb_tapped_handler(source_card: "Card"):
    """Create a handler that taps the source card on ETB."""
    def handler(event: Event) -> Event:
        source_card.tap()
        return event
    return handler


def _make_zone_redirect_handler(new_destination: str):
    """Create a handler that redirects the zone change destination."""
    def handler(event: Event) -> Event:
        new_payload = dict(event.payload)
        new_payload["to"] = new_destination
        return Event(event.type, new_payload)
    return handler


def register_card_replacements(
    source_card: "Card",
    replacements_data: List["ParsedReplacement"],
    replacement_handler: ReplacementHandler,
) -> List[ReplacementEffect]:
    """Register card script replacement effects with the game's ReplacementHandler.

    Args:
        source_card: The card that owns these replacement effects.
        replacements_data: List of ParsedReplacement from the card's R: lines.
        replacement_handler: The game's ReplacementHandler.

    Returns:
        List of registered ReplacementEffect objects (for later unregistration).
    """
    registered: List[ReplacementEffect] = []
    for parsed in replacements_data:
        effect = build_replacement_from_parsed(parsed, source_card)
        replacement_handler.add(effect)
        registered.append(effect)
    return registered
