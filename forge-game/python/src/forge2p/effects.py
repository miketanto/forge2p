"""Effect implementations for the minimal engine (W4).

Provides reusable effect functions: destroy, exile, bounce, sacrifice,
fight, bite, draw, discard, mill, scry, pump, and life gain/loss.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from .card import Card
from .player import Player
from .zone import ZoneType

if TYPE_CHECKING:
    from .game import Game


# ---------------------------------------------------------------------------
# Removal effects
# ---------------------------------------------------------------------------

def destroy_creature(game: "Game", target: Card) -> None:
    """Destroy a creature (move to owner's graveyard)."""
    if not target.is_creature():
        return
    # TODO: Respect indestructible when W2 merges keyword system
    if getattr(target, "indestructible", False):
        return
    owner = game.player(target.owner_id)
    graveyard = owner.zone(ZoneType.GRAVEYARD)
    target.reset_damage()
    game.action.change_zone(target, graveyard, cause="destroy")


def destroy_permanent(game: "Game", target: Card) -> None:
    """Destroy any permanent (move to owner's graveyard)."""
    if getattr(target, "indestructible", False):
        return
    owner = game.player(target.owner_id)
    graveyard = owner.zone(ZoneType.GRAVEYARD)
    target.reset_damage()
    game.action.change_zone(target, graveyard, cause="destroy")


def exile_permanent(game: "Game", target: Card) -> None:
    """Exile a permanent (move to owner's exile zone)."""
    owner = game.player(target.owner_id)
    exile = owner.zone(ZoneType.EXILE)
    target.reset_damage()
    game.action.change_zone(target, exile, cause="exile")


def bounce_permanent(game: "Game", target: Card) -> None:
    """Return a permanent to its owner's hand."""
    owner = game.player(target.owner_id)
    hand = owner.zone(ZoneType.HAND)
    target.reset_damage()
    game.action.change_zone(target, hand, cause="bounce")


def sacrifice_permanent(game: "Game", target: Card) -> None:
    """Sacrifice a permanent (bypasses indestructible)."""
    owner = game.player(target.owner_id)
    graveyard = owner.zone(ZoneType.GRAVEYARD)
    target.reset_damage()
    game.action.change_zone(target, graveyard, cause="sacrifice")


def fight(game: "Game", creature_a: Card, creature_b: Card) -> None:
    """Two creatures fight: each deals damage equal to its power to the other."""
    power_a = creature_a.power or 0
    power_b = creature_b.power or 0
    creature_a.mark_damage(power_b)
    creature_b.mark_damage(power_a)


def bite(game: "Game", source: Card, target: Card) -> None:
    """One-sided fight: source deals damage equal to its power to target."""
    power = source.power or 0
    target.mark_damage(power)
