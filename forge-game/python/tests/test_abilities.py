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


def test_drill_shot_deals_damage(fresh_game):
    game = fresh_game
    advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
    player = game.active_player
    opponent = _opponent(game, player.player_id)

    spell = Card(
        card_id=9000,
        name="Drill Shot",
        owner_id=player.player_id,
        mana_cost="R",
        types=("Sorcery",),
        target_types=("Player", "Creature"),
    )
    player.zone(ZoneType.HAND).add(spell)
    player.add_mana("R", 1)

    game.action.cast_spell(spell, player, target=opponent)
    game.action.resolve_top_of_stack()

    assert opponent.life == game.rules.starting_life - 3


def test_training_captain_has_no_activated_abilities(fresh_game):
    game = fresh_game
    advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
    player = game.active_player

    captain = Card(
        card_id=9100,
        name="Training Captain",
        owner_id=player.player_id,
        mana_cost="2R",
        types=("Creature",),
        power=2,
        toughness=3,
    )
    battlefield = player.zone(ZoneType.BATTLEFIELD)
    battlefield.add(captain)
    captain.controller_id = player.player_id
    captain.summoning_sick = False

    actions = game.legal_actions()
    assert all(not action.startswith(f"activate:{captain.card_id}") for action in actions)


def test_training_captain_has_no_begin_combat_trigger(fresh_game):
    game = fresh_game
    player = game.active_player
    opponent = _opponent(game, player.player_id)

    captain = Card(
        card_id=9200,
        name="Training Captain",
        owner_id=player.player_id,
        mana_cost="2R",
        types=("Creature",),
        power=2,
        toughness=3,
    )
    player.zone(ZoneType.HAND).add(captain)
    player.add_mana("R", 3)

    game.action.cast_spell(captain, player)
    game.action.resolve_top_of_stack()

    starting_life = opponent.life
    while game.phase_handler.current_phase != PhaseType.BEGIN_COMBAT:
        game.advance_phase()

    assert opponent.life == starting_life
