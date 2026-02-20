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


# ---------- Phase 2: Aura subtype ----------


def test_aura_requires_target_on_cast():
    """Casting an Aura requires choosing a valid target creature."""
    game = build_game()
    advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
    player = game.active_player
    opponent = game.opponents(player.player_id)[0]

    creature = Card(
        card_id=5200,
        name="Grizzly Bears",
        owner_id=opponent.player_id,
        types=("Creature",),
        power=2,
        toughness=2,
    )
    creature.controller_id = opponent.player_id
    opponent.zone(ZoneType.BATTLEFIELD).add(creature)

    aura = Card(
        card_id=5201,
        name="Pacifism",
        owner_id=player.player_id,
        mana_cost="1W",
        types=("Enchantment",),
        subtypes=("Aura",),
        target_types=("Creature",),
    )
    player.zone(ZoneType.HAND).add(aura)
    player.add_mana("W", 2)

    # Aura should show up in legal actions with target
    actions = game.legal_actions()
    assert any(a.startswith(f"cast:{aura.card_id}->") for a in actions)


def test_aura_cant_cast_without_valid_target():
    """Can't cast an Aura if there are no valid targets on the battlefield."""
    game = build_game()
    advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
    player = game.active_player

    aura = Card(
        card_id=5210,
        name="Pacifism",
        owner_id=player.player_id,
        mana_cost="1W",
        types=("Enchantment",),
        subtypes=("Aura",),
        target_types=("Creature",),
    )
    player.zone(ZoneType.HAND).add(aura)
    player.add_mana("W", 2)

    # No creatures on battlefield = no valid targets = can't cast
    actions = game.legal_actions()
    assert not any(a.startswith(f"cast:{aura.card_id}") for a in actions)


def test_aura_resolves_attached_to_target():
    """When an Aura resolves, it should attach to its target creature."""
    game = build_game()
    advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
    player = game.active_player
    opponent = game.opponents(player.player_id)[0]

    creature = Card(
        card_id=5220,
        name="Grizzly Bears",
        owner_id=opponent.player_id,
        types=("Creature",),
        power=2,
        toughness=2,
    )
    creature.controller_id = opponent.player_id
    opponent.zone(ZoneType.BATTLEFIELD).add(creature)

    aura = Card(
        card_id=5221,
        name="Pacifism",
        owner_id=player.player_id,
        mana_cost="1W",
        types=("Enchantment",),
        subtypes=("Aura",),
        target_types=("Creature",),
    )
    player.zone(ZoneType.HAND).add(aura)
    player.add_mana("W", 2)

    game.action.cast_spell(aura, player, target=creature)
    game.action.resolve_top_of_stack()

    assert aura.zone.zone_type is ZoneType.BATTLEFIELD
    assert aura.attached_to == creature.card_id
    assert creature.card_id in [a for a in [aura.attached_to]]


def test_aura_detaches_when_creature_dies():
    """When the enchanted creature leaves the battlefield, the Aura goes to graveyard."""
    game = build_game()
    player = game.active_player
    opponent = game.opponents(player.player_id)[0]

    creature = Card(
        card_id=5230,
        name="Grizzly Bears",
        owner_id=opponent.player_id,
        types=("Creature",),
        power=2,
        toughness=2,
    )
    creature.controller_id = opponent.player_id
    opponent.zone(ZoneType.BATTLEFIELD).add(creature)

    aura = Card(
        card_id=5231,
        name="Pacifism",
        owner_id=player.player_id,
        mana_cost="1W",
        types=("Enchantment",),
        subtypes=("Aura",),
        target_types=("Creature",),
    )
    player.zone(ZoneType.HAND).add(aura)
    player.add_mana("W", 2)

    game.action.cast_spell(aura, player, target=creature)
    game.action.resolve_top_of_stack()

    assert aura.zone.zone_type is ZoneType.BATTLEFIELD
    assert aura.attached_to == creature.card_id

    # Kill the creature
    graveyard = opponent.zone(ZoneType.GRAVEYARD)
    game.action.change_zone(creature, graveyard, cause="destroy")

    # Aura should also go to graveyard
    assert aura.zone.zone_type is ZoneType.GRAVEYARD
    assert aura.attached_to is None


def test_aura_stat_boost_applies():
    """A stat-boosting Aura should increase the creature's power/toughness."""
    from forge2p.game_action_util import register_enchantment_effect

    def unholy_strength_effect(game, enchantment, controller):
        """Enchanted creature gets +2/+1."""
        if enchantment.attached_to is not None:
            target = game.find_card(enchantment.attached_to)
            if target is not None and target.is_creature():
                target.power = (target.power or 0) + 2
                target.toughness = (target.toughness or 0) + 1

    register_enchantment_effect("Unholy Strength", unholy_strength_effect)

    game = build_game()
    advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
    player = game.active_player

    creature = Card(
        card_id=5240,
        name="Grizzly Bears",
        owner_id=player.player_id,
        types=("Creature",),
        power=2,
        toughness=2,
    )
    creature.controller_id = player.player_id
    player.zone(ZoneType.BATTLEFIELD).add(creature)

    aura = Card(
        card_id=5241,
        name="Unholy Strength",
        owner_id=player.player_id,
        mana_cost="B",
        types=("Enchantment",),
        subtypes=("Aura",),
        target_types=("Creature",),
    )
    player.zone(ZoneType.HAND).add(aura)
    player.add_mana("B", 1)

    game.action.cast_spell(aura, player, target=creature)
    game.action.resolve_top_of_stack()

    game.static_effects.apply_all()

    assert creature.power == 4  # 2 + 2
    assert creature.toughness == 3  # 2 + 1
