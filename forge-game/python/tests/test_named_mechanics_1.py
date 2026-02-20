"""Tests for named mechanics: Landfall, Prowess, Raid (W2 Sprint 2)."""

from __future__ import annotations

from forge2p.card import Card, TemporaryEffect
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


# ===========================================================================
# Phase 2: Landfall
# ===========================================================================

def _place_on_battlefield(game: Game, card: Card, player: Player) -> None:
    """Put a card directly onto a player's battlefield and register triggers."""
    card.controller_id = player.player_id
    battlefield = player.zone(ZoneType.BATTLEFIELD)
    game.action.change_zone(card, battlefield, cause="test-setup")


class TestLandfall:
    """Tests for the Landfall triggered ability."""

    def test_scythe_leopard_gets_buff_on_land_play(self):
        """Play a land → Scythe Leopard gets +1/+1 until end of turn."""
        game = build_game()
        p1 = game.players[0]

        # Put Scythe Leopard on battlefield
        leopard = make_creature(800, "Scythe Leopard", p1.player_id, 1, 1, mana_cost="G")
        _place_on_battlefield(game, leopard, p1)
        leopard.summoning_sick = False

        assert leopard.power == 1
        assert leopard.toughness == 1

        # Advance to main phase and play a land
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        forest = make_land(801, "Forest", p1.player_id, "G")
        p1.zone(ZoneType.HAND).add(forest)
        game.action.play_land(forest, p1)

        # Leopard should now be 2/2
        effective_power = leopard.power + sum(e.power_mod for e in leopard.temporary_effects)
        effective_toughness = leopard.toughness + sum(e.toughness_mod for e in leopard.temporary_effects)
        assert effective_power == 2
        assert effective_toughness == 2

    def test_scythe_leopard_bonus_is_temporary(self):
        """Landfall bonus goes away at end of turn."""
        game = build_game()
        p1 = game.players[0]

        leopard = make_creature(800, "Scythe Leopard", p1.player_id, 1, 1, mana_cost="G")
        _place_on_battlefield(game, leopard, p1)
        leopard.summoning_sick = False

        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        forest = make_land(801, "Forest", p1.player_id, "G")
        p1.zone(ZoneType.HAND).add(forest)
        game.action.play_land(forest, p1)

        # Verify buff is there
        assert len(leopard.temporary_effects) == 1

        # Advance to cleanup → temporary effects removed
        advance_to_phase(game, PhaseType.CLEANUP)
        assert len(leopard.temporary_effects) == 0
        assert leopard.power == 1
        assert leopard.toughness == 1

    def test_opponent_land_does_not_trigger_your_landfall(self):
        """Opponent playing a land does NOT trigger your Landfall."""
        game = build_game()
        p1 = game.players[0]
        p2 = game.players[1]

        leopard = make_creature(800, "Scythe Leopard", p1.player_id, 1, 1, mana_cost="G")
        _place_on_battlefield(game, leopard, p1)
        leopard.summoning_sick = False

        # Simulate opponent playing a land by moving it to their battlefield
        opp_forest = make_land(802, "Forest", p2.player_id, "G")
        opp_forest.controller_id = p2.player_id
        p2.zone(ZoneType.HAND).add(opp_forest)
        # Advance to main phase — P1 is active
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        # Manually move opponent's land to battlefield (simulating their play)
        game.action.change_zone(opp_forest, p2.zone(ZoneType.BATTLEFIELD), cause="play-land")

        # Leopard should still be 1/1 — no landfall trigger
        effective_power = leopard.power + sum(e.power_mod for e in leopard.temporary_effects)
        assert effective_power == 1


class TestTerritorialScythecat:
    """Tests for Territorial Scythecat — Landfall +1/+1."""

    def test_scythecat_gets_buff_on_land_play(self):
        """Play a land → Territorial Scythecat gets +1/+1 (becomes 3/3)."""
        game = build_game()
        p1 = game.players[0]

        cat = make_creature(810, "Territorial Scythecat", p1.player_id, 2, 2, mana_cost="1G")
        _place_on_battlefield(game, cat, p1)
        cat.summoning_sick = False

        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        forest = make_land(811, "Forest", p1.player_id, "G")
        p1.zone(ZoneType.HAND).add(forest)
        game.action.play_land(forest, p1)

        effective_power = cat.power + sum(e.power_mod for e in cat.temporary_effects)
        effective_toughness = cat.toughness + sum(e.toughness_mod for e in cat.temporary_effects)
        assert effective_power == 3
        assert effective_toughness == 3

    def test_scythecat_bonus_is_temporary(self):
        """Landfall bonus goes away at end of turn."""
        game = build_game()
        p1 = game.players[0]

        cat = make_creature(810, "Territorial Scythecat", p1.player_id, 2, 2, mana_cost="1G")
        _place_on_battlefield(game, cat, p1)
        cat.summoning_sick = False

        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        forest = make_land(811, "Forest", p1.player_id, "G")
        p1.zone(ZoneType.HAND).add(forest)
        game.action.play_land(forest, p1)

        assert len(cat.temporary_effects) == 1

        advance_to_phase(game, PhaseType.CLEANUP)
        assert len(cat.temporary_effects) == 0
        assert cat.power == 2
        assert cat.toughness == 2
