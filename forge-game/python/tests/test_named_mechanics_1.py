"""Tests for named mechanics: Landfall, Prowess, Raid (W2 Sprint 2)."""

from __future__ import annotations

from forge2p.card import Card
from forge2p.game import Game
from forge2p.phase import PhaseType
from forge2p.player import Player
from forge2p.rules import GameRules
from forge2p.zone import ZoneType

from .helpers import advance_to_phase, build_game, build_player


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def make_creature(card_id: int, name: str, owner_id: int, power: int, toughness: int,
                  mana_cost: str = "1", keywords: list[str] | None = None) -> Card:
    """Create a creature card with given stats."""
    card = Card(
        card_id=card_id,
        name=name,
        owner_id=owner_id,
        mana_cost=mana_cost,
        types=("Creature",),
        power=power,
        toughness=toughness,
    )
    if keywords:
        card.keywords = set(keywords)
    return card


def make_land(card_id: int, name: str, owner_id: int, mana_production: str = "G") -> Card:
    """Create a basic land card."""
    return Card(
        card_id=card_id,
        name=name,
        owner_id=owner_id,
        mana_cost="",
        types=("Land",),
        mana_production=mana_production,
    )


def setup_combat_game() -> Game:
    """Build a game and advance to DECLARE_ATTACKERS phase."""
    game = build_game()
    advance_to_phase(game, PhaseType.DECLARE_ATTACKERS)
    return game


# ===========================================================================
# Phase 1: attacked_this_turn tracking
# ===========================================================================

class TestAttackedThisTurn:
    """Tests for the attacked_this_turn flag on Game."""

    def test_initially_false_for_both_players(self):
        game = build_game()
        p1 = game.players[0]
        p2 = game.players[1]
        assert game.player_attacked_this_turn(p1.player_id) is False
        assert game.player_attacked_this_turn(p2.player_id) is False

    def test_true_after_declaring_attackers(self):
        game = build_game()
        p1 = game.players[0]
        # Put a creature on P1's battlefield
        creature = make_creature(900, "Attacker", p1.player_id, 2, 2)
        creature.controller_id = p1.player_id
        p1.zone(ZoneType.BATTLEFIELD).add(creature)
        creature.summoning_sick = False

        advance_to_phase(game, PhaseType.DECLARE_ATTACKERS)
        game.declare_attackers([creature.card_id])

        assert game.player_attacked_this_turn(p1.player_id) is True

    def test_does_not_affect_other_player(self):
        game = build_game()
        p1 = game.players[0]
        p2 = game.players[1]
        # Put a creature on P1's battlefield
        creature = make_creature(900, "Attacker", p1.player_id, 2, 2)
        creature.controller_id = p1.player_id
        p1.zone(ZoneType.BATTLEFIELD).add(creature)
        creature.summoning_sick = False

        advance_to_phase(game, PhaseType.DECLARE_ATTACKERS)
        game.declare_attackers([creature.card_id])

        assert game.player_attacked_this_turn(p1.player_id) is True
        assert game.player_attacked_this_turn(p2.player_id) is False

    def test_resets_at_end_of_turn(self):
        game = build_game()
        p1 = game.players[0]
        # Put a creature on P1's battlefield
        creature = make_creature(900, "Attacker", p1.player_id, 2, 2)
        creature.controller_id = p1.player_id
        p1.zone(ZoneType.BATTLEFIELD).add(creature)
        creature.summoning_sick = False

        advance_to_phase(game, PhaseType.DECLARE_ATTACKERS)
        game.declare_attackers([creature.card_id])
        assert game.player_attacked_this_turn(p1.player_id) is True

        # Advance to CLEANUP (end of turn) — flag should reset
        advance_to_phase(game, PhaseType.CLEANUP)
        # After cleanup, on the next turn start (UNTAP), flag is reset
        game.advance_phase()  # moves past CLEANUP into next turn's UNTAP
        assert game.player_attacked_this_turn(p1.player_id) is False
