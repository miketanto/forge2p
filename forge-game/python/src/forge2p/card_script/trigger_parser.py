"""Trigger parsing: convert Forge T: lines into engine Trigger objects.

Parses trigger parameters from Forge card scripts and maps them
to the existing TriggerHandler / EventType system.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, TYPE_CHECKING

from ..events import EventType, Event
from ..trigger import Trigger
from ..replacement import ReplacementEffect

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


@dataclass
class ParsedReplacement:
    """Intermediate representation of a Forge R: line.

    Holds key-value params like:
      Event$ Moved | Destination$ Graveyard | ReplaceWith$ ExileInstead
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
    elif mode == "Untaps":
        return EventType.PHASE_CHANGED  # untap step fires PHASE_CHANGED
    elif mode == "Always":
        return EventType.PHASE_CHANGED  # upkeep/each turn fires PHASE_CHANGED
    elif mode == "DamageDealtOnce":
        return EventType.DAMAGE_DEALT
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


# ---------------------------------------------------------------------------
# Phase 3: Trigger Condition Builder
# ---------------------------------------------------------------------------

def build_trigger_condition(
    parsed: ParsedTrigger,
    source_card: "Card",
) -> Callable[[Event], bool]:
    """Build a condition function from trigger parameters.

    The returned predicate checks an Event's payload against the trigger's
    ValidCard$, TriggerZones$, Origin$, Destination$ constraints.

    Args:
        parsed: The parsed trigger with its key-value params.
        source_card: The card that owns this trigger (for .Self/.Other checks).

    Returns:
        A function (event) -> bool that returns True if the trigger should fire.
    """
    valid_card_str = parsed.params.get("ValidCard", "")

    # Build the card filter from ValidCard$ (if present)
    if valid_card_str:
        from .filters import parse_valid_card_filter
        card_filter = parse_valid_card_filter(valid_card_str, source_card_id=source_card.card_id)
    else:
        card_filter = None

    def condition(event: Event) -> bool:
        if card_filter is None:
            return True

        # The event payload carries card_id and controller_id.
        card_id = event.payload.get("card_id")
        controller_id = event.payload.get("controller_id", source_card.controller_id or 0)

        # Check if this event is about the source card
        if card_id == source_card.card_id:
            # Use the actual source card for full qualifier checking (e.g., kicked)
            return card_filter(source_card, None, source_card.controller_id or 0)

        # For non-source cards, build a proxy from event payload.
        # Infer card types from event type since payloads don't always carry types.
        card_types = tuple(event.payload.get("card_types", ()))
        if not card_types:
            card_types = _infer_types_from_event(event.type)
        proxy = _EventCardProxy(
            card_id=card_id,
            card_name=event.payload.get("card_name", ""),
            controller_id=controller_id,
            card_types=card_types,
        )
        return card_filter(proxy, None, source_card.controller_id or 0)

    return condition


def _infer_types_from_event(event_type: EventType) -> tuple:
    """Infer card types from the EventType when the payload doesn't include them."""
    if event_type == EventType.CREATURE_ENTERS or event_type == EventType.CREATURE_DIES:
        return ("Creature",)
    elif event_type == EventType.LAND_PLAYED:
        return ("Land",)
    elif event_type == EventType.NONCREATURE_CAST:
        # We know it's not a creature, but we don't know the exact type.
        # Return a generic non-creature permanent type for "Card" matches.
        return ("Spell",)
    elif event_type == EventType.CARD_CAST:
        return ("Spell",)
    return ()


class _EventCardProxy:
    """Lightweight proxy to check card filters against event payload data.

    Events don't carry full Card objects, just card_id, card_name, controller_id.
    This proxy implements enough of the Card interface for filters to work.
    """

    def __init__(self, card_id: int, card_name: str = "", controller_id: int = 0,
                 card_types: tuple = ()):
        self.card_id = card_id
        self.name = card_name
        self.controller_id = controller_id
        self.types = card_types
        self.power = None
        self.toughness = None
        self.is_token = False
        self.was_kicked = False
        self.subtypes = ()

    def is_creature(self) -> bool:
        return "Creature" in self.types or "CREATURE" in (t.upper() for t in self.types)

    def is_land(self) -> bool:
        return "Land" in self.types or "LAND" in (t.upper() for t in self.types)

    def is_enchantment(self) -> bool:
        return "Enchantment" in self.types or "ENCHANTMENT" in (t.upper() for t in self.types)

    def is_artifact(self) -> bool:
        return "Artifact" in self.types or "ARTIFACT" in (t.upper() for t in self.types)

    def is_permanent(self) -> bool:
        return self.is_creature() or self.is_enchantment() or self.is_artifact() or self.is_land()


# ---------------------------------------------------------------------------
# Phase 4: Trigger Effect Builder + Registration
# ---------------------------------------------------------------------------

# Type for the effect resolver callback (W2's AbilityEngine will provide the real one)
EffectResolver = Callable[[str, "Card", Optional["Game"], Event], None]


def _default_effect_resolver(db_string: str, source_card: "Card",
                             game: Optional["Game"], event: Event) -> None:
    """Default no-op resolver. Replaced by W2's AbilityEngine at integration time."""
    pass


def build_trigger_effect(
    parsed: ParsedTrigger,
    svars: Dict[str, str],
    source_card: "Card",
    game: Optional["Game"],
    effect_resolver: Optional[EffectResolver] = None,
) -> Callable[[Event], None]:
    """Build an effect function from trigger parameters.

    Args:
        parsed: The parsed trigger with Execute$ referencing an SVar.
        svars: Card's SVar dictionary mapping names to DB$ ability strings.
        source_card: The card that owns this trigger.
        game: The game instance (may be None for testing).
        effect_resolver: Callback that executes a DB$ ability string.
            Signature: (db_string, source_card, game, event) -> None

    Returns:
        A function (event) -> None that executes the trigger's effect.
    """
    execute_name = parsed.params.get("Execute", "")
    resolver = effect_resolver or _default_effect_resolver

    if not execute_name:
        return lambda event: None

    db_string = svars.get(execute_name, "")

    def effect(event: Event) -> None:
        resolver(db_string, source_card, game, event)

    return effect


def register_card_triggers(
    source_card: "Card",
    triggers_data: List[ParsedTrigger],
    svars: Dict[str, str],
    trigger_handler: "TriggerHandler",
    game: Optional["Game"],
    effect_resolver: Optional[EffectResolver] = None,
) -> List[Trigger]:
    """Register card script triggers with the game's TriggerHandler.

    For each ParsedTrigger:
      1. Map trigger mode → EventType
      2. Build condition function
      3. Build effect function
      4. Create Trigger and register

    Args:
        source_card: The card that owns these triggers.
        triggers_data: List of ParsedTrigger from the card's T: lines.
        svars: Card's SVar dictionary.
        trigger_handler: The game's TriggerHandler to register with.
        game: The game instance.
        effect_resolver: Callback for executing DB$ ability strings.

    Returns:
        List of registered Trigger objects (for later unregistration).
    """
    from ..trigger import TriggerHandler

    registered: List[Trigger] = []
    for parsed in triggers_data:
        event_type = map_trigger_mode(parsed)
        condition = build_trigger_condition(parsed, source_card)
        effect = build_trigger_effect(parsed, svars, source_card, game,
                                       effect_resolver=effect_resolver)
        description = parsed.params.get("TriggerDescription", "")
        trigger = Trigger(event_type, condition, effect, description)
        trigger_handler.register(trigger)
        registered.append(trigger)

    return registered


# ---------------------------------------------------------------------------
# Phase 6: Replacement Effect Parser
# ---------------------------------------------------------------------------

# Map of replacement zone names to event payload values
_ZONE_MAP = {
    "Graveyard": "GRAVEYARD",
    "Exile": "EXILE",
    "Hand": "HAND",
    "Battlefield": "BATTLEFIELD",
    "Library": "LIBRARY",
}

# Map of ReplaceWith$ values to replacement destination zones
_REPLACE_WITH_DESTINATION = {
    "ExileInstead": "EXILE",
}


def build_replacement_effect(
    parsed: ParsedReplacement,
    source_card: "Card",
) -> ReplacementEffect:
    """Build a ReplacementEffect from parsed R: line parameters.

    Args:
        parsed: The parsed replacement with Event$, Destination$, ReplaceWith$, etc.
        source_card: The card that owns this replacement effect.

    Returns:
        A ReplacementEffect with predicate and handler.
    """
    event_type_str = parsed.params.get("Event", "")
    destination = parsed.params.get("Destination", "")
    replace_with = parsed.params.get("ReplaceWith", "")
    description = parsed.params.get("Description", f"{source_card.name} replacement effect")

    # Resolve expected destination zone name
    expected_dest = _ZONE_MAP.get(destination, destination.upper())
    # Resolve replacement destination
    new_dest = _REPLACE_WITH_DESTINATION.get(replace_with, expected_dest)

    def predicate(event: Event) -> bool:
        # Only match CARD_MOVED events (the "Moved" replacement event type)
        if event_type_str == "Moved" and event.type != EventType.CARD_MOVED:
            return False
        # Check if destination matches
        if destination:
            event_dest = event.payload.get("to", "")
            if event_dest != expected_dest:
                return False
        return True

    def handler(event: Event) -> Event:
        # Replace the destination in the payload
        new_payload = dict(event.payload)
        new_payload["to"] = new_dest
        return Event(event.type, new_payload)

    return ReplacementEffect(predicate=predicate, handler=handler, description=description)


def register_card_replacements(
    source_card: "Card",
    replacements_data: List[ParsedReplacement],
    replacement_handler: "ReplacementHandler",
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
        effect = build_replacement_effect(parsed, source_card)
        replacement_handler.add(effect)
        registered.append(effect)
    return registered
