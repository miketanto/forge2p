"""Tests for Dig/Surveil library search mechanics (W3 Sprint 4)."""

from __future__ import annotations

import pytest
import numpy as np

from forge2p.card import Card
from forge2p.card_script.ability_engine import (
    AbilityContext, PendingDig, PendingSurveil,
    build_default_engine, _finalize_dig, _finalize_surveil,
)
from forge2p.card_script.api_types import ApiType
from forge2p.player import Player
from forge2p.rules import GameRules
from forge2p.game import Game
from forge2p.zone import ZoneType
from forge2p.sequential_env import InteractionState, SequentialForge2PEnv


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


# ---------------------------------------------------------------------------
# Phase 2: Dig RL Integration tests
# ---------------------------------------------------------------------------


class TestDigInteractive:
    """Dig with interactive card selection (RL env integration)."""

    def test_dig_callback_stores_pending_dig(self):
        """When game has _dig_callback, handler stores PendingDig instead of auto-picking."""
        p1 = _make_player(1)
        p2 = _make_player(2)
        library = p1.zone(ZoneType.LIBRARY)

        creature = _make_creature(201, "Bear", 1)
        land = _make_land(202, "Plains", 1)
        library.add(creature)
        library.add(land)  # top

        game = _make_game(p1, p2)
        engine = build_default_engine()

        stored = []
        game._dig_callback = lambda pending: stored.append(pending)

        source_card = Card(card_id=999, name="Tutor", owner_id=1)
        engine.execute(
            params={
                "api_type": "Dig",
                "DigNum$": "2",
                "ChangeNum$": "1",
                "ChangeValid$": "Creature",
                "DestinationZone$": "Hand",
                "RestDestination$": "Graveyard",
            },
            game=game,
            controller=p1,
            card=source_card,
        )

        # Should have stored a PendingDig
        assert len(stored) == 1
        pending = stored[0]
        assert isinstance(pending, PendingDig)
        assert len(pending.revealed) == 2
        assert len(pending.valid_picks) == 1  # only the creature
        assert creature in pending.valid_picks
        assert pending.change_num == 1

        # Cards should NOT have moved yet (still in limbo)
        assert len(p1.zone(ZoneType.HAND)) == 0
        assert len(p1.zone(ZoneType.GRAVEYARD)) == 0

    def test_dig_no_callback_auto_picks(self):
        """Without _dig_callback, handler auto-picks as before."""
        p1 = _make_player(1)
        p2 = _make_player(2)
        library = p1.zone(ZoneType.LIBRARY)

        creature = _make_creature(211, "Bear", 1)
        library.add(creature)

        game = _make_game(p1, p2)
        # No _dig_callback set
        engine = build_default_engine()
        source_card = Card(card_id=999, name="Tutor", owner_id=1)

        engine.execute(
            params={
                "api_type": "Dig",
                "DigNum$": "1",
                "ChangeNum$": "1",
                "ChangeValid$": "Card",
                "DestinationZone$": "Hand",
                "RestDestination$": "Graveyard",
            },
            game=game,
            controller=p1,
            card=source_card,
        )

        # Should auto-pick: creature in hand
        assert creature in p1.zone(ZoneType.HAND).cards

    def test_finalize_dig_moves_cards(self):
        """_finalize_dig correctly moves picked and remaining cards."""
        p1 = _make_player(1)
        creature = _make_creature(220, "Bear", 1)
        land = _make_land(221, "Plains", 1)

        revealed = [land, creature]
        picked = [creature]

        _finalize_dig(p1, revealed, picked, "Hand", "Graveyard")

        assert creature in p1.zone(ZoneType.HAND).cards
        assert land in p1.zone(ZoneType.GRAVEYARD).cards

    def test_dig_action_mask(self):
        """In SELECT_DIG_CARD state, only valid revealed cards are masked."""
        p1 = _make_player(1)
        p2 = _make_player(2)

        creature = _make_creature(230, "Bear", 1)
        land = _make_land(231, "Plains", 1)
        instant = _make_instant(232, "Bolt", 1)

        pending = PendingDig(
            revealed=[land, creature, instant],
            valid_picks=[creature],  # only creature is valid
            change_num=1,
            dest_zone_str="Hand",
            rest_zone_str="Graveyard",
            controller=p1,
        )

        # Create a minimal game for the env
        # Add filler cards to library so game.start() doesn't fail
        for i in range(40):
            p1.zone(ZoneType.LIBRARY).add(
                Card(card_id=1000 + i, name=f"Filler{i}", owner_id=1, mana_cost="2")
            )
        for i in range(40):
            p2.zone(ZoneType.LIBRARY).add(
                Card(card_id=2000 + i, name=f"Filler{i}", owner_id=2, mana_cost="2")
            )

        game = Game(players=[p1, p2], rules=GameRules())
        env = SequentialForge2PEnv(game)
        env.reset()

        # Manually set the dig state
        env._pending_dig = pending
        env._interaction_state = InteractionState.SELECT_DIG_CARD
        env._update_mask()

        mask = env._valid_mask

        # Slot 0 = land (not valid) → masked out
        assert not mask[0]
        # Slot 1 = creature (valid) → masked in
        assert mask[1]
        # Slot 2 = instant (not valid) → masked out
        assert not mask[2]
        # Confirm should be available (no picks yet but can confirm with 0 picks if no valid remain? No - creature is valid)
        # Actually confirm is available only if picked or no valid remaining
        # We have 1 valid pick remaining and 0 picked, so confirm NOT available
        assert not mask[SequentialForge2PEnv.OFFSET_CONFIRM]
        # Pass should NOT be available
        assert not mask[SequentialForge2PEnv.OFFSET_PASS]

    def test_dig_select_card_moves_to_hand(self):
        """Selecting a dig card in RL env moves it to the destination zone."""
        p1 = _make_player(1)
        p2 = _make_player(2)

        creature = _make_creature(240, "Bear", 1)
        land = _make_land(241, "Plains", 1)

        pending = PendingDig(
            revealed=[land, creature],
            valid_picks=[creature],
            change_num=1,
            dest_zone_str="Hand",
            rest_zone_str="Graveyard",
            controller=p1,
        )

        for i in range(40):
            p1.zone(ZoneType.LIBRARY).add(
                Card(card_id=1000 + i, name=f"Filler{i}", owner_id=1, mana_cost="2")
            )
        for i in range(40):
            p2.zone(ZoneType.LIBRARY).add(
                Card(card_id=2000 + i, name=f"Filler{i}", owner_id=2, mana_cost="2")
            )

        game = Game(players=[p1, p2], rules=GameRules())
        env = SequentialForge2PEnv(game)
        env.reset()

        env._pending_dig = pending
        env._interaction_state = InteractionState.SELECT_DIG_CARD
        env._update_mask()

        # Select slot 1 (creature)
        env.step(1)  # hand slot 1

        # Creature should be in hand, land in graveyard
        assert creature in p1.zone(ZoneType.HAND).cards
        assert land in p1.zone(ZoneType.GRAVEYARD).cards
        # Dig state should be cleared
        assert env._pending_dig is None
        assert env._interaction_state == InteractionState.NEUTRAL


# ---------------------------------------------------------------------------
# Phase 4: Surveil handler tests
# ---------------------------------------------------------------------------


class TestSurveilBasic:
    """Surveil: look at top N, choose which to mill, rest stay on top."""

    def test_surveil_2_auto_keeps_all(self):
        """Surveil 2 in non-interactive mode: auto-keep all on top."""
        p1 = _make_player(1)
        p2 = _make_player(2)
        library = p1.zone(ZoneType.LIBRARY)

        card_a = _make_creature(301, "Bear A", 1)
        card_b = _make_land(302, "Plains B", 1)
        library.add(card_a)  # bottom
        library.add(card_b)  # top

        game = _make_game(p1, p2)
        engine = build_default_engine()
        source = Card(card_id=999, name="Surveiler", owner_id=1)

        engine.execute(
            params={"api_type": "Surveil", "SurveilNum$": "2"},
            game=game, controller=p1, card=source,
        )

        # Both cards should still be in library (auto-keep)
        assert len(library) == 2
        assert len(p1.zone(ZoneType.GRAVEYARD)) == 0

    def test_surveil_more_than_library(self):
        """Surveil more than library size — only reveals what's available."""
        p1 = _make_player(1)
        p2 = _make_player(2)
        library = p1.zone(ZoneType.LIBRARY)

        card = _make_creature(310, "Lone Bear", 1)
        library.add(card)

        game = _make_game(p1, p2)
        engine = build_default_engine()
        source = Card(card_id=999, name="Big Surveil", owner_id=1)

        engine.execute(
            params={"api_type": "Surveil", "SurveilNum$": "5"},
            game=game, controller=p1, card=source,
        )

        assert len(library) == 1  # card stays on top
        assert card in library.cards

    def test_surveil_empty_library(self):
        """Surveil with empty library — no crash."""
        p1 = _make_player(1)
        p2 = _make_player(2)

        game = _make_game(p1, p2)
        engine = build_default_engine()
        source = Card(card_id=999, name="Empty Surveil", owner_id=1)

        engine.execute(
            params={"api_type": "Surveil", "SurveilNum$": "2"},
            game=game, controller=p1, card=source,
        )
        assert len(p1.zone(ZoneType.LIBRARY)) == 0


class TestSurveilInteractive:
    """Surveil with interactive selection (RL env)."""

    def test_surveil_callback_stores_pending(self):
        """When _surveil_callback is set, handler stores PendingSurveil."""
        p1 = _make_player(1)
        p2 = _make_player(2)
        library = p1.zone(ZoneType.LIBRARY)

        card_a = _make_creature(320, "Bear", 1)
        card_b = _make_land(321, "Plains", 1)
        library.add(card_a)
        library.add(card_b)  # top

        game = _make_game(p1, p2)
        stored = []
        game._surveil_callback = lambda pending: stored.append(pending)

        engine = build_default_engine()
        source = Card(card_id=999, name="Surveiler", owner_id=1)

        engine.execute(
            params={"api_type": "Surveil", "SurveilNum$": "2"},
            game=game, controller=p1, card=source,
        )

        assert len(stored) == 1
        pending = stored[0]
        assert isinstance(pending, PendingSurveil)
        assert len(pending.revealed) == 2
        assert pending.to_graveyard == []

    def test_finalize_surveil_mills_selected(self):
        """_finalize_surveil puts selected cards in graveyard, rest on top."""
        p1 = _make_player(1)
        library = p1.zone(ZoneType.LIBRARY)

        card_a = _make_creature(330, "Bear", 1)
        card_b = _make_land(331, "Plains", 1)
        card_c = _make_instant(332, "Bolt", 1)

        # Simulate: 3 cards revealed, player mills card_a and card_c
        revealed = [card_c, card_b, card_a]  # order from top
        to_graveyard = [card_a, card_c]

        _finalize_surveil(p1, revealed, to_graveyard)

        graveyard = p1.zone(ZoneType.GRAVEYARD)
        assert card_a in graveyard.cards
        assert card_c in graveyard.cards
        # card_b stays on top of library
        assert card_b in library.cards
        assert len(library) == 1


# ---------------------------------------------------------------------------
# Phase 5: DigUntil + Play tests
# ---------------------------------------------------------------------------


class TestDigUntil:
    """DigUntil: reveal cards until a condition is met."""

    def test_dig_until_land(self):
        """Reveal cards until a land is found; non-lands → graveyard, land → hand."""
        p1 = _make_player(1)
        p2 = _make_player(2)
        library = p1.zone(ZoneType.LIBRARY)

        # Bottom to top: land, creature3, creature2, creature1
        land = _make_land(401, "Forest", 1)
        c1 = _make_creature(402, "Bear1", 1)
        c2 = _make_creature(403, "Bear2", 1)
        c3 = _make_creature(404, "Bear3", 1)
        library.add(land)    # bottom — this is the land we'll find
        library.add(c3)
        library.add(c2)
        library.add(c1)      # top — revealed first

        game = _make_game(p1, p2)
        engine = build_default_engine()
        source = Card(card_id=999, name="Mill Until", owner_id=1)

        engine.execute(
            params={
                "api_type": "DigUntil",
                "Valid$": "Land",
                "RevealedDestination$": "Graveyard",
                "FoundDestination$": "Hand",
            },
            game=game, controller=p1, card=source,
        )

        hand = p1.zone(ZoneType.HAND)
        graveyard = p1.zone(ZoneType.GRAVEYARD)

        # Land found → hand
        assert land in hand.cards
        # 3 creatures → graveyard
        assert c1 in graveyard.cards
        assert c2 in graveyard.cards
        assert c3 in graveyard.cards
        # Library empty
        assert len(library) == 0

    def test_dig_until_not_found(self):
        """DigUntil with no matching card — all go to RevealedDestination."""
        p1 = _make_player(1)
        p2 = _make_player(2)
        library = p1.zone(ZoneType.LIBRARY)

        # No lands in library
        for i in range(3):
            library.add(_make_creature(410 + i, f"Bear{i}", 1))

        game = _make_game(p1, p2)
        engine = build_default_engine()
        source = Card(card_id=999, name="Failed DigUntil", owner_id=1)

        engine.execute(
            params={
                "api_type": "DigUntil",
                "Valid$": "Land",
                "RevealedDestination$": "Graveyard",
                "FoundDestination$": "Hand",
            },
            game=game, controller=p1, card=source,
        )

        assert len(p1.zone(ZoneType.HAND)) == 0
        assert len(p1.zone(ZoneType.GRAVEYARD)) == 3
        assert len(library) == 0

    def test_dig_until_empty_library(self):
        """DigUntil with empty library — no crash."""
        p1 = _make_player(1)
        p2 = _make_player(2)

        game = _make_game(p1, p2)
        engine = build_default_engine()
        source = Card(card_id=999, name="Empty DigUntil", owner_id=1)

        engine.execute(
            params={
                "api_type": "DigUntil",
                "Valid$": "Land",
                "RevealedDestination$": "Graveyard",
                "FoundDestination$": "Hand",
            },
            game=game, controller=p1, card=source,
        )
        assert len(p1.zone(ZoneType.HAND)) == 0

    def test_dig_until_first_card_matches(self):
        """DigUntil where the very first card matches — no cards go to graveyard."""
        p1 = _make_player(1)
        p2 = _make_player(2)
        library = p1.zone(ZoneType.LIBRARY)

        land = _make_land(420, "Mountain", 1)
        library.add(land)  # top

        game = _make_game(p1, p2)
        engine = build_default_engine()
        source = Card(card_id=999, name="Lucky DigUntil", owner_id=1)

        engine.execute(
            params={
                "api_type": "DigUntil",
                "Valid$": "Land",
                "RevealedDestination$": "Graveyard",
                "FoundDestination$": "Hand",
            },
            game=game, controller=p1, card=source,
        )

        assert land in p1.zone(ZoneType.HAND).cards
        assert len(p1.zone(ZoneType.GRAVEYARD)) == 0


class TestPlay:
    """Play: cast a card from a non-hand zone."""

    def test_play_from_exile_free(self):
        """Play a card from exile without paying mana cost."""
        p1 = _make_player(1)
        p2 = _make_player(2)
        exile = p1.zone(ZoneType.EXILE)

        creature = _make_creature(430, "Exiled Bear", 1)
        exile.add(creature)

        game = _make_game(p1, p2)
        engine = build_default_engine()
        source = Card(card_id=999, name="Etali", owner_id=1)

        engine.execute(
            params={
                "api_type": "Play",
                "Origin$": "Exile",
                "ValidCards$": "Card",
                "WithoutManaCost$": "True",
            },
            game=game, controller=p1, card=source,
        )

        # Creature should be on battlefield (cast for free)
        battlefield = p1.zone(ZoneType.BATTLEFIELD)
        assert creature in battlefield.cards
        assert creature not in exile.cards

    def test_play_from_exile_no_valid_cards(self):
        """Play from exile with no matching cards — nothing happens."""
        p1 = _make_player(1)
        p2 = _make_player(2)
        exile = p1.zone(ZoneType.EXILE)

        land = _make_land(440, "Forest", 1)
        exile.add(land)

        game = _make_game(p1, p2)
        engine = build_default_engine()
        source = Card(card_id=999, name="Etali", owner_id=1)

        engine.execute(
            params={
                "api_type": "Play",
                "Origin$": "Exile",
                "ValidCards$": "Creature",
                "WithoutManaCost$": "True",
            },
            game=game, controller=p1, card=source,
        )

        # Land doesn't match Creature filter — stays in exile
        assert land in exile.cards
        assert len(p1.zone(ZoneType.BATTLEFIELD)) == 0

    def test_play_from_graveyard(self):
        """Play a card from graveyard for free."""
        p1 = _make_player(1)
        p2 = _make_player(2)
        graveyard = p1.zone(ZoneType.GRAVEYARD)

        creature = _make_creature(450, "Graveyard Bear", 1)
        graveyard.add(creature)

        game = _make_game(p1, p2)
        engine = build_default_engine()
        source = Card(card_id=999, name="Reanimate", owner_id=1)

        engine.execute(
            params={
                "api_type": "Play",
                "Origin$": "Graveyard",
                "ValidCards$": "Creature",
                "WithoutManaCost$": "True",
            },
            game=game, controller=p1, card=source,
        )

        battlefield = p1.zone(ZoneType.BATTLEFIELD)
        assert creature in battlefield.cards
        assert creature not in graveyard.cards


# ---------------------------------------------------------------------------
# Phase 6: PeekAndReveal + TwoPiles tests
# ---------------------------------------------------------------------------


class TestPeekAndReveal:
    """PeekAndReveal: look at top N cards, optionally reveal matching ones."""

    def test_peek_3_cards(self):
        """Peek at top 3 cards — cards stay in library."""
        p1 = _make_player(1)
        p2 = _make_player(2)
        library = p1.zone(ZoneType.LIBRARY)

        cards = []
        for i in range(5):
            c = _make_creature(501 + i, f"Card{i}", 1)
            library.add(c)
            cards.append(c)

        game = _make_game(p1, p2)
        engine = build_default_engine()
        source = Card(card_id=999, name="Peeker", owner_id=1)

        engine.execute(
            params={
                "api_type": "PeekAndReveal",
                "PeekAmount$": "3",
            },
            game=game, controller=p1, card=source,
        )

        # All cards should still be in library (peek doesn't move cards)
        assert len(library) == 5

    def test_peek_more_than_library(self):
        """Peek more than library size — no crash."""
        p1 = _make_player(1)
        p2 = _make_player(2)
        library = p1.zone(ZoneType.LIBRARY)
        library.add(_make_creature(510, "Lone Bear", 1))

        game = _make_game(p1, p2)
        engine = build_default_engine()
        source = Card(card_id=999, name="Big Peek", owner_id=1)

        engine.execute(
            params={"api_type": "PeekAndReveal", "PeekAmount$": "10"},
            game=game, controller=p1, card=source,
        )
        assert len(library) == 1

    def test_peek_empty_library(self):
        """Peek with empty library — no crash."""
        p1 = _make_player(1)
        p2 = _make_player(2)

        game = _make_game(p1, p2)
        engine = build_default_engine()
        source = Card(card_id=999, name="Empty Peek", owner_id=1)

        engine.execute(
            params={"api_type": "PeekAndReveal", "PeekAmount$": "3"},
            game=game, controller=p1, card=source,
        )
        assert len(p1.zone(ZoneType.LIBRARY)) == 0


class TestTwoPiles:
    """TwoPiles: Fact or Fiction-style pile splitting."""

    def test_two_piles_5_cards(self):
        """Reveal 5 cards, auto-split into 2 piles, player picks bigger pile."""
        p1 = _make_player(1)
        p2 = _make_player(2)
        library = p1.zone(ZoneType.LIBRARY)

        cards = []
        for i in range(5):
            c = _make_creature(520 + i, f"FoF{i}", 1)
            library.add(c)
            cards.append(c)

        game = _make_game(p1, p2)
        engine = build_default_engine()
        source = Card(card_id=999, name="Fact or Fiction", owner_id=1)

        engine.execute(
            params={
                "api_type": "TwoPiles",
                "DigNum$": "5",
                "DestinationZone1$": "Hand",
                "DestinationZone2$": "Graveyard",
            },
            game=game, controller=p1, card=source,
        )

        hand = p1.zone(ZoneType.HAND)
        graveyard = p1.zone(ZoneType.GRAVEYARD)

        # All 5 cards should be distributed: some in hand, some in graveyard
        total = len(hand) + len(graveyard)
        assert total == 5
        assert len(library) == 0

    def test_two_piles_empty_library(self):
        """TwoPiles with empty library — no crash."""
        p1 = _make_player(1)
        p2 = _make_player(2)

        game = _make_game(p1, p2)
        engine = build_default_engine()
        source = Card(card_id=999, name="Empty FoF", owner_id=1)

        engine.execute(
            params={
                "api_type": "TwoPiles",
                "DigNum$": "5",
                "DestinationZone1$": "Hand",
                "DestinationZone2$": "Graveyard",
            },
            game=game, controller=p1, card=source,
        )
        assert len(p1.zone(ZoneType.HAND)) == 0


class TestForgeCardPatterns:
    """Test with parameter patterns from actual Forge card scripts."""

    def test_squad_rallier_pattern(self):
        """Squad Rallier: Dig 4, pick 1 creature → hand, rest → library bottom.
        Uses DestinationZone2$ and LibraryPosition$ -1 from real Forge script.
        """
        p1 = _make_player(1)
        p2 = _make_player(2)
        library = p1.zone(ZoneType.LIBRARY)
        # Stack: top→ Creature, NonCreature, Creature, NonCreature (4 cards)
        c1 = Card(card_id=101, name="Bear", owner_id=1, types=["Creature"], power=2, toughness=2)
        c2 = Card(card_id=102, name="Bolt", owner_id=1, types=["Instant"])
        c3 = Card(card_id=103, name="Elf", owner_id=1, types=["Creature"], power=1, toughness=1)
        c4 = Card(card_id=104, name="Shock", owner_id=1, types=["Instant"])
        for c in [c4, c3, c2, c1]:  # add in reverse so c1 is on top
            library.add(c)

        game = _make_game(p1, p2)
        engine = build_default_engine()
        source = Card(card_id=999, name="Squad Rallier", owner_id=1)

        engine.execute(
            params={
                "api_type": "Dig",
                "DigNum$": "4",
                "ChangeNum$": "1",
                "ChangeValid$": "Creature",
                "DestinationZone$": "Hand",
                "DestinationZone2$": "Library",
                "LibraryPosition$": "-1",
            },
            game=game, controller=p1, card=source,
        )

        hand = p1.zone(ZoneType.HAND)
        assert len(hand) == 1
        assert hand.cards[0].is_creature()
        # Rest should be at bottom of library (position 0)
        assert len(library) == 3

    def test_gutless_plunderer_pattern(self):
        """Gutless Plunderer: Dig 3, pick 1 card → top of library, rest → graveyard.
        Uses DestinationZone2$ Graveyard and DestinationZone$ Library.
        """
        p1 = _make_player(1)
        p2 = _make_player(2)
        library = p1.zone(ZoneType.LIBRARY)
        c1 = Card(card_id=101, name="Alpha", owner_id=1, types=["Creature"], power=1, toughness=1)
        c2 = Card(card_id=102, name="Beta", owner_id=1, types=["Instant"])
        c3 = Card(card_id=103, name="Gamma", owner_id=1, types=["Sorcery"])
        for c in [c3, c2, c1]:
            library.add(c)

        game = _make_game(p1, p2)
        engine = build_default_engine()
        source = Card(card_id=999, name="Gutless Plunderer", owner_id=1)

        engine.execute(
            params={
                "api_type": "Dig",
                "DigNum$": "3",
                "ChangeNum$": "1",
                "ChangeValid$": "Card",
                "DestinationZone$": "Library",
                "DestinationZone2$": "Graveyard",
            },
            game=game, controller=p1, card=source,
        )

        graveyard = p1.zone(ZoneType.GRAVEYARD)
        # 1 card picked → library, 2 rest → graveyard
        assert len(library) == 1
        assert len(graveyard) == 2

    def test_cephalid_inkmage_surveil_amount(self):
        """Cephalid Inkmage: DB$ Surveil | Amount$ 3.
        Uses Amount$ instead of SurveilNum$ — tests compatibility.
        """
        p1 = _make_player(1)
        p2 = _make_player(2)
        library = p1.zone(ZoneType.LIBRARY)
        c1 = Card(card_id=101, name="Card A", owner_id=1, types=["Creature"], power=1, toughness=1)
        c2 = Card(card_id=102, name="Card B", owner_id=1, types=["Instant"])
        c3 = Card(card_id=103, name="Card C", owner_id=1, types=["Sorcery"])
        for c in [c3, c2, c1]:
            library.add(c)

        game = _make_game(p1, p2)
        engine = build_default_engine()
        source = Card(card_id=999, name="Cephalid Inkmage", owner_id=1)

        engine.execute(
            params={
                "api_type": "Surveil",
                "Amount$": "3",
            },
            game=game, controller=p1, card=source,
        )

        # Auto-mode surveil keeps all on top
        assert len(library) == 3
        assert len(p1.zone(ZoneType.GRAVEYARD)) == 0

    def test_multiple_digs_no_interference(self):
        """Two consecutive Dig effects should not interfere with each other."""
        p1 = _make_player(1)
        p2 = _make_player(2)
        library = p1.zone(ZoneType.LIBRARY)
        for i in range(10):
            c = Card(card_id=100 + i, name=f"Card {i}", owner_id=1,
                     types=["Creature"], power=1, toughness=1)
            library.add(c)

        game = _make_game(p1, p2)
        engine = build_default_engine()
        source = Card(card_id=999, name="Double Dig", owner_id=1)

        # First dig: 3 cards, pick 1 creature → hand
        engine.execute(
            params={
                "api_type": "Dig",
                "DigNum$": "3",
                "ChangeNum$": "1",
                "ChangeValid$": "Creature",
                "DestinationZone$": "Hand",
                "RestDestination$": "Graveyard",
            },
            game=game, controller=p1, card=source,
        )

        assert len(p1.zone(ZoneType.HAND)) == 1
        assert len(p1.zone(ZoneType.GRAVEYARD)) == 2
        assert len(library) == 7

        # Second dig: 3 more cards, pick 1 creature → hand
        engine.execute(
            params={
                "api_type": "Dig",
                "DigNum$": "3",
                "ChangeNum$": "1",
                "ChangeValid$": "Creature",
                "DestinationZone$": "Hand",
                "RestDestination$": "Graveyard",
            },
            game=game, controller=p1, card=source,
        )

        assert len(p1.zone(ZoneType.HAND)) == 2
        assert len(p1.zone(ZoneType.GRAVEYARD)) == 4
        assert len(library) == 4

    def test_dig_then_surveil_combo(self):
        """Dig followed by Surveil — both should work correctly in sequence."""
        p1 = _make_player(1)
        p2 = _make_player(2)
        library = p1.zone(ZoneType.LIBRARY)
        for i in range(8):
            c = Card(card_id=100 + i, name=f"Card {i}", owner_id=1,
                     types=["Creature"], power=1, toughness=1)
            library.add(c)

        game = _make_game(p1, p2)
        engine = build_default_engine()
        source = Card(card_id=999, name="Combo Card", owner_id=1)

        # Dig 3, pick 1 → hand
        engine.execute(
            params={
                "api_type": "Dig",
                "DigNum$": "3",
                "ChangeNum$": "1",
                "ChangeValid$": "Creature",
                "DestinationZone$": "Hand",
                "RestDestination$": "Graveyard",
            },
            game=game, controller=p1, card=source,
        )

        assert len(p1.zone(ZoneType.HAND)) == 1
        assert len(library) == 5

        # Surveil 2 (auto-mode keeps all on top)
        engine.execute(
            params={
                "api_type": "Surveil",
                "SurveilNum$": "2",
            },
            game=game, controller=p1, card=source,
        )

        # Surveil auto-keeps → library still 5
        assert len(library) == 5
        assert len(p1.zone(ZoneType.HAND)) == 1
