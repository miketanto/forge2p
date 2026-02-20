"""Tests for Artifact card types, Equipment, and Artifact tokens (W3)."""

import pytest

from forge2p.card import Card
from forge2p.game_action_util import register_enchantment_effect, register_activated_ability, ActivatedAbilityTemplate
from forge2p.phase import PhaseType
from forge2p.zone import ZoneType

from .helpers import advance_to_phase, build_game


# ---------- Phase 3: Basic Artifact support ----------


def test_artifact_resolves_to_battlefield():
    """Cast an artifact; when it resolves it should land on the battlefield."""
    game = build_game()
    advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
    player = game.active_player

    artifact = Card(
        card_id=6000,
        name="Sol Ring",
        owner_id=player.player_id,
        mana_cost="1",
        types=("Artifact",),
    )
    player.zone(ZoneType.HAND).add(artifact)
    player.add_mana("W", 1)  # Generic cost, any color works

    game.action.cast_spell(artifact, player)
    resolved = game.action.resolve_top_of_stack()

    assert resolved is artifact
    assert artifact.zone.zone_type is ZoneType.BATTLEFIELD
    assert artifact.controller_id == player.player_id


def test_artifact_can_be_destroyed():
    """An artifact on the battlefield should go to graveyard when destroyed."""
    game = build_game()
    player = game.active_player

    artifact = Card(
        card_id=6001,
        name="Sol Ring",
        owner_id=player.player_id,
        mana_cost="1",
        types=("Artifact",),
    )
    artifact.controller_id = player.player_id
    player.zone(ZoneType.BATTLEFIELD).add(artifact)

    graveyard = player.zone(ZoneType.GRAVEYARD)
    game.action.change_zone(artifact, graveyard, cause="destroy")

    assert artifact.zone.zone_type is ZoneType.GRAVEYARD


def test_artifact_is_not_creature():
    """A plain artifact should not be a creature."""
    artifact = Card(
        card_id=6002,
        name="Sol Ring",
        owner_id=1,
        mana_cost="1",
        types=("Artifact",),
    )
    assert not artifact.is_creature()
    assert artifact.is_artifact()
    assert artifact.is_permanent()


def test_artifact_cast_at_sorcery_speed():
    """Artifacts should be castable at sorcery speed."""
    game = build_game()
    advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
    player = game.active_player

    artifact = Card(
        card_id=6003,
        name="Sol Ring",
        owner_id=player.player_id,
        mana_cost="1",
        types=("Artifact",),
    )
    player.zone(ZoneType.HAND).add(artifact)

    land = Card(
        card_id=6004,
        name="Plains",
        owner_id=player.player_id,
        types=("Land",),
        mana_production="W",
    )
    land.controller_id = player.player_id
    player.zone(ZoneType.BATTLEFIELD).add(land)

    actions = game.legal_actions()
    assert f"cast:{artifact.card_id}" in actions


# ---------- Phase 3b: Artifact Creature ----------


def test_artifact_creature_can_attack():
    """An Artifact Creature should be able to attack like a normal creature."""
    game = build_game()
    player = game.active_player

    artifact_creature = Card(
        card_id=6010,
        name="Ornithopter",
        owner_id=player.player_id,
        mana_cost="0",
        types=("Artifact", "Creature"),
        power=0,
        toughness=2,
    )
    artifact_creature.controller_id = player.player_id
    artifact_creature.summoning_sick = False
    player.zone(ZoneType.BATTLEFIELD).add(artifact_creature)

    assert artifact_creature.is_creature()
    assert artifact_creature.is_artifact()
    assert artifact_creature.is_permanent()
    assert artifact_creature.can_attack()


def test_artifact_creature_resolves_with_summoning_sickness():
    """An Artifact Creature should resolve to battlefield with summoning sickness."""
    game = build_game()
    advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
    player = game.active_player

    artifact_creature = Card(
        card_id=6011,
        name="Ornithopter",
        owner_id=player.player_id,
        mana_cost="0",
        types=("Artifact", "Creature"),
        power=0,
        toughness=2,
    )
    player.zone(ZoneType.HAND).add(artifact_creature)

    game.action.cast_spell(artifact_creature, player)
    game.action.resolve_top_of_stack()

    assert artifact_creature.zone.zone_type is ZoneType.BATTLEFIELD
    # Artifact creatures are creatures first, so they get summoning sickness
    assert artifact_creature.summoning_sick is True


# ---------- Phase 4: Equipment ----------


def test_equipment_enters_battlefield_unattached():
    """Equipment should enter the battlefield without being attached."""
    game = build_game()
    advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
    player = game.active_player

    equipment = Card(
        card_id=6100,
        name="Goldvein Pick",
        owner_id=player.player_id,
        mana_cost="2",
        types=("Artifact",),
        subtypes=("Equipment",),
    )
    player.zone(ZoneType.HAND).add(equipment)
    player.add_mana("W", 2)

    game.action.cast_spell(equipment, player)
    game.action.resolve_top_of_stack()

    assert equipment.zone.zone_type is ZoneType.BATTLEFIELD
    assert equipment.attached_to is None
    assert equipment.is_artifact()


def test_equip_attaches_to_creature():
    """Equip ability should attach equipment to target creature."""
    game = build_game()
    advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
    player = game.active_player

    creature = Card(
        card_id=6110,
        name="Grizzly Bears",
        owner_id=player.player_id,
        types=("Creature",),
        power=2,
        toughness=2,
    )
    creature.controller_id = player.player_id
    creature.summoning_sick = False
    player.zone(ZoneType.BATTLEFIELD).add(creature)

    equipment = Card(
        card_id=6111,
        name="Goldvein Pick",
        owner_id=player.player_id,
        mana_cost="2",
        types=("Artifact",),
        subtypes=("Equipment",),
    )
    equipment.controller_id = player.player_id
    player.zone(ZoneType.BATTLEFIELD).add(equipment)

    # Register equip ability
    def equip_effect(ctx, target):
        if target is not None and isinstance(target, Card) and target.is_creature():
            # Detach from old host if needed
            if ctx.source.attached_to is not None:
                old_host = ctx.game.find_card(ctx.source.attached_to)
                if old_host is not None and ctx.source.card_id in old_host.attachments:
                    old_host.attachments.remove(ctx.source.card_id)
            ctx.source.attached_to = target.card_id
            if ctx.source.card_id not in target.attachments:
                target.attachments.append(ctx.source.card_id)

    register_activated_ability("Goldvein Pick", ActivatedAbilityTemplate(
        key="equip",
        effect=equip_effect,
        mana_cost="1",
        target_type="creature",
        description="Equip {1}",
    ))

    player.add_mana("W", 1)
    game.action.activate_ability(equipment, "equip", player, target=creature)

    assert equipment.attached_to == creature.card_id
    assert equipment.card_id in creature.attachments


def test_equipment_stat_bonus():
    """Equipment with a registered effect should boost equipped creature's stats."""
    def pick_effect(game, equipment, controller):
        if equipment.attached_to is not None:
            target = game.find_card(equipment.attached_to)
            if target is not None and target.is_creature():
                target.power = (target.power or 0) + 1
                target.toughness = (target.toughness or 0) + 1

    register_enchantment_effect("Goldvein Pick", pick_effect)

    game = build_game()
    advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
    player = game.active_player

    creature = Card(
        card_id=6120,
        name="Grizzly Bears",
        owner_id=player.player_id,
        types=("Creature",),
        power=2,
        toughness=2,
    )
    creature.controller_id = player.player_id
    player.zone(ZoneType.BATTLEFIELD).add(creature)

    # Cast and resolve equipment via normal path
    equipment = Card(
        card_id=6121,
        name="Goldvein Pick",
        owner_id=player.player_id,
        mana_cost="2",
        types=("Artifact",),
        subtypes=("Equipment",),
    )
    player.zone(ZoneType.HAND).add(equipment)
    player.add_mana("W", 2)
    game.action.cast_spell(equipment, player)
    game.action.resolve_top_of_stack()

    # Now manually attach (simulating equip ability)
    equipment.attached_to = creature.card_id
    creature.attachments.append(equipment.card_id)

    game.static_effects.apply_all()

    assert creature.power == 3
    assert creature.toughness == 3


def test_equipment_stays_when_creature_dies():
    """When an equipped creature dies, the equipment stays on the battlefield unattached."""
    game = build_game()
    player = game.active_player

    creature = Card(
        card_id=6130,
        name="Grizzly Bears",
        owner_id=player.player_id,
        types=("Creature",),
        power=2,
        toughness=2,
    )
    creature.controller_id = player.player_id
    player.zone(ZoneType.BATTLEFIELD).add(creature)

    equipment = Card(
        card_id=6131,
        name="Short Sword",
        owner_id=player.player_id,
        types=("Artifact",),
        subtypes=("Equipment",),
    )
    equipment.controller_id = player.player_id
    equipment.attached_to = creature.card_id
    creature.attachments.append(equipment.card_id)
    player.zone(ZoneType.BATTLEFIELD).add(equipment)

    # Kill the creature
    graveyard = player.zone(ZoneType.GRAVEYARD)
    game.action.change_zone(creature, graveyard, cause="destroy")

    # Equipment should stay on battlefield, unattached
    assert equipment.zone.zone_type is ZoneType.BATTLEFIELD
    assert equipment.attached_to is None
    assert creature.zone.zone_type is ZoneType.GRAVEYARD


# ---------- Phase 5: Artifact Tokens ----------


def test_treasure_token_creation():
    """Create a Treasure token - it appears on the battlefield as an Artifact."""
    from forge2p.game_action_util import create_treasure_token

    game = build_game()
    player = game.active_player

    treasure = create_treasure_token(game, player)

    assert treasure.zone.zone_type is ZoneType.BATTLEFIELD
    assert treasure.is_artifact()
    assert "Treasure" in treasure.subtypes
    assert treasure.controller_id == player.player_id


def test_treasure_token_sacrifice_adds_mana():
    """Sacrificing a Treasure should add one mana of any color."""
    from forge2p.game_action_util import create_treasure_token

    game = build_game()
    player = game.active_player

    treasure = create_treasure_token(game, player)

    assert player.mana_pool.total_mana() == 0

    # Activate sacrifice ability - adds mana
    game.action.activate_ability(treasure, "sacrifice_treasure", player)

    assert player.mana_pool.total_mana() == 1
    assert treasure.zone.zone_type is ZoneType.GRAVEYARD


def test_food_token_creation():
    """Create a Food token - it appears on the battlefield as an Artifact."""
    from forge2p.game_action_util import create_food_token

    game = build_game()
    player = game.active_player

    food = create_food_token(game, player)

    assert food.zone.zone_type is ZoneType.BATTLEFIELD
    assert food.is_artifact()
    assert "Food" in food.subtypes
    assert food.controller_id == player.player_id


def test_food_token_sacrifice_gains_life():
    """Pay 2 mana and sacrifice Food to gain 3 life."""
    from forge2p.game_action_util import create_food_token

    game = build_game()
    player = game.active_player

    food = create_food_token(game, player)
    starting_life = player.life

    # Add mana for the {2} cost
    player.add_mana("W", 2)

    game.action.activate_ability(food, "sacrifice_food", player)

    assert player.life == starting_life + 3
    assert food.zone.zone_type is ZoneType.GRAVEYARD
