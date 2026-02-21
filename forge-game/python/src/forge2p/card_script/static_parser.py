"""Static effect parsing: convert Forge S: lines into BoundStaticEffect objects.

Parses static effect parameters from Forge card scripts and creates
BoundStaticEffect instances for the engine's StaticEffects system.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, TYPE_CHECKING

from ..static_effects import BoundStaticEffect
from .filters import parse_valid_card_filter

if TYPE_CHECKING:
    from ..card import Card
    from ..game import Game
    from ..static_effects import StaticEffects


@dataclass
class ParsedStatic:
    """Intermediate representation of a Forge S: line.

    Holds key-value params extracted from the static effect line, e.g.:
      Mode$ Continuous | Affected$ Creature.YouCtrl | AddPower$ 1 | AddToughness$ 1
    becomes:
      params = {"Mode": "Continuous", "Affected": "Creature.YouCtrl",
                "AddPower": "1", "AddToughness": "1"}
    """

    params: Dict[str, str] = field(default_factory=dict)


def build_static_effect(
    parsed: ParsedStatic,
    source_card: "Card",
    battlefield_cards: List["Card"],
) -> BoundStaticEffect:
    """Build a BoundStaticEffect from parsed S: line parameters.

    Args:
        parsed: The parsed static with Mode$, Affected$, AddPower$, etc.
        source_card: The card that owns this static effect.
        battlefield_cards: List of all cards to consider (typically battlefield).

    Returns:
        A BoundStaticEffect whose apply() modifies matching cards.
    """
    affected_str = parsed.params.get("Affected", "Card")
    add_power = int(parsed.params.get("AddPower", "0"))
    add_toughness = int(parsed.params.get("AddToughness", "0"))
    add_keyword = parsed.params.get("AddKeyword", "")
    remove_keyword = parsed.params.get("RemoveKeyword", "")
    description = parsed.params.get("Description", f"{source_card.name} static effect")

    card_filter = parse_valid_card_filter(affected_str, source_card_id=source_card.card_id)
    controller_id = source_card.controller_id or 0

    def apply_fn() -> None:
        for card in battlefield_cards:
            if not card_filter(card, None, controller_id):
                continue
            if add_power and card.power is not None:
                card.power += add_power
            if add_toughness and card.toughness is not None:
                card.toughness += add_toughness
            if add_keyword:
                card.add_keyword(add_keyword)
            if remove_keyword:
                card.remove_keyword(remove_keyword)

    return BoundStaticEffect(apply_fn=apply_fn, description=description)


def register_card_statics(
    source_card: "Card",
    statics_data: List[ParsedStatic],
    static_effects: "StaticEffects",
    battlefield_cards: List["Card"],
) -> List[BoundStaticEffect]:
    """Register card script static effects with the game's StaticEffects.

    For each ParsedStatic:
      1. Build the static effect
      2. Register with static_effects

    Args:
        source_card: The card that owns these static effects.
        statics_data: List of ParsedStatic from the card's S: lines.
        static_effects: The game's StaticEffects manager.
        battlefield_cards: List of all cards to check against.

    Returns:
        List of registered BoundStaticEffect objects (for later unregistration).
    """
    registered: List[BoundStaticEffect] = []
    for parsed in statics_data:
        bound = build_static_effect(parsed, source_card, battlefield_cards)
        static_effects.add(bound)
        registered.append(bound)
    return registered
