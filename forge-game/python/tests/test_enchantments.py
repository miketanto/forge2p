"""Tests for Enchantment and Aura card types (W3)."""

import pytest

from forge2p.card import Card
from forge2p.game_action_util import register_enchantment_effect
from forge2p.phase import PhaseType
from forge2p.zone import ZoneType

from .helpers import advance_to_phase, build_game


# ---------- Phase 1: Basic Enchantment support ----------


def test_enchantment_resolves_to_battlefield():
    """Cast an enchantment; when it resolves it should land on the battlefield."""
    game = build_game()
    advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
    player = game.active_player

    enchantment = Card(
        card_id=5000,
        name="Glorious Anthem",
        owner_id=player.player_id,
        mana_cost="1W",
        types=("Enchantment",),
    )
    player.zone(ZoneType.HAND).add(enchantment)
    player.add_mana("W", 2)

    game.action.cast_spell(enchantment, player)
    resolved = game.action.resolve_top_of_stack()

    assert resolved is enchantment
    assert enchantment.zone.zone_type is ZoneType.BATTLEFIELD
    assert enchantment.controller_id == player.player_id


def test_enchantment_has_no_power_toughness():
    """Enchantments should not be creatures - no P/T, no summoning sickness concerns."""
    enchantment = Card(
        card_id=5001,
        name="Glorious Anthem",
        owner_id=1,
        mana_cost="1W",
        types=("Enchantment",),
    )
    assert enchantment.power is None
    assert enchantment.toughness is None
    assert not enchantment.is_creature()
    assert enchantment.is_type("Enchantment")


def test_enchantment_can_be_destroyed():
    """An enchantment on the battlefield should go to graveyard when destroyed."""
    game = build_game()
    player = game.active_player

    enchantment = Card(
        card_id=5002,
        name="Glorious Anthem",
        owner_id=player.player_id,
        mana_cost="1W",
        types=("Enchantment",),
    )
    enchantment.controller_id = player.player_id
    player.zone(ZoneType.BATTLEFIELD).add(enchantment)

    graveyard = player.zone(ZoneType.GRAVEYARD)
    game.action.change_zone(enchantment, graveyard, cause="destroy")

    assert enchantment.zone.zone_type is ZoneType.GRAVEYARD


def test_enchantment_cast_at_sorcery_speed():
    """Enchantments should only be castable at sorcery speed (main phase, empty stack)."""
    game = build_game()
    advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
    player = game.active_player

    enchantment = Card(
        card_id=5003,
        name="Glorious Anthem",
        owner_id=player.player_id,
        mana_cost="W",
        types=("Enchantment",),
    )
    player.zone(ZoneType.HAND).add(enchantment)

    land = Card(
        card_id=5004,
        name="Plains",
        owner_id=player.player_id,
        types=("Land",),
        mana_production="W",
    )
    land.controller_id = player.player_id
    player.zone(ZoneType.BATTLEFIELD).add(land)

    actions = game.legal_actions()
    assert f"cast:{enchantment.card_id}" in actions


def test_enchantment_not_castable_with_stack():
    """Enchantments should not be castable when the stack is non-empty."""
    game = build_game()
    advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
    player = game.active_player

    # Put something on the stack first
    instant = Card(
        card_id=5010,
        name="Opt",
        owner_id=player.player_id,
        mana_cost="U",
        types=("Instant",),
    )
    player.zone(ZoneType.HAND).add(instant)
    player.add_mana("U", 1)
    game.action.cast_spell(instant, player)

    enchantment = Card(
        card_id=5011,
        name="Glorious Anthem",
        owner_id=player.player_id,
        mana_cost="W",
        types=("Enchantment",),
    )
    player.zone(ZoneType.HAND).add(enchantment)
    player.add_mana("W", 1)

    actions = game.legal_actions()
    assert f"cast:{enchantment.card_id}" not in actions


def test_enchantment_no_summoning_sickness():
    """Enchantments on the battlefield should not have summoning sickness behavior."""
    game = build_game()
    advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
    player = game.active_player

    enchantment = Card(
        card_id=5020,
        name="Glorious Anthem",
        owner_id=player.player_id,
        mana_cost="W",
        types=("Enchantment",),
    )
    player.zone(ZoneType.HAND).add(enchantment)
    player.add_mana("W", 2)

    game.action.cast_spell(enchantment, player)
    game.action.resolve_top_of_stack()

    # Enchantments don't care about summoning sickness - they are not creatures
    assert not enchantment.is_creature()
    assert not enchantment.can_attack()
    assert not enchantment.can_block()


# ---------- Phase 1b: Continuous enchantment effects ----------


def _setup_glorious_anthem():
    """Register Glorious Anthem: your creatures get +1/+1."""
    def anthem_effect(game, enchantment, controller):
        from forge2p.zone import ZoneType as ZT
        battlefield = controller.zone(ZT.BATTLEFIELD)
        for card in battlefield:
            if card.is_creature():
                card.power = (card.power or 0) + 1
                card.toughness = (card.toughness or 0) + 1
    register_enchantment_effect("Glorious Anthem", anthem_effect)


def test_enchantment_static_effect_applies_on_battlefield():
    """A registered enchantment effect should apply while on the battlefield."""
    _setup_glorious_anthem()
    game = build_game()
    player = game.active_player

    creature = Card(
        card_id=5100,
        name="Grizzly Bears",
        owner_id=player.player_id,
        mana_cost="1G",
        types=("Creature",),
        power=2,
        toughness=2,
    )
    creature.controller_id = player.player_id
    player.zone(ZoneType.BATTLEFIELD).add(creature)

    enchantment = Card(
        card_id=5101,
        name="Glorious Anthem",
        owner_id=player.player_id,
        mana_cost="1WW",
        types=("Enchantment",),
    )
    enchantment.controller_id = player.player_id
    player.zone(ZoneType.BATTLEFIELD).add(enchantment)

    # Simulate ETB to register the effect
    game.action.change_zone(enchantment, player.zone(ZoneType.BATTLEFIELD), cause="resolve-permanent")

    # Apply static effects
    game.static_effects.apply_all()

    assert creature.power == 3
    assert creature.toughness == 3


def test_enchantment_effect_stops_when_removed():
    """When an enchantment leaves the battlefield, its effect should no longer apply."""
    _setup_glorious_anthem()
    game = build_game()
    player = game.active_player

    creature = Card(
        card_id=5110,
        name="Grizzly Bears",
        owner_id=player.player_id,
        mana_cost="1G",
        types=("Creature",),
        power=2,
        toughness=2,
    )
    creature.controller_id = player.player_id
    player.zone(ZoneType.BATTLEFIELD).add(creature)

    enchantment = Card(
        card_id=5111,
        name="Glorious Anthem",
        owner_id=player.player_id,
        mana_cost="1WW",
        types=("Enchantment",),
    )
    player.zone(ZoneType.HAND).add(enchantment)
    player.add_mana("W", 3)

    game.action.cast_spell(enchantment, player)
    game.action.resolve_top_of_stack()

    # Effect should have been registered on resolve
    game.static_effects.apply_all()
    assert creature.power == 3

    # Destroy the enchantment
    graveyard = player.zone(ZoneType.GRAVEYARD)
    game.action.change_zone(enchantment, graveyard, cause="destroy")

    # Reset creature stats (simulating a re-application without the enchantment)
    creature.power = 2
    creature.toughness = 2
    game.static_effects.apply_all()

    # The effect should no longer apply
    assert creature.power == 2
    assert creature.toughness == 2
