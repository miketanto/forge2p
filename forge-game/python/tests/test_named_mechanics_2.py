"""Tests for Sprint 2 W3: Threshold, Morbid, and Flashback mechanics."""

from __future__ import annotations

import pytest

from forge2p.card import Card
from forge2p.game import Game
from forge2p.game_action_util import has_threshold
from forge2p.phase import PhaseType
from forge2p.player import Player
from forge2p.rules import GameRules
from forge2p.zone import ZoneType

from .helpers import build_game, build_player, advance_to_phase


# ---------------------------------------------------------------------------
# Phase 1: Threshold Condition
# ---------------------------------------------------------------------------


class TestThreshold:
    """has_threshold(player) returns True iff graveyard has 7+ cards."""

    def _player_with_graveyard(self, count: int) -> Player:
        """Create a player with *count* cards in the graveyard."""
        player = build_player(1, "P1")
        graveyard = player.zone(ZoneType.GRAVEYARD)
        for i in range(count):
            card = Card(card_id=5000 + i, name=f"GY Card {i}", owner_id=1)
            graveyard.add(card)
        return player

    def test_below_threshold(self):
        player = self._player_with_graveyard(6)
        assert has_threshold(player) is False

    def test_at_threshold(self):
        player = self._player_with_graveyard(7)
        assert has_threshold(player) is True

    def test_above_threshold(self):
        player = self._player_with_graveyard(10)
        assert has_threshold(player) is True

    def test_empty_graveyard(self):
        player = self._player_with_graveyard(0)
        assert has_threshold(player) is False


# ---------------------------------------------------------------------------
# Phase 1b: Werebear (Threshold test card)
# ---------------------------------------------------------------------------


def _fill_graveyard(player: Player, count: int, start_id: int = 6000) -> None:
    """Add *count* filler cards to the player's graveyard."""
    graveyard = player.zone(ZoneType.GRAVEYARD)
    for i in range(count):
        card = Card(card_id=start_id + i, name=f"Filler {i}", owner_id=player.player_id)
        graveyard.add(card)


def _make_werebear(owner_id: int, card_id: int = 7000) -> Card:
    return Card(
        card_id=card_id,
        name="Werebear",
        owner_id=owner_id,
        mana_cost="1G",
        types=("Creature",),
        subtypes=("Human", "Bear", "Druid"),
        power=1,
        toughness=1,
    )


class TestWerebear:
    """Werebear: 1/1 creature that becomes 4/4 with Threshold."""

    def test_werebear_no_threshold(self):
        """Werebear is 1/1 with fewer than 7 cards in graveyard."""
        game = build_game()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player

        bear = _make_werebear(player.player_id)
        bear.controller_id = player.player_id
        game.action.change_zone(bear, player.zone(ZoneType.BATTLEFIELD), cause="resolve-permanent")
        game.static_effects.apply_all()

        assert bear.power == 1
        assert bear.toughness == 1

    def test_werebear_with_threshold(self):
        """Werebear becomes 4/4 when controller has 7+ cards in graveyard."""
        game = build_game()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player

        bear = _make_werebear(player.player_id)
        bear.controller_id = player.player_id
        _fill_graveyard(player, 7)
        game.action.change_zone(bear, player.zone(ZoneType.BATTLEFIELD), cause="resolve-permanent")
        game.static_effects.apply_all()

        assert bear.power == 4
        assert bear.toughness == 4

    def test_werebear_loses_threshold(self):
        """If graveyard drops below 7, Werebear returns to 1/1."""
        game = build_game()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player

        bear = _make_werebear(player.player_id)
        bear.controller_id = player.player_id
        _fill_graveyard(player, 7)
        game.action.change_zone(bear, player.zone(ZoneType.BATTLEFIELD), cause="resolve-permanent")
        game.static_effects.apply_all()
        assert bear.power == 4

        # Remove cards from graveyard to drop below threshold
        graveyard = player.zone(ZoneType.GRAVEYARD)
        for _ in range(3):
            graveyard.cards.pop()

        game.static_effects.apply_all()
        assert bear.power == 1
        assert bear.toughness == 1
