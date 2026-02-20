"""Tests for kicker costs, X costs, stun counters, and -1/-1 counters (W4 Sprint 2)."""

from __future__ import annotations

import pytest

from forge2p.card import Card, TemporaryEffect
from forge2p.game import Game
from forge2p.mana import ManaCost
from forge2p.phase import PhaseType
from forge2p.player import Player
from forge2p.rules import GameRules
from forge2p.zone import ZoneType

from .helpers import build_game, build_player, advance_to_phase


# ---------------------------------------------------------------------------
# Helper: set up a game in main phase with mana available
# ---------------------------------------------------------------------------

def setup_game_with_mana(p1_mana: dict[str, int] | None = None,
                         p2_mana: dict[str, int] | None = None) -> Game:
    """Create a game in MAIN_PRECOMBAT with specified mana in pools."""
    game = build_game()
    advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
    if p1_mana:
        for symbol, amount in p1_mana.items():
            game.players[0].add_mana(symbol, amount)
    if p2_mana:
        for symbol, amount in p2_mana.items():
            game.players[1].add_mana(symbol, amount)
    return game


def add_card_to_hand(game: Game, player_idx: int, **kwargs) -> Card:
    """Create a card and add it to the specified player's hand."""
    player = game.players[player_idx]
    card_id = 900 + len(player.zone(ZoneType.HAND).cards)
    card = Card(card_id=card_id, owner_id=player.player_id, **kwargs)
    player.zone(ZoneType.HAND).add(card)
    return card


# ===========================================================================
# Phase 1: Kicker Tests
# ===========================================================================


class TestKickerCostPayment:
    """Test kicker cost payment during casting."""

    def test_cast_without_kicker_base_cost_only(self):
        """Card with kicker, player has only base cost → cast without kicker."""
        game = setup_game_with_mana(p1_mana={"R": 1})
        card = add_card_to_hand(game, 0,
                                name="Burst Lightning",
                                mana_cost="R",
                                types=("INSTANT",),
                                kicker_cost="4",
                                target_types=("creature", "player"))
        # Add a target creature for the opponent
        target = Card(card_id=800, name="Bear", owner_id=2, power=2, toughness=2,
                      types=("CREATURE",), controller_id=2)
        game.players[1].zone(ZoneType.BATTLEFIELD).add(target)

        game.action.cast_spell(card, game.players[0], target=target)
        assert card.was_kicked is False
        assert game.players[0].mana_pool.total_mana() == 0  # R spent

    def test_cast_with_kicker_enough_mana(self):
        """Card with kicker, player has enough for base + kicker → auto-kick."""
        game = setup_game_with_mana(p1_mana={"R": 1, "W": 4})
        card = add_card_to_hand(game, 0,
                                name="Burst Lightning",
                                mana_cost="R",
                                types=("INSTANT",),
                                kicker_cost="4",
                                target_types=("creature", "player"))
        target = Card(card_id=800, name="Bear", owner_id=2, power=2, toughness=2,
                      types=("CREATURE",), controller_id=2)
        game.players[1].zone(ZoneType.BATTLEFIELD).add(target)

        game.action.cast_spell(card, game.players[0], target=target)
        assert card.was_kicked is True
        assert game.players[0].mana_pool.total_mana() == 0  # R + 4 generic spent

    def test_cast_no_kicker_cost_stays_false(self):
        """Card without kicker → was_kicked stays False."""
        game = setup_game_with_mana(p1_mana={"R": 1})
        card = add_card_to_hand(game, 0,
                                name="Lightning Bolt",
                                mana_cost="R",
                                types=("INSTANT",),
                                target_types=("creature", "player"))
        target = Card(card_id=800, name="Bear", owner_id=2, power=2, toughness=2,
                      types=("CREATURE",), controller_id=2)
        game.players[1].zone(ZoneType.BATTLEFIELD).add(target)

        game.action.cast_spell(card, game.players[0], target=target)
        assert card.was_kicked is False

    def test_kicker_with_colored_cost(self):
        """Kicker cost with colored mana (e.g. kicker R)."""
        game = setup_game_with_mana(p1_mana={"R": 2})
        card = add_card_to_hand(game, 0,
                                name="Test Kicker Card",
                                mana_cost="R",
                                types=("INSTANT",),
                                kicker_cost="R",
                                target_types=("creature", "player"))
        target = Card(card_id=800, name="Bear", owner_id=2, power=2, toughness=2,
                      types=("CREATURE",), controller_id=2)
        game.players[1].zone(ZoneType.BATTLEFIELD).add(target)

        game.action.cast_spell(card, game.players[0], target=target)
        assert card.was_kicked is True
        assert game.players[0].mana_pool.total_mana() == 0  # 2R spent

    def test_kicker_not_enough_for_colored_kicker(self):
        """Kicker cost needs specific color player doesn't have."""
        game = setup_game_with_mana(p1_mana={"R": 1, "W": 1})
        card = add_card_to_hand(game, 0,
                                name="Test Kicker Card",
                                mana_cost="R",
                                types=("INSTANT",),
                                kicker_cost="R",  # needs 2R total, only have 1R+1W
                                target_types=("creature", "player"))
        target = Card(card_id=800, name="Bear", owner_id=2, power=2, toughness=2,
                      types=("CREATURE",), controller_id=2)
        game.players[1].zone(ZoneType.BATTLEFIELD).add(target)

        game.action.cast_spell(card, game.players[0], target=target)
        assert card.was_kicked is False  # Can't afford kicker
