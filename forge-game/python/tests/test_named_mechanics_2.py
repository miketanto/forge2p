"""Tests for Sprint 2 W3: Threshold, Morbid, and Flashback mechanics."""

from __future__ import annotations

import pytest

from forge2p.card import Card
from forge2p.game import Game
from forge2p.game_action_util import has_threshold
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
