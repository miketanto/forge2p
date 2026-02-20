"""Tests for combat keywords: Flying, Reach, First Strike, Double Strike,
Trample, Vigilance, Menace, Defender, Deathtouch.

Owned by W1 — do not modify in other worker branches.
"""

from __future__ import annotations

import pytest

from forge2p.card import Card
from forge2p.combat import CombatState
from forge2p.player import Player
from forge2p.zone import ZoneType


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_creature(
    card_id: int,
    name: str,
    owner_id: int,
    power: int,
    toughness: int,
    keywords: set[str] | None = None,
) -> Card:
    card = Card(
        card_id=card_id,
        name=name,
        owner_id=owner_id,
        types=("Creature",),
        power=power,
        toughness=toughness,
        keywords=keywords or set(),
    )
    card.controller_id = owner_id
    card.summoning_sick = False
    return card


def _place_on_battlefield(player: Player, card: Card) -> None:
    bf = player.zone(ZoneType.BATTLEFIELD)
    bf.add(card)


# ===========================================================================
# Phase 0 — Keywords Infrastructure
# ===========================================================================


class TestKeywordsInfrastructure:
    """Card.keywords field and helper methods."""

    def test_card_starts_with_no_keywords(self):
        card = Card(card_id=1, name="Bear", owner_id=1, types=("Creature",), power=2, toughness=2)
        assert card.keywords == set()

    def test_card_created_with_keywords(self):
        card = Card(
            card_id=1, name="Eagle", owner_id=1,
            types=("Creature",), power=1, toughness=1,
            keywords={"FLYING"},
        )
        assert "FLYING" in card.keywords

    def test_has_keyword(self):
        card = _make_creature(1, "Flyer", 1, 2, 2, {"FLYING"})
        assert card.has_keyword("FLYING") is True
        assert card.has_keyword("TRAMPLE") is False

    def test_has_keyword_case_insensitive(self):
        card = _make_creature(1, "Flyer", 1, 2, 2, {"FLYING"})
        assert card.has_keyword("flying") is True
        assert card.has_keyword("Flying") is True

    def test_add_keyword(self):
        card = _make_creature(1, "Bear", 1, 2, 2)
        card.add_keyword("TRAMPLE")
        assert card.has_keyword("TRAMPLE") is True

    def test_add_keyword_normalises_to_upper(self):
        card = _make_creature(1, "Bear", 1, 2, 2)
        card.add_keyword("trample")
        assert "TRAMPLE" in card.keywords

    def test_remove_keyword(self):
        card = _make_creature(1, "Flyer", 1, 2, 2, {"FLYING"})
        card.remove_keyword("FLYING")
        assert card.has_keyword("FLYING") is False

    def test_remove_keyword_case_insensitive(self):
        card = _make_creature(1, "Flyer", 1, 2, 2, {"FLYING"})
        card.remove_keyword("flying")
        assert card.has_keyword("FLYING") is False

    def test_keywords_in_export(self):
        card = _make_creature(1, "Flyer", 1, 2, 2, {"FLYING"})
        view = card.export_public_view()
        assert "keywords" in view
        assert "FLYING" in view["keywords"]
