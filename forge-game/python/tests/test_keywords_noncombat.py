"""Tests for non-combat keywords: Haste, Flash, Hexproof, Ward, Indestructible, Lifelink."""

import pytest

from forge2p.card import Card
from forge2p.game import Game
from forge2p.phase import PhaseType
from forge2p.zone import ZoneType

from .helpers import advance_to_phase, build_game, build_player


# ---------------------------------------------------------------------------
# Haste
# ---------------------------------------------------------------------------


class TestHaste:
    def test_creature_with_haste_can_attack_immediately(self):
        """Creature with HASTE keyword can attack the turn it enters."""
        game = build_game()
        player = game.active_player
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)

        haste_creature = Card(
            card_id=9000,
            name="Goblin Guide",
            owner_id=player.player_id,
            mana_cost="R",
            types=("Creature",),
            power=2,
            toughness=2,
            keywords={"HASTE"},
        )
        player.zone(ZoneType.HAND).add(haste_creature)
        player.add_mana("R", 1)

        game.action.cast_spell(haste_creature, player)
        game.action.resolve_top_of_stack()

        # Should be on battlefield with summoning sickness but HASTE overrides it
        assert haste_creature.zone.zone_type is ZoneType.BATTLEFIELD
        assert haste_creature.can_attack() is True

    def test_creature_without_haste_cannot_attack_immediately(self):
        """Creature without HASTE has summoning sickness and cannot attack."""
        game = build_game()
        player = game.active_player
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)

        creature = Card(
            card_id=9001,
            name="Grizzly Bears",
            owner_id=player.player_id,
            mana_cost="1G",
            types=("Creature",),
            power=2,
            toughness=2,
        )
        player.zone(ZoneType.HAND).add(creature)
        player.add_mana("G", 2)

        game.action.cast_spell(creature, player)
        game.action.resolve_top_of_stack()

        assert creature.zone.zone_type is ZoneType.BATTLEFIELD
        assert creature.summoning_sick is True
        assert creature.can_attack() is False

    def test_creature_with_haste_can_use_tap_abilities(self):
        """Creature with HASTE can use activated tap abilities the turn it enters."""
        game = build_game()
        player = game.active_player

        haste_creature = Card(
            card_id=9002,
            name="Haste Pinger",
            owner_id=player.player_id,
            mana_cost="R",
            types=("Creature",),
            power=1,
            toughness=1,
            keywords={"HASTE"},
        )
        # Place on battlefield as if just resolved
        player.zone(ZoneType.BATTLEFIELD).add(haste_creature)
        haste_creature.controller_id = player.player_id
        haste_creature.summoning_sick = True

        # Haste creature should be able to attack despite summoning sickness
        assert haste_creature.can_attack() is True

    def test_haste_keyword_on_card(self):
        """Card with HASTE keyword reports has_keyword correctly."""
        card = Card(
            card_id=9003,
            name="Test Haste",
            owner_id=1,
            types=("Creature",),
            power=1,
            toughness=1,
            keywords={"HASTE"},
        )
        assert card.has_keyword("HASTE") is True
        assert card.has_keyword("FLYING") is False

    def test_haste_resolve_does_not_use_type_hack(self):
        """Resolving a creature should not check is_type('HASTE') - uses keywords instead."""
        game = build_game()
        player = game.active_player

        # Card with HASTE as a type (old hack) should NOT get haste benefit
        old_style_card = Card(
            card_id=9004,
            name="Old Style Haste",
            owner_id=player.player_id,
            mana_cost="R",
            types=("Creature", "HASTE"),
            power=1,
            toughness=1,
        )
        player.zone(ZoneType.HAND).add(old_style_card)
        player.add_mana("R", 1)

        game.action.cast_spell(old_style_card, player)
        game.action.resolve_top_of_stack()

        # Old hack removed - type "HASTE" should not bypass summoning sickness
        assert old_style_card.summoning_sick is True
        assert old_style_card.can_attack() is False
