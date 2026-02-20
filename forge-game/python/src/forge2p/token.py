"""Token creation framework for the minimal engine."""

from __future__ import annotations

from typing import Optional, Tuple, TYPE_CHECKING

from .card import Card
from .player import Player
from .zone import ZoneType

if TYPE_CHECKING:
    from .game import Game

# Global counter for generating unique token card IDs.
_next_token_id = 90000


def _allocate_token_id() -> int:
    global _next_token_id
    tid = _next_token_id
    _next_token_id += 1
    return tid


def create_token(
    game: "Game",
    name: str,
    types: Tuple[str, ...],
    controller: Player,
    subtypes: Tuple[str, ...] = (),
    power: Optional[int] = None,
    toughness: Optional[int] = None,
    mana_cost: Optional[str] = None,
) -> Card:
    """Create a token and place it on the controller's battlefield."""
    token = Card(
        card_id=_allocate_token_id(),
        name=name,
        owner_id=controller.player_id,
        controller_id=controller.player_id,
        types=types,
        subtypes=subtypes,
        power=power,
        toughness=toughness,
        mana_cost=mana_cost,
        is_token=True,
        summoning_sick=True,
    )
    battlefield = controller.zone(ZoneType.BATTLEFIELD)
    battlefield.add(token)
    return token


# ---------------------------------------------------------------------------
# Common creature token templates
# ---------------------------------------------------------------------------

def create_goblin_token(game: "Game", controller: Player) -> Card:
    """1/1 red Goblin creature token."""
    return create_token(
        game=game,
        name="Goblin",
        types=("CREATURE",),
        subtypes=("Goblin",),
        power=1,
        toughness=1,
        controller=controller,
    )


def create_soldier_token(game: "Game", controller: Player) -> Card:
    """1/1 white Soldier creature token."""
    return create_token(
        game=game,
        name="Soldier",
        types=("CREATURE",),
        subtypes=("Soldier",),
        power=1,
        toughness=1,
        controller=controller,
    )


def create_cat_token(game: "Game", controller: Player) -> Card:
    """1/1 white Cat creature token (with lifelink when keyword system available)."""
    return create_token(
        game=game,
        name="Cat",
        types=("CREATURE",),
        subtypes=("Cat",),
        power=1,
        toughness=1,
        controller=controller,
    )


def create_beast_token(game: "Game", controller: Player) -> Card:
    """3/3 green Beast creature token."""
    return create_token(
        game=game,
        name="Beast",
        types=("CREATURE",),
        subtypes=("Beast",),
        power=3,
        toughness=3,
        controller=controller,
    )


def create_spirit_token(game: "Game", controller: Player) -> Card:
    """1/1 white Spirit creature token (with flying when keyword system available)."""
    return create_token(
        game=game,
        name="Spirit",
        types=("CREATURE",),
        subtypes=("Spirit",),
        power=1,
        toughness=1,
        controller=controller,
    )
