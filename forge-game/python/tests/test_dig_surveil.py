"""Tests for Dig/Surveil library search mechanics (W3 Sprint 4)."""

from __future__ import annotations

import pytest

from forge2p.card import Card
from forge2p.card_script.ability_engine import AbilityContext, build_default_engine
from forge2p.card_script.api_types import ApiType
from forge2p.player import Player
from forge2p.rules import GameRules
from forge2p.game import Game
from forge2p.zone import ZoneType


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_player(pid: int) -> Player:
    """Create a player with an empty library (tests will populate it)."""
    player = Player(player_id=pid, name=f"P{pid}")
    player.ensure_zones()
    return player


def _make_game(p1: Player, p2: Player) -> Game:
    """Create a game without starting (no draw step that empties libraries)."""
    game = Game(players=[p1, p2], rules=GameRules())
    # Don't call game.start() — Dig tests set up library manually
    return game


def _make_creature(card_id: int, name: str, owner_id: int) -> Card:
    return Card(
        card_id=card_id, name=name, owner_id=owner_id,
        types=("Creature",), power=2, toughness=2,
    )


def _make_land(card_id: int, name: str, owner_id: int) -> Card:
    return Card(
        card_id=card_id, name=name, owner_id=owner_id,
        types=("Land",),
    )


def _make_instant(card_id: int, name: str, owner_id: int) -> Card:
    return Card(
        card_id=card_id, name=name, owner_id=owner_id,
        types=("Instant",), mana_cost="1R",
    )


# ---------------------------------------------------------------------------
# Phase 1: Dig handler tests
# ---------------------------------------------------------------------------


class TestDigBasic:
    """Dig: reveal top N, pick M valid cards, rest to RestDestination."""

    def test_dig_3_pick_1_creature_to_hand(self):
        """Dig 3, pick 1 creature -> hand, rest -> graveyard."""
        p1 = _make_player(1)
        p2 = _make_player(2)
        library = p1.zone(ZoneType.LIBRARY)

        # Stack library bottom-to-top: land, creature, instant
        # Top of library = last element (cards[-1])
        land = _make_land(101, "Plains", 1)
        creature = _make_creature(102, "Bear", 1)
        instant = _make_instant(103, "Bolt", 1)
        library.add(land)      # bottom
        library.add(creature)  # middle
        library.add(instant)   # top

        game = _make_game(p1, p2)
        engine = build_default_engine()

        source_card = Card(card_id=999, name="Tutor Spell", owner_id=1)

        engine.execute(
            params={
                "api_type": "Dig",
                "DigNum$": "3",
                "ChangeNum$": "1",
                "ChangeValid$": "Creature",
                "DestinationZone$": "Hand",
                "RestDestination$": "Graveyard",
            },
            game=game,
            controller=p1,
            card=source_card,
        )

        hand = p1.zone(ZoneType.HAND)
        graveyard = p1.zone(ZoneType.GRAVEYARD)

        # The creature should be in hand
        assert creature in hand.cards
        # The land and instant should be in graveyard
        assert land in graveyard.cards
        assert instant in graveyard.cards
        # Library should be empty
        assert len(library) == 0

    def test_dig_5_pick_2_cards_to_hand_rest_bottom(self):
        """Dig 5, pick 2 any cards -> hand, rest -> bottom of library."""
        p1 = _make_player(1)
        p2 = _make_player(2)
        library = p1.zone(ZoneType.LIBRARY)

        cards = []
        for i in range(5):
            c = _make_creature(110 + i, f"Creature_{i}", 1)
            library.add(c)
            cards.append(c)

        game = _make_game(p1, p2)
        engine = build_default_engine()
        source_card = Card(card_id=999, name="Big Dig", owner_id=1)

        engine.execute(
            params={
                "api_type": "Dig",
                "DigNum$": "5",
                "ChangeNum$": "2",
                "ChangeValid$": "Card",
                "DestinationZone$": "Hand",
                "RestDestination$": "LibraryBottom",
            },
            game=game,
            controller=p1,
            card=source_card,
        )

        hand = p1.zone(ZoneType.HAND)
        # Should have picked 2 cards
        assert len(hand) == 2
        # Remaining 3 should be at bottom of library
        assert len(library) == 3

    def test_dig_3_no_valid_picks_all_to_rest(self):
        """Dig 3 with no valid picks -> all go to RestDestination."""
        p1 = _make_player(1)
        p2 = _make_player(2)
        library = p1.zone(ZoneType.LIBRARY)

        # Put 3 lands in library, but filter requires Creature
        for i in range(3):
            library.add(_make_land(120 + i, f"Land_{i}", 1))

        game = _make_game(p1, p2)
        engine = build_default_engine()
        source_card = Card(card_id=999, name="Failed Dig", owner_id=1)

        engine.execute(
            params={
                "api_type": "Dig",
                "DigNum$": "3",
                "ChangeNum$": "1",
                "ChangeValid$": "Creature",
                "DestinationZone$": "Hand",
                "RestDestination$": "Graveyard",
            },
            game=game,
            controller=p1,
            card=source_card,
        )

        hand = p1.zone(ZoneType.HAND)
        graveyard = p1.zone(ZoneType.GRAVEYARD)

        # No creatures found — nothing in hand
        assert len(hand) == 0
        # All 3 lands go to graveyard
        assert len(graveyard) == 3
        assert len(library) == 0

    def test_dig_more_than_library_size(self):
        """Dig more cards than library has — only reveals what's available."""
        p1 = _make_player(1)
        p2 = _make_player(2)
        library = p1.zone(ZoneType.LIBRARY)

        # Only 2 cards in library, but DigNum is 5
        library.add(_make_creature(130, "Small Bear", 1))
        library.add(_make_land(131, "Forest", 1))

        game = _make_game(p1, p2)
        engine = build_default_engine()
        source_card = Card(card_id=999, name="Overdig", owner_id=1)

        engine.execute(
            params={
                "api_type": "Dig",
                "DigNum$": "5",
                "ChangeNum$": "1",
                "ChangeValid$": "Card",
                "DestinationZone$": "Hand",
                "RestDestination$": "Graveyard",
            },
            game=game,
            controller=p1,
            card=source_card,
        )

        hand = p1.zone(ZoneType.HAND)
        graveyard = p1.zone(ZoneType.GRAVEYARD)

        # 1 picked to hand, 1 to graveyard
        assert len(hand) == 1
        assert len(graveyard) == 1
        assert len(library) == 0

    def test_dig_empty_library(self):
        """Dig with empty library — no crash, no cards moved."""
        p1 = _make_player(1)
        p2 = _make_player(2)

        game = _make_game(p1, p2)
        engine = build_default_engine()
        source_card = Card(card_id=999, name="Empty Dig", owner_id=1)

        # Should not crash
        engine.execute(
            params={
                "api_type": "Dig",
                "DigNum$": "3",
                "ChangeNum$": "1",
                "ChangeValid$": "Card",
                "DestinationZone$": "Hand",
                "RestDestination$": "Graveyard",
            },
            game=game,
            controller=p1,
            card=source_card,
        )

        assert len(p1.zone(ZoneType.HAND)) == 0

    def test_dig_pick_to_battlefield(self):
        """Dig for creature, put on battlefield (like Redcap Gutter-Dweller)."""
        p1 = _make_player(1)
        p2 = _make_player(2)
        library = p1.zone(ZoneType.LIBRARY)

        land = _make_land(140, "Swamp", 1)
        creature = _make_creature(141, "Goblin", 1)
        library.add(land)
        library.add(creature)  # top

        game = _make_game(p1, p2)
        engine = build_default_engine()
        source_card = Card(card_id=999, name="Recruiter", owner_id=1)

        engine.execute(
            params={
                "api_type": "Dig",
                "DigNum$": "2",
                "ChangeNum$": "1",
                "ChangeValid$": "Creature",
                "DestinationZone$": "Battlefield",
                "RestDestination$": "Graveyard",
            },
            game=game,
            controller=p1,
            card=source_card,
        )

        battlefield = p1.zone(ZoneType.BATTLEFIELD)
        graveyard = p1.zone(ZoneType.GRAVEYARD)

        assert creature in battlefield.cards
        assert land in graveyard.cards
