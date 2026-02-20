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


# ---------------------------------------------------------------------------
# Card advantage effects
# ---------------------------------------------------------------------------

def draw_cards(game: "Game", player: Player, count: int) -> None:
    """Have a player draw N cards."""
    game.action.draw_cards(player, count)


def scry(game: "Game", player: Player, count: int, *, keep_on_top: bool = True) -> None:
    """Scry N (simplified: scry 1 = keep on top or put on bottom)."""
    library = player.zone(ZoneType.LIBRARY)
    if len(library) == 0:
        return
    for _ in range(min(count, len(library))):
        top_card = library.cards[-1]
        if not keep_on_top:
            library.cards.remove(top_card)
            library.cards.insert(0, top_card)


def force_discard(game: "Game", player: Player, card: Card) -> None:
    """Force a player to discard a specific card from hand."""
    game.action.discard_card(card, player)


def discard_random(game: "Game", player: Player) -> None:
    """Force a player to discard a random card from hand."""
    import random
    hand = player.zone(ZoneType.HAND)
    if len(hand) == 0:
        return
    card = random.choice(hand.cards)
    game.action.discard_card(card, player)


def mill(game: "Game", player: Player, count: int) -> None:
    """Mill N: move top N cards from library to graveyard."""
    library = player.zone(ZoneType.LIBRARY)
    graveyard = player.zone(ZoneType.GRAVEYARD)
    for _ in range(min(count, len(library))):
        top = library.cards[-1]
        library.remove(top)
        graveyard.add(top)


# ---------------------------------------------------------------------------
# Pump effects
# ---------------------------------------------------------------------------

def pump_creature(game: "Game", target: Card, power_bonus: int, toughness_bonus: int) -> None:
    """Temporarily pump a creature's power and toughness.

    Note: This modifies base stats directly. For true end-of-turn cleanup,
    a temporary effects system is needed (W2's responsibility).
    """
    if target.power is not None:
        target.power += power_bonus
    if target.toughness is not None:
        target.toughness += toughness_bonus


# ---------------------------------------------------------------------------
# Life effects
# ---------------------------------------------------------------------------

def gain_life(game: "Game", player: Player, amount: int) -> None:
    """Player gains life."""
    player.gain_life(amount)


def lose_life(game: "Game", player: Player, amount: int) -> None:
    """Player loses life."""
    player.lose_life(amount)


def drain(game: "Game", source_player: Player, target_player: Player, amount: int) -> None:
    """Drain: target loses life, source gains life."""
    target_player.lose_life(amount)
    source_player.gain_life(amount)


# ---------------------------------------------------------------------------
# Counterspell effects
# ---------------------------------------------------------------------------

def counter_spell(game: "Game", target: Card) -> None:
    """Counter a spell on the stack (move to owner's graveyard without resolving)."""
    if target in game.stack.cards:
        game.stack.cards.remove(target)
        target.zone = None
    owner = game.player(target.owner_id)
    graveyard = owner.zone(ZoneType.GRAVEYARD)
    graveyard.add(target)
