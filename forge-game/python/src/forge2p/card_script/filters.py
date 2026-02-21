"""ValidCard$ and ValidTgts$ filter parsing for Forge card scripts.

Parses Forge's filter syntax:
  Type.Qualifier+Qualifier,Type.Qualifier

Examples:
  Creature            -> card.is_creature()
  Creature.YouCtrl    -> creature controlled by 'you'
  Card.Self+kicked    -> the source card AND it was kicked
  Permanent.nonLand+Other -> permanent, not land, not source
  Card.Self,Creature.Other -> source card OR other creatures (comma = OR)
"""

from __future__ import annotations

from typing import Callable, Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from ..card import Card
    from ..game import Game


def parse_valid_card_filter(
    filter_str: str,
    source_card_id: Optional[int] = None,
) -> Callable[["Card", Optional["Game"], int], bool]:
    """Parse a ValidCard$ filter string into a predicate function.

    Args:
        filter_str: Forge filter string (e.g. "Creature.YouCtrl")
        source_card_id: The card_id of the card that owns this filter (for .Self/.Other)

    Returns:
        A function (card, game, controller_id) -> bool
    """
    # Comma-separated parts are OR'd together
    parts = [p.strip() for p in filter_str.split(",")]
    sub_filters = [_build_single_filter(part, source_card_id) for part in parts
                   if not _is_player_only(part)]

    if len(sub_filters) == 0:
        return lambda card, game, controller_id: False
    if len(sub_filters) == 1:
        return sub_filters[0]

    def combined(card: "Card", game: Optional["Game"], controller_id: int) -> bool:
        return any(f(card, game, controller_id) for f in sub_filters)

    return combined


def parse_valid_tgts_filter(
    filter_str: str,
    source_card_id: Optional[int] = None,
) -> "_TargetFilter":
    """Parse a ValidTgts$ filter string into a target filter.

    Like parse_valid_card_filter but also tracks whether players are valid targets.
    The returned callable has an `allows_player` attribute.
    """
    parts = [p.strip() for p in filter_str.split(",")]

    allows_player = any(_is_player_only(part) or part.strip() == "Any" for part in parts)

    sub_filters = [_build_single_filter(part, source_card_id) for part in parts
                   if not _is_player_only(part)]

    if len(sub_filters) == 0:
        card_filter: Callable[["Card", Optional["Game"], int], bool] = lambda card, game, cid: False
    elif len(sub_filters) == 1:
        card_filter = sub_filters[0]
    else:
        def _combined(card: "Card", game: Optional["Game"], controller_id: int) -> bool:
            return any(f(card, game, controller_id) for f in sub_filters)
        card_filter = _combined

    return _TargetFilter(card_filter, allows_player)


class _TargetFilter:
    """Callable wrapper that also carries an allows_player flag."""

    def __init__(
        self,
        card_filter: Callable[["Card", Optional["Game"], int], bool],
        allows_player: bool,
    ):
        self._card_filter = card_filter
        self.allows_player = allows_player

    def __call__(self, card: "Card", game: Optional["Game"], controller_id: int) -> bool:
        return self._card_filter(card, game, controller_id)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _is_player_only(part: str) -> bool:
    """Check if a filter part is 'Player' (not a card filter)."""
    return part.strip() == "Player"


def _build_single_filter(
    part: str,
    source_card_id: Optional[int],
) -> Callable[["Card", Optional["Game"], int], bool]:
    """Build a filter for a single 'Type.Qualifier+Qualifier' segment."""
    # Split on first '.' to separate type from qualifiers
    if "." in part:
        type_str, qualifier_str = part.split(".", 1)
        qualifiers = qualifier_str.split("+")
    else:
        type_str = part
        qualifiers = []

    type_check = _get_type_check(type_str.strip())
    qualifier_checks = [_get_qualifier_check(q.strip(), source_card_id) for q in qualifiers]

    def predicate(card: "Card", game: Optional["Game"], controller_id: int) -> bool:
        if not type_check(card):
            return False
        return all(qc(card, game, controller_id) for qc in qualifier_checks)

    return predicate


def _get_type_check(type_str: str) -> Callable[["Card"], bool]:
    """Return a type-checking function for the given type string."""
    low = type_str.lower()
    if low == "creature":
        return lambda c: c.is_creature()
    elif low == "land":
        return lambda c: c.is_land()
    elif low == "instant":
        return lambda c: "Instant" in c.types or "INSTANT" in (t.upper() for t in c.types)
    elif low == "sorcery":
        return lambda c: "Sorcery" in c.types or "SORCERY" in (t.upper() for t in c.types)
    elif low == "enchantment":
        return lambda c: c.is_enchantment()
    elif low == "artifact":
        return lambda c: c.is_artifact()
    elif low == "permanent":
        return lambda c: c.is_permanent()
    elif low in ("card", "any"):
        return lambda c: True
    else:
        # Unknown type — match nothing
        return lambda c: False


def _get_qualifier_check(
    qualifier: str,
    source_card_id: Optional[int],
) -> Callable[["Card", Optional["Game"], int], bool]:
    """Return a qualifier-checking function."""
    low = qualifier.lower()
    if low == "youctrl":
        return lambda card, game, cid: card.controller_id == cid
    elif low == "oppctrl":
        return lambda card, game, cid: card.controller_id != cid
    elif low == "other":
        if source_card_id is not None:
            return lambda card, game, cid: card.card_id != source_card_id
        else:
            return lambda card, game, cid: True
    elif low == "self":
        if source_card_id is not None:
            return lambda card, game, cid: card.card_id == source_card_id
        else:
            return lambda card, game, cid: True
    elif low == "nonland":
        return lambda card, game, cid: not card.is_land()
    elif low == "nontoken":
        return lambda card, game, cid: not card.is_token
    elif low == "noncreature":
        return lambda card, game, cid: not card.is_creature()
    elif low == "kicked":
        return lambda card, game, cid: card.was_kicked
    else:
        # Unknown qualifier — pass through
        return lambda card, game, cid: True
