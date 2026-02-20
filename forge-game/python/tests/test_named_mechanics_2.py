"""Tests for Sprint 2 W3: Threshold, Morbid, and Flashback mechanics."""

from __future__ import annotations

import pytest

from forge2p.card import AlternateCost, Card, TemporaryEffect
from forge2p.game import Game
from forge2p.game_action_util import has_morbid, has_threshold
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


# ---------------------------------------------------------------------------
# Phase 2: Creature-Died-This-Turn Tracking
# ---------------------------------------------------------------------------


def _make_creature(owner_id: int, card_id: int, name: str = "Bear",
                   power: int = 2, toughness: int = 2) -> Card:
    return Card(
        card_id=card_id,
        name=name,
        owner_id=owner_id,
        types=("Creature",),
        power=power,
        toughness=toughness,
    )


class TestCreatureDiedThisTurn:
    """Game.creature_died_this_turn tracks whether a creature died."""

    def test_initially_false(self):
        game = build_game()
        assert game.creature_died_this_turn is False

    def test_creature_dies_sets_flag(self):
        game = build_game()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player

        creature = _make_creature(player.player_id, 8000)
        creature.controller_id = player.player_id
        bf = player.zone(ZoneType.BATTLEFIELD)
        bf.add(creature)

        # Move creature to graveyard (death)
        gy = player.zone(ZoneType.GRAVEYARD)
        game.action.change_zone(creature, gy, cause="destroy")

        assert game.creature_died_this_turn is True

    def test_flag_persists_until_end_of_turn(self):
        game = build_game()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player

        creature = _make_creature(player.player_id, 8001)
        creature.controller_id = player.player_id
        bf = player.zone(ZoneType.BATTLEFIELD)
        bf.add(creature)

        gy = player.zone(ZoneType.GRAVEYARD)
        game.action.change_zone(creature, gy, cause="destroy")

        # Advance through phases but NOT past cleanup
        advance_to_phase(game, PhaseType.MAIN_POSTCOMBAT)
        assert game.creature_died_this_turn is True

    def test_flag_resets_at_cleanup(self):
        game = build_game()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player

        creature = _make_creature(player.player_id, 8002)
        creature.controller_id = player.player_id
        bf = player.zone(ZoneType.BATTLEFIELD)
        bf.add(creature)

        gy = player.zone(ZoneType.GRAVEYARD)
        game.action.change_zone(creature, gy, cause="destroy")
        assert game.creature_died_this_turn is True

        # Advance to next turn's untap (past cleanup)
        advance_to_phase(game, PhaseType.UNTAP)
        assert game.creature_died_this_turn is False

    def test_noncreature_to_graveyard_does_not_set_flag(self):
        game = build_game()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player

        enchantment = Card(
            card_id=8010, name="Enchant", owner_id=player.player_id,
            types=("Enchantment",),
        )
        enchantment.controller_id = player.player_id
        bf = player.zone(ZoneType.BATTLEFIELD)
        bf.add(enchantment)

        gy = player.zone(ZoneType.GRAVEYARD)
        game.action.change_zone(enchantment, gy, cause="destroy")

        assert game.creature_died_this_turn is False


# ---------------------------------------------------------------------------
# Phase 2b: Morbid Condition
# ---------------------------------------------------------------------------


class TestMorbid:
    """has_morbid(game) returns True if a creature died this turn."""

    def test_no_creature_died(self):
        game = build_game()
        assert has_morbid(game) is False

    def test_creature_died(self):
        game = build_game()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player

        creature = _make_creature(player.player_id, 8100)
        creature.controller_id = player.player_id
        player.zone(ZoneType.BATTLEFIELD).add(creature)

        game.action.change_zone(creature, player.zone(ZoneType.GRAVEYARD), cause="destroy")
        assert has_morbid(game) is True


# ---------------------------------------------------------------------------
# Phase 2c: Tragic Slip (Morbid test card)
# ---------------------------------------------------------------------------


class TestTragicSlip:
    """Tragic Slip: -1/-1, or -13/-13 with Morbid."""

    def _setup_game_with_target(self):
        """Return (game, player, opponent, target_creature)."""
        game = build_game()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player
        opponent = game.opponents(player.player_id)[0]

        # Put a 3/3 creature on opponent's battlefield
        target = _make_creature(opponent.player_id, 8200, "Nessian Courser", 3, 3)
        target.controller_id = opponent.player_id
        opponent.zone(ZoneType.BATTLEFIELD).add(target)

        # Give player mana to cast Tragic Slip
        player.add_mana("B", 1)

        return game, player, opponent, target

    def test_without_morbid(self):
        """Without Morbid, target gets -1/-1 (survives as 2/2)."""
        game, player, opponent, target = self._setup_game_with_target()

        # Cast Tragic Slip at the target
        slip = Card(
            card_id=8210, name="Tragic Slip", owner_id=player.player_id,
            mana_cost="B", types=("Instant",), target_types=("creature",),
        )
        slip.controller_id = player.player_id
        player.zone(ZoneType.HAND).add(slip)

        game.action.cast_spell(slip, player, target)
        game.action.resolve_top_of_stack()

        assert target.effective_power == 2
        assert target.effective_toughness == 2

    def test_with_morbid(self):
        """With Morbid, target gets -13/-13 (dies via SBA)."""
        game, player, opponent, target = self._setup_game_with_target()

        # Kill a creature first to enable Morbid
        fodder = _make_creature(player.player_id, 8220, "Fodder")
        fodder.controller_id = player.player_id
        player.zone(ZoneType.BATTLEFIELD).add(fodder)
        game.action.change_zone(fodder, player.zone(ZoneType.GRAVEYARD), cause="sacrifice")
        assert has_morbid(game) is True

        # Cast Tragic Slip at the target
        slip = Card(
            card_id=8211, name="Tragic Slip", owner_id=player.player_id,
            mana_cost="B", types=("Instant",), target_types=("creature",),
        )
        slip.controller_id = player.player_id
        player.zone(ZoneType.HAND).add(slip)

        game.action.cast_spell(slip, player, target)
        game.action.resolve_top_of_stack()
        game.state_based_actions.check()

        # Target should be in graveyard (killed by -13/-13)
        assert target.zone.zone_type == ZoneType.GRAVEYARD

    def test_morbid_from_earlier_death(self):
        """Morbid works even if creature died earlier in the turn."""
        game, player, opponent, target = self._setup_game_with_target()

        # Kill a creature to set morbid flag
        fodder = _make_creature(opponent.player_id, 8230, "Victim")
        fodder.controller_id = opponent.player_id
        opponent.zone(ZoneType.BATTLEFIELD).add(fodder)
        game.action.change_zone(fodder, opponent.zone(ZoneType.GRAVEYARD), cause="destroy")

        # Morbid should be active
        assert has_morbid(game) is True

        # Cast Tragic Slip
        slip = Card(
            card_id=8212, name="Tragic Slip", owner_id=player.player_id,
            mana_cost="B", types=("Instant",), target_types=("creature",),
        )
        slip.controller_id = player.player_id
        player.zone(ZoneType.HAND).add(slip)

        game.action.cast_spell(slip, player, target)
        game.action.resolve_top_of_stack()
        game.state_based_actions.check()

        # The target got -13/-13, should be dead
        gy_cards = [c.card_id for c in opponent.zone(ZoneType.GRAVEYARD)]
        assert target.card_id in gy_cards


# ---------------------------------------------------------------------------
# Phase 3: Flashback
# ---------------------------------------------------------------------------


class TestFlashback:
    """Cards with flashback_cost can be cast from the graveyard."""

    def _make_flashback_spell(self, owner_id: int, card_id: int = 9000) -> Card:
        """Create a sorcery with flashback for testing."""
        return Card(
            card_id=card_id,
            name="Test Flashback Spell",
            owner_id=owner_id,
            mana_cost="R",
            types=("Sorcery",),
            target_types=("creature",),
            flashback_cost="4R",
        )

    def test_flashback_card_in_graveyard_appears_in_legal_actions(self):
        game = build_game()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player

        spell = self._make_flashback_spell(player.player_id)
        spell.controller_id = player.player_id
        player.zone(ZoneType.GRAVEYARD).add(spell)

        # Give enough mana for flashback cost (4R)
        player.add_mana("R", 5)

        # Put a target creature on the battlefield
        target = _make_creature(player.player_id, 9010, "Target Bear")
        target.controller_id = player.player_id
        player.zone(ZoneType.BATTLEFIELD).add(target)

        actions = game.legal_actions()
        flashback_actions = [a for a in actions if "flashback" in a]
        assert len(flashback_actions) > 0

    def test_no_flashback_card_not_in_legal_actions(self):
        game = build_game()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player

        # Regular spell in graveyard (no flashback_cost)
        spell = Card(
            card_id=9020, name="Regular Spell", owner_id=player.player_id,
            mana_cost="R", types=("Sorcery",),
        )
        player.zone(ZoneType.GRAVEYARD).add(spell)
        player.add_mana("R", 1)

        actions = game.legal_actions()
        graveyard_casts = [a for a in actions if "flashback" in a]
        assert len(graveyard_casts) == 0

    def test_flashback_pays_flashback_cost(self):
        """Casting with flashback uses the flashback cost, not regular cost."""
        game = build_game()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player

        spell = self._make_flashback_spell(player.player_id)
        spell.controller_id = player.player_id
        player.zone(ZoneType.GRAVEYARD).add(spell)

        # Give exactly enough for flashback (4R = 4 generic + 1 red = 5 mana)
        player.add_mana("R", 5)

        target = _make_creature(player.player_id, 9030, "Target Bear")
        target.controller_id = player.player_id
        player.zone(ZoneType.BATTLEFIELD).add(target)

        # Cast with flashback
        game.action.cast_spell_flashback(spell, player, target)

        # Should be on the stack now
        assert spell.zone.zone_type == ZoneType.STACK

    def test_flashback_resolves_to_exile(self):
        """After a flashback spell resolves, it goes to exile, not graveyard."""
        game = build_game()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player

        spell = self._make_flashback_spell(player.player_id)
        spell.controller_id = player.player_id
        player.zone(ZoneType.GRAVEYARD).add(spell)

        player.add_mana("R", 5)

        target = _make_creature(player.player_id, 9040, "Target Bear")
        target.controller_id = player.player_id
        player.zone(ZoneType.BATTLEFIELD).add(target)

        game.action.cast_spell_flashback(spell, player, target)
        game.action.resolve_top_of_stack()

        # Spell should be exiled, not in graveyard
        assert spell.zone.zone_type == ZoneType.EXILE


# ---------------------------------------------------------------------------
# Phase 3b: Firebolt (flashback sorcery — deal 2 damage)
# ---------------------------------------------------------------------------


def _make_firebolt(owner_id: int, card_id: int = 9100) -> Card:
    return Card(
        card_id=card_id,
        name="Firebolt",
        owner_id=owner_id,
        mana_cost="R",
        types=("Sorcery",),
        target_types=("creature", "player"),
        flashback_cost="4R",
    )


class TestFirebolt:
    """Firebolt: {R} Sorcery, deal 2 damage. Flashback {4R}."""

    def test_cast_from_hand(self):
        """Cast from hand for {R}: deal 2 damage, goes to graveyard."""
        game = build_game()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player
        opponent = game.opponents(player.player_id)[0]

        bolt = _make_firebolt(player.player_id)
        bolt.controller_id = player.player_id
        player.zone(ZoneType.HAND).add(bolt)
        player.add_mana("R", 1)

        game.action.cast_spell(bolt, player, opponent)
        game.action.resolve_top_of_stack()

        assert opponent.life == 18  # 20 - 2
        assert bolt.zone.zone_type == ZoneType.GRAVEYARD

    def test_cast_from_graveyard_flashback(self):
        """Cast from graveyard for {4R}: deal 2 damage, goes to exile."""
        game = build_game()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player
        opponent = game.opponents(player.player_id)[0]

        bolt = _make_firebolt(player.player_id)
        bolt.controller_id = player.player_id
        player.zone(ZoneType.GRAVEYARD).add(bolt)
        player.add_mana("R", 5)

        game.action.cast_spell_flashback(bolt, player, opponent)
        game.action.resolve_top_of_stack()

        assert opponent.life == 18  # 20 - 2
        assert bolt.zone.zone_type == ZoneType.EXILE

    def test_cannot_cast_after_exile(self):
        """After flashback exiles the card, it cannot be cast again."""
        game = build_game()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player
        opponent = game.opponents(player.player_id)[0]

        bolt = _make_firebolt(player.player_id)
        bolt.controller_id = player.player_id
        player.zone(ZoneType.GRAVEYARD).add(bolt)
        player.add_mana("R", 10)

        game.action.cast_spell_flashback(bolt, player, opponent)
        game.action.resolve_top_of_stack()

        assert bolt.zone.zone_type == ZoneType.EXILE

        # Should not appear in legal actions anymore
        actions = game.legal_actions()
        flashback_actions = [a for a in actions if str(bolt.card_id) in a and "flashback" in a]
        assert len(flashback_actions) == 0


# ---------------------------------------------------------------------------
# Phase 3c: Think Twice (flashback instant — draw a card)
# ---------------------------------------------------------------------------


def _make_think_twice(owner_id: int, card_id: int = 9200) -> Card:
    return Card(
        card_id=card_id,
        name="Think Twice",
        owner_id=owner_id,
        mana_cost="1U",
        types=("Instant",),
        flashback_cost="2U",
    )


class TestThinkTwice:
    """Think Twice: {1U} Instant, draw a card. Flashback {2U}."""

    def test_cast_from_hand(self):
        """Cast from hand: draw 1 card, goes to graveyard."""
        game = build_game()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player

        tt = _make_think_twice(player.player_id)
        tt.controller_id = player.player_id
        player.zone(ZoneType.HAND).add(tt)
        player.add_mana("U", 2)

        hand_before = len(player.zone(ZoneType.HAND))  # includes Think Twice
        game.action.cast_spell(tt, player)
        game.action.resolve_top_of_stack()

        # Drew 1 card, but Think Twice left hand (-1+1 = net 0)
        assert len(player.zone(ZoneType.HAND)) == hand_before - 1 + 1
        assert tt.zone.zone_type == ZoneType.GRAVEYARD

    def test_flashback_from_graveyard(self):
        """Flashback from graveyard: draw 1, goes to exile."""
        game = build_game()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player

        tt = _make_think_twice(player.player_id)
        tt.controller_id = player.player_id
        player.zone(ZoneType.GRAVEYARD).add(tt)
        player.add_mana("U", 3)

        hand_before = len(player.zone(ZoneType.HAND))
        game.action.cast_spell_flashback(tt, player)
        game.action.resolve_top_of_stack()

        assert len(player.zone(ZoneType.HAND)) == hand_before + 1
        assert tt.zone.zone_type == ZoneType.EXILE

    def test_instant_speed_flashback(self):
        """Think Twice is an instant, so flashback works outside main phases."""
        game = build_game()
        advance_to_phase(game, PhaseType.UPKEEP)
        player = game.active_player

        tt = _make_think_twice(player.player_id)
        tt.controller_id = player.player_id
        player.zone(ZoneType.GRAVEYARD).add(tt)
        player.add_mana("U", 3)

        # Instant speed: should appear in legal actions even during upkeep
        actions = game.legal_actions()
        flashback_actions = [a for a in actions if "flashback" in a]
        assert len(flashback_actions) > 0


# ---------------------------------------------------------------------------
# Phase 4: AlternateCost Abstraction
# ---------------------------------------------------------------------------


class TestAlternateCost:
    """AlternateCost generalizes flashback for future mechanics."""

    def test_flashback_generates_alternate_cost(self):
        """A card with flashback_cost should have a matching AlternateCost."""
        card = Card(
            card_id=9300, name="Flash Spell", owner_id=1,
            mana_cost="R", types=("Sorcery",), flashback_cost="4R",
        )
        alt_costs = card.get_alternate_costs()
        assert len(alt_costs) == 1
        ac = alt_costs[0]
        assert ac.cost_str == "4R"
        assert ac.source_zone == ZoneType.GRAVEYARD
        assert ac.post_resolve_zone == ZoneType.EXILE
        assert ac.label == "Flashback"

    def test_no_flashback_no_alternate_costs(self):
        """A card without flashback has no alternate costs."""
        card = Card(
            card_id=9310, name="Normal Spell", owner_id=1,
            mana_cost="R", types=("Sorcery",),
        )
        assert card.get_alternate_costs() == []

    def test_alternate_cost_with_custom_zone(self):
        """AlternateCost can represent mechanics beyond flashback."""
        ac = AlternateCost(
            cost_str="3B",
            source_zone=ZoneType.EXILE,
            post_resolve_zone=ZoneType.GRAVEYARD,
            label="Escape",
        )
        assert ac.cost_str == "3B"
        assert ac.source_zone == ZoneType.EXILE
        assert ac.post_resolve_zone == ZoneType.GRAVEYARD

    def test_flashback_still_works_through_abstraction(self):
        """Flashback spells still function after adding AlternateCost."""
        game = build_game()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player
        opponent = game.opponents(player.player_id)[0]

        bolt = _make_firebolt(player.player_id, 9320)
        bolt.controller_id = player.player_id
        player.zone(ZoneType.GRAVEYARD).add(bolt)
        player.add_mana("R", 5)

        game.action.cast_spell_flashback(bolt, player, opponent)
        game.action.resolve_top_of_stack()

        assert opponent.life == 18
        assert bolt.zone.zone_type == ZoneType.EXILE
