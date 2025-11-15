"""Tests covering activated and triggered abilities in the Python engine."""

from __future__ import annotations

import pytest

from forge2p.card import Card
from forge2p.phase import PhaseType
from forge2p.zone import ZoneType

from .helpers import advance_to_phase, build_game


@pytest.fixture()
def fresh_game():
    return build_game()


def _opponent(game, player_id: int):
    return game.opponents(player_id)[0]


def test_pyromancer_etb_deals_damage(fresh_game):
    game = fresh_game
    player = game.active_player
    opponent = _opponent(game, player.player_id)

    pyromancer = Card(
        card_id=9000,
        name="Viashino Pyromancer",
        owner_id=player.player_id,
        mana_cost="R",
        types=("Creature",),
        power=2,
        toughness=1,
    )
    player.zone(ZoneType.HAND).add(pyromancer)
    player.add_mana("R", 1)

    game.action.cast_spell(pyromancer, player)
    game.action.resolve_top_of_stack()

    assert pyromancer.zone.zone_type is ZoneType.BATTLEFIELD
    assert opponent.life == game.rules.starting_life - 2


def test_bruiser_activated_ability_taps_and_damages(fresh_game):
    game = fresh_game
    advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
    player = game.active_player
    opponent = _opponent(game, player.player_id)

    bruiser = Card(
        card_id=9100,
        name="Flameheart Bruiser",
        owner_id=player.player_id,
        mana_cost="3",
        types=("Creature",),
        power=3,
        toughness=4,
    )
    battlefield = player.zone(ZoneType.BATTLEFIELD)
    battlefield.add(bruiser)
    bruiser.controller_id = player.player_id
    bruiser.summoning_sick = False

    ability_action = f"activate:{bruiser.card_id}:searing-strike->player:{opponent.player_id}"
    actions = game.legal_actions()
    assert ability_action in actions

    game.action.activate_ability(bruiser, "searing-strike", player, target=opponent)

    assert bruiser.tapped is True
    assert opponent.life == game.rules.starting_life - 1

    actions_after = game.legal_actions()
    assert ability_action not in actions_after


def test_bruiser_trigger_begin_combat(fresh_game):
    game = fresh_game
    player = game.active_player
    opponent = _opponent(game, player.player_id)

    bruiser = Card(
        card_id=9200,
        name="Flameheart Bruiser",
        owner_id=player.player_id,
        mana_cost="3",
        types=("Creature",),
        power=3,
        toughness=4,
    )
    player.zone(ZoneType.HAND).add(bruiser)
    player.add_mana("R", 3)

    game.action.cast_spell(bruiser, player)
    game.action.resolve_top_of_stack()

    starting_life = opponent.life
    while game.phase_handler.current_phase != PhaseType.BEGIN_COMBAT:
        game.advance_phase()

    assert opponent.life == starting_life - 1
