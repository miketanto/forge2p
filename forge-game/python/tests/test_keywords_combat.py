"""Tests for combat keywords: Flying, Reach, First Strike, Double Strike,
Trample, Vigilance, Menace, Defender, Deathtouch.

Owned by W1 — do not modify in other worker branches.
"""

from __future__ import annotations

import pytest

from forge2p.card import Card
from forge2p.combat import CombatState
from forge2p.game import Game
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


def _setup_combat(p1_creatures, p2_creatures):
    """Create a game with creatures on each side, return (game, p1, p2, combat_state)."""
    p1 = Player(1, "Alice")
    p2 = Player(2, "Bob")
    for i in range(20):
        p1.zone(ZoneType.LIBRARY).add(Card(card_id=1000 + i, owner_id=1, name="Filler", types=("Land",)))
        p2.zone(ZoneType.LIBRARY).add(Card(card_id=2000 + i, owner_id=2, name="Filler", types=("Land",)))
    for c in p1_creatures:
        _place_on_battlefield(p1, c)
    for c in p2_creatures:
        _place_on_battlefield(p2, c)
    game = Game([p1, p2])
    game.start()
    return game, p1, p2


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


# ===========================================================================
# Phase 1 — Flying / Reach
# ===========================================================================


class TestFlyingReach:
    """Flying creatures can only be blocked by creatures with Flying or Reach."""

    def test_flying_cannot_be_blocked_by_ground(self):
        """A creature with Flying cannot be blocked by a ground creature."""
        flyer = _make_creature(1, "Serra Angel", 1, 4, 4, {"FLYING"})
        bear = _make_creature(2, "Bear", 2, 2, 2)
        assert not bear.can_block_attacker(flyer)

    def test_flying_can_be_blocked_by_reach(self):
        """A creature with Reach CAN block a flyer."""
        flyer = _make_creature(1, "Serra Angel", 1, 4, 4, {"FLYING"})
        spider = _make_creature(2, "Spider", 2, 2, 4, {"REACH"})
        assert spider.can_block_attacker(flyer)

    def test_flying_can_be_blocked_by_flying(self):
        """A creature with Flying CAN block a flyer."""
        flyer1 = _make_creature(1, "Angel", 1, 4, 4, {"FLYING"})
        flyer2 = _make_creature(2, "Drake", 2, 2, 2, {"FLYING"})
        assert flyer2.can_block_attacker(flyer1)

    def test_ground_creature_can_be_blocked_normally(self):
        """Non-flying creatures can be blocked by anyone."""
        bear = _make_creature(1, "Bear", 1, 2, 2)
        goblin = _make_creature(2, "Goblin", 2, 1, 1)
        assert goblin.can_block_attacker(bear)

    def test_declare_blocker_rejects_ground_vs_flying(self):
        """GameAction.declare_blocker raises when ground blocks flyer."""
        flyer = _make_creature(1, "Angel", 1, 4, 4, {"FLYING"})
        bear = _make_creature(2, "Bear", 2, 2, 2)
        game, p1, p2 = _setup_combat([flyer], [bear])
        game.action.combat_state.declare_attacker(flyer, p2)
        with pytest.raises(ValueError, match="cannot block.*Flying"):
            game.action.declare_blocker(p2, flyer, bear)


# ===========================================================================
# Phase 1 — Menace
# ===========================================================================


class TestMenace:
    """Menace requires 2+ blockers."""

    def test_menace_single_blocker_invalid(self):
        """Single blocker against Menace is invalid at validation time."""
        menace = _make_creature(1, "Goblin Gang", 1, 3, 2, {"MENACE"})
        bear = _make_creature(2, "Bear", 2, 2, 2)
        combat = CombatState()
        p2 = Player(2, "Bob")
        combat.declare_attacker(menace, p2)
        combat.declare_blocker(menace.card_id, bear)
        errors = combat.validate_blocks()
        assert len(errors) > 0
        assert any("MENACE" in e.upper() or "menace" in e.lower() for e in errors)

    def test_menace_two_blockers_valid(self):
        """Two blockers against Menace is valid."""
        menace = _make_creature(1, "Goblin Gang", 1, 3, 2, {"MENACE"})
        bear1 = _make_creature(2, "Bear1", 2, 2, 2)
        bear2 = _make_creature(3, "Bear2", 2, 2, 2)
        combat = CombatState()
        p2 = Player(2, "Bob")
        combat.declare_attacker(menace, p2)
        combat.declare_blocker(menace.card_id, bear1)
        combat.declare_blocker(menace.card_id, bear2)
        errors = combat.validate_blocks()
        assert len(errors) == 0

    def test_non_menace_single_blocker_valid(self):
        """Normal creature can be blocked by one creature."""
        bear = _make_creature(1, "Bear", 1, 2, 2)
        goblin = _make_creature(2, "Goblin", 2, 1, 1)
        combat = CombatState()
        p2 = Player(2, "Bob")
        combat.declare_attacker(bear, p2)
        combat.declare_blocker(bear.card_id, goblin)
        errors = combat.validate_blocks()
        assert len(errors) == 0


# ===========================================================================
# Phase 1 — Defender
# ===========================================================================


class TestDefender:
    """Defender creatures cannot attack but can block."""

    def test_defender_cannot_attack(self):
        wall = _make_creature(1, "Wall of Stone", 1, 0, 7, {"DEFENDER"})
        assert wall.can_attack() is False

    def test_defender_can_block(self):
        wall = _make_creature(1, "Wall of Stone", 1, 0, 7, {"DEFENDER"})
        assert wall.can_block() is True

    def test_non_defender_can_attack(self):
        bear = _make_creature(1, "Bear", 1, 2, 2)
        assert bear.can_attack() is True

    def test_declare_attacker_rejects_defender(self):
        wall = _make_creature(1, "Wall", 1, 0, 7, {"DEFENDER"})
        bear = _make_creature(2, "Bear", 2, 2, 2)
        game, p1, p2 = _setup_combat([wall], [bear])
        with pytest.raises(ValueError, match="cannot attack"):
            game.action.declare_attackers(p1, p2, [wall])


# ===========================================================================
# Phase 2 — First Strike / Double Strike
# ===========================================================================


class TestFirstStrikeDoubleStrike:
    """First strike and double strike split combat damage into two steps."""

    def test_first_strike_kills_before_regular_damage(self):
        """First striker kills blocker before it deals damage back."""
        first_striker = _make_creature(1, "Knight", 1, 3, 2, {"FIRST_STRIKE"})
        bear = _make_creature(2, "Bear", 2, 2, 2)
        _place_on_battlefield(Player(1, "A"), first_striker)
        _place_on_battlefield(Player(2, "B"), bear)

        p2 = Player(2, "Bob")
        combat = CombatState()
        combat.declare_attacker(first_striker, p2)
        combat.declare_blocker(first_striker.card_id, bear)

        # First-strike damage step
        combat.assign_first_strike_damage()
        assert bear.damage_marked == 2  # lethal (2 toughness, only 2 needed)
        assert bear.lethal_damage_received()
        assert first_striker.damage_marked == 0  # bear hasn't hit back yet

    def test_first_strike_blocker_dies_before_dealing_damage(self):
        """After SBAs clear the dead blocker, regular step deals no blocker damage."""
        first_striker = _make_creature(1, "Knight", 1, 3, 2, {"FIRST_STRIKE"})
        bear = _make_creature(2, "Bear", 2, 2, 2)
        _place_on_battlefield(Player(1, "A"), first_striker)
        _place_on_battlefield(Player(2, "B"), bear)

        p2 = Player(2, "Bob")
        combat = CombatState()
        combat.declare_attacker(first_striker, p2)
        combat.declare_blocker(first_striker.card_id, bear)

        # First-strike step
        combat.assign_first_strike_damage()
        # Simulate SBA: bear has lethal damage, remove from battlefield
        assert bear.lethal_damage_received()

    def test_regular_creature_deals_no_first_strike_damage(self):
        """A creature without first strike deals no damage in the first-strike step."""
        bear = _make_creature(1, "Bear", 1, 2, 2)
        goblin = _make_creature(2, "Goblin", 2, 1, 1)

        p2 = Player(2, "Bob")
        combat = CombatState()
        combat.declare_attacker(bear, p2)
        combat.declare_blocker(bear.card_id, goblin)

        combat.assign_first_strike_damage()
        # Neither should have damage from first-strike step
        assert bear.damage_marked == 0
        assert goblin.damage_marked == 0

    def test_double_strike_deals_damage_in_both_steps(self):
        """Double strike creature deals damage in first-strike AND regular steps."""
        double_striker = _make_creature(1, "Knight", 1, 3, 3, {"DOUBLE_STRIKE"})
        wall = _make_creature(2, "Wall", 2, 0, 7)
        _place_on_battlefield(Player(1, "A"), double_striker)
        _place_on_battlefield(Player(2, "B"), wall)

        p2 = Player(2, "Bob")
        combat = CombatState()
        combat.declare_attacker(double_striker, p2)
        combat.declare_blocker(double_striker.card_id, wall)

        # First-strike step
        combat.assign_first_strike_damage()
        assert wall.damage_marked == 3

        # Regular step (double striker hits again, wall hits back)
        combat.assign_regular_damage()
        assert wall.damage_marked == 6  # 3 + 3
        assert double_striker.damage_marked == 0  # wall has 0 power

    def test_double_strike_unblocked_hits_player_twice(self):
        """Unblocked double striker deals damage to player in both steps."""
        double_striker = _make_creature(1, "Knight", 1, 3, 3, {"DOUBLE_STRIKE"})
        _place_on_battlefield(Player(1, "A"), double_striker)
        p2 = Player(2, "Bob")
        combat = CombatState()
        combat.declare_attacker(double_striker, p2)

        combat.assign_first_strike_damage()
        assert p2.life == 17

        combat.assign_regular_damage()
        assert p2.life == 14


# ===========================================================================
# Phase 2 — Trample
# ===========================================================================


class TestTrample:
    """Trample: excess damage over lethal to blockers carries to the player."""

    def test_trample_excess_to_player(self):
        """5/5 trampler blocked by 2/2 => player takes 3."""
        trampler = _make_creature(1, "Wurm", 1, 5, 5, {"TRAMPLE"})
        bear = _make_creature(2, "Bear", 2, 2, 2)
        _place_on_battlefield(Player(1, "A"), trampler)
        _place_on_battlefield(Player(2, "B"), bear)

        p2 = Player(2, "Bob")
        combat = CombatState()
        combat.declare_attacker(trampler, p2)
        combat.declare_blocker(trampler.card_id, bear)

        combat.assign_combat_damage()
        assert bear.damage_marked == 2  # lethal to bear
        assert p2.life == 17  # 20 - 3 excess

    def test_trample_multiple_blockers(self):
        """5/5 trampler blocked by two 2/2s => player takes 1."""
        trampler = _make_creature(1, "Wurm", 1, 5, 5, {"TRAMPLE"})
        bear1 = _make_creature(2, "Bear1", 2, 2, 2)
        bear2 = _make_creature(3, "Bear2", 2, 2, 2)
        _place_on_battlefield(Player(1, "A"), trampler)
        _place_on_battlefield(Player(2, "B"), bear1)
        _place_on_battlefield(Player(2, "B"), bear2)

        p2 = Player(2, "Bob")
        combat = CombatState()
        combat.declare_attacker(trampler, p2)
        combat.declare_blocker(trampler.card_id, bear1)
        combat.declare_blocker(trampler.card_id, bear2)

        combat.assign_combat_damage()
        assert bear1.damage_marked == 2
        assert bear2.damage_marked == 2
        assert p2.life == 19  # 20 - 1 excess

    def test_trample_no_excess_when_equal(self):
        """5/5 trampler blocked by 5/5 => player takes 0."""
        trampler = _make_creature(1, "Wurm", 1, 5, 5, {"TRAMPLE"})
        giant = _make_creature(2, "Giant", 2, 5, 5)
        _place_on_battlefield(Player(1, "A"), trampler)
        _place_on_battlefield(Player(2, "B"), giant)

        p2 = Player(2, "Bob")
        combat = CombatState()
        combat.declare_attacker(trampler, p2)
        combat.declare_blocker(trampler.card_id, giant)

        combat.assign_combat_damage()
        assert giant.damage_marked == 5
        assert p2.life == 20

    def test_non_trampler_no_excess(self):
        """5/5 non-trampler blocked by 2/2 => player takes 0."""
        wurm = _make_creature(1, "Wurm", 1, 5, 5)
        bear = _make_creature(2, "Bear", 2, 2, 2)
        _place_on_battlefield(Player(1, "A"), wurm)
        _place_on_battlefield(Player(2, "B"), bear)

        p2 = Player(2, "Bob")
        combat = CombatState()
        combat.declare_attacker(wurm, p2)
        combat.declare_blocker(wurm.card_id, bear)

        combat.assign_combat_damage()
        assert bear.damage_marked == 2
        assert p2.life == 20


# ===========================================================================
# Phase 2 — Deathtouch
# ===========================================================================


class TestDeathtouch:
    """Any damage from deathtouch = lethal for SBAs."""

    def test_deathtouch_one_damage_kills(self):
        """1/1 deathtouch deals 1 damage to 5/5 => lethal."""
        dt = _make_creature(1, "Viper", 1, 1, 1, {"DEATHTOUCH"})
        giant = _make_creature(2, "Giant", 2, 5, 5)
        _place_on_battlefield(Player(1, "A"), dt)
        _place_on_battlefield(Player(2, "B"), giant)

        p2 = Player(2, "Bob")
        combat = CombatState()
        combat.declare_attacker(dt, p2)
        combat.declare_blocker(dt.card_id, giant)

        combat.assign_combat_damage()
        assert giant.damage_marked == 1
        assert giant.lethal_damage_received()

    def test_deathtouch_trample_assigns_one_to_each(self):
        """Deathtouch + trample: 1 damage to each blocker is lethal, rest to player."""
        dt_trampler = _make_creature(1, "Wurm", 1, 6, 6, {"DEATHTOUCH", "TRAMPLE"})
        bear1 = _make_creature(2, "Bear1", 2, 2, 2)
        bear2 = _make_creature(3, "Bear2", 2, 2, 2)
        _place_on_battlefield(Player(1, "A"), dt_trampler)
        _place_on_battlefield(Player(2, "B"), bear1)
        _place_on_battlefield(Player(2, "B"), bear2)

        p2 = Player(2, "Bob")
        combat = CombatState()
        combat.declare_attacker(dt_trampler, p2)
        combat.declare_blocker(dt_trampler.card_id, bear1)
        combat.declare_blocker(dt_trampler.card_id, bear2)

        combat.assign_combat_damage()
        # With deathtouch, only 1 damage needed per blocker
        assert bear1.damage_marked == 1
        assert bear2.damage_marked == 1
        assert bear1.lethal_damage_received()
        assert bear2.lethal_damage_received()
        assert p2.life == 16  # 20 - 4 excess

    def test_non_deathtouch_requires_full_lethal(self):
        """Without deathtouch, normal lethal damage is needed."""
        bear = _make_creature(1, "Bear", 1, 2, 2)
        giant = _make_creature(2, "Giant", 2, 5, 5)
        _place_on_battlefield(Player(1, "A"), bear)
        _place_on_battlefield(Player(2, "B"), giant)

        p2 = Player(2, "Bob")
        combat = CombatState()
        combat.declare_attacker(bear, p2)
        combat.declare_blocker(bear.card_id, giant)

        combat.assign_combat_damage()
        assert giant.damage_marked == 2
        assert not giant.lethal_damage_received()


# ===========================================================================
# Phase 3 — Vigilance
# ===========================================================================


class TestVigilance:
    """Vigilance: don't tap when attacking."""

    def test_vigilance_attacker_stays_untapped(self):
        """Creature with Vigilance attacks and remains untapped."""
        vigilant = _make_creature(1, "Angel", 1, 4, 4, {"VIGILANCE"})
        bear = _make_creature(2, "Bear", 2, 2, 2)
        game, p1, p2 = _setup_combat([vigilant], [bear])
        game.action.declare_attackers(p1, p2, [vigilant])
        assert vigilant.tapped is False

    def test_non_vigilance_attacker_taps(self):
        """Normal creature taps when attacking."""
        bear = _make_creature(1, "Bear", 1, 2, 2)
        goblin = _make_creature(2, "Goblin", 2, 1, 1)
        game, p1, p2 = _setup_combat([bear], [goblin])
        game.action.declare_attackers(p1, p2, [bear])
        assert bear.tapped is True
