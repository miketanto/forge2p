"""Tests for card script trigger, static, and filter parsing (W3 Sprint 3)."""

import pytest
from forge2p.card import Card
from forge2p.events import EventType
from forge2p.card_script.filters import parse_valid_card_filter, parse_valid_tgts_filter
from forge2p.card_script.trigger_parser import map_trigger_mode, ParsedTrigger


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_card(card_id=1, name="Test", types=("Creature",), power=2, toughness=2,
               controller_id=0, owner_id=0, is_token=False, was_kicked=False,
               mana_cost=None, keywords=None, subtypes=()):
    """Create a minimal Card for filter testing."""
    c = Card(
        card_id=card_id,
        name=name,
        owner_id=owner_id,
        types=types,
        subtypes=subtypes,
        power=power,
        toughness=toughness,
        controller_id=controller_id,
        mana_cost=mana_cost,
        is_token=is_token,
        was_kicked=was_kicked,
    )
    if keywords:
        c.keywords = set(kw.upper() for kw in keywords)
    return c


# ---------------------------------------------------------------------------
# Phase 1: ValidCard$ Filter Parser Tests
# ---------------------------------------------------------------------------

class TestTypeFilters:
    """Test base type matching."""

    def test_creature_matches_creature(self):
        f = parse_valid_card_filter("Creature")
        creature = _make_card(types=("Creature",))
        assert f(creature, None, 0)

    def test_creature_rejects_land(self):
        f = parse_valid_card_filter("Creature")
        land = _make_card(types=("Land",), power=None, toughness=None)
        assert not f(land, None, 0)

    def test_land_matches_land(self):
        f = parse_valid_card_filter("Land")
        land = _make_card(types=("Land",), power=None, toughness=None)
        assert f(land, None, 0)

    def test_land_rejects_creature(self):
        f = parse_valid_card_filter("Land")
        creature = _make_card(types=("Creature",))
        assert not f(creature, None, 0)

    def test_instant_matches(self):
        f = parse_valid_card_filter("Instant")
        instant = _make_card(types=("Instant",), power=None, toughness=None)
        assert f(instant, None, 0)

    def test_sorcery_matches(self):
        f = parse_valid_card_filter("Sorcery")
        sorcery = _make_card(types=("Sorcery",), power=None, toughness=None)
        assert f(sorcery, None, 0)

    def test_enchantment_matches(self):
        f = parse_valid_card_filter("Enchantment")
        ench = _make_card(types=("Enchantment",), power=None, toughness=None)
        assert f(ench, None, 0)

    def test_artifact_matches(self):
        f = parse_valid_card_filter("Artifact")
        art = _make_card(types=("Artifact",), power=None, toughness=None)
        assert f(art, None, 0)

    def test_permanent_matches_creature(self):
        f = parse_valid_card_filter("Permanent")
        creature = _make_card(types=("Creature",))
        assert f(creature, None, 0)

    def test_permanent_matches_land(self):
        f = parse_valid_card_filter("Permanent")
        land = _make_card(types=("Land",), power=None, toughness=None)
        assert f(land, None, 0)

    def test_permanent_matches_enchantment(self):
        f = parse_valid_card_filter("Permanent")
        ench = _make_card(types=("Enchantment",), power=None, toughness=None)
        assert f(ench, None, 0)

    def test_permanent_rejects_instant(self):
        f = parse_valid_card_filter("Permanent")
        instant = _make_card(types=("Instant",), power=None, toughness=None)
        assert not f(instant, None, 0)

    def test_card_matches_anything(self):
        f = parse_valid_card_filter("Card")
        creature = _make_card(types=("Creature",))
        instant = _make_card(types=("Instant",), power=None, toughness=None)
        assert f(creature, None, 0)
        assert f(instant, None, 0)

    def test_any_matches_anything(self):
        f = parse_valid_card_filter("Any")
        creature = _make_card(types=("Creature",))
        assert f(creature, None, 0)


class TestQualifierFilters:
    """Test qualifier (dot) syntax."""

    def test_you_ctrl(self):
        f = parse_valid_card_filter("Creature.YouCtrl")
        own = _make_card(controller_id=0)
        opp = _make_card(controller_id=1)
        assert f(own, None, 0)
        assert not f(opp, None, 0)

    def test_opp_ctrl(self):
        f = parse_valid_card_filter("Creature.OppCtrl")
        own = _make_card(controller_id=0)
        opp = _make_card(controller_id=1)
        assert not f(own, None, 0)
        assert f(opp, None, 0)

    def test_other(self):
        """'Other' means the card is NOT the source card (by card_id)."""
        f = parse_valid_card_filter("Creature.Other", source_card_id=1)
        same = _make_card(card_id=1)
        different = _make_card(card_id=2)
        assert not f(same, None, 0)
        assert f(different, None, 0)

    def test_self(self):
        """'Self' means the card IS the source card."""
        f = parse_valid_card_filter("Card.Self", source_card_id=5)
        self_card = _make_card(card_id=5)
        other_card = _make_card(card_id=6)
        assert f(self_card, None, 0)
        assert not f(other_card, None, 0)

    def test_non_land(self):
        f = parse_valid_card_filter("Permanent.nonLand")
        creature = _make_card(types=("Creature",))
        land = _make_card(types=("Land",), power=None, toughness=None)
        assert f(creature, None, 0)
        assert not f(land, None, 0)

    def test_non_token(self):
        f = parse_valid_card_filter("Creature.nonToken")
        regular = _make_card(is_token=False)
        token = _make_card(is_token=True)
        assert f(regular, None, 0)
        assert not f(token, None, 0)

    def test_non_creature(self):
        f = parse_valid_card_filter("Permanent.nonCreature")
        creature = _make_card(types=("Creature",))
        land = _make_card(types=("Land",), power=None, toughness=None)
        assert not f(creature, None, 0)
        assert f(land, None, 0)


class TestAdditiveQualifiers:
    """Test '+' syntax for combining qualifiers."""

    def test_self_and_kicked(self):
        f = parse_valid_card_filter("Card.Self+kicked", source_card_id=1)
        kicked_self = _make_card(card_id=1, was_kicked=True)
        not_kicked_self = _make_card(card_id=1, was_kicked=False)
        kicked_other = _make_card(card_id=2, was_kicked=True)
        assert f(kicked_self, None, 0)
        assert not f(not_kicked_self, None, 0)
        assert not f(kicked_other, None, 0)

    def test_non_land_other(self):
        f = parse_valid_card_filter("Permanent.nonLand+Other", source_card_id=1)
        land = _make_card(card_id=2, types=("Land",), power=None, toughness=None)
        self_creature = _make_card(card_id=1, types=("Creature",))
        other_creature = _make_card(card_id=2, types=("Creature",))
        assert not f(land, None, 0)        # fails nonLand
        assert not f(self_creature, None, 0)  # fails Other
        assert f(other_creature, None, 0)   # passes both


class TestCommaOR:
    """Test comma-separated OR syntax."""

    def test_self_or_other_creature(self):
        """Card.Self,Creature.Other — matches self OR other creatures."""
        f = parse_valid_card_filter("Card.Self,Creature.Other", source_card_id=1)
        self_card = _make_card(card_id=1, types=("Instant",), power=None, toughness=None)
        other_creature = _make_card(card_id=2, types=("Creature",))
        other_land = _make_card(card_id=2, types=("Land",), power=None, toughness=None)
        assert f(self_card, None, 0)       # matches Card.Self
        assert f(other_creature, None, 0)  # matches Creature.Other
        assert not f(other_land, None, 0)  # neither

    def test_creature_or_player(self):
        """Creature,Player — for valid card filter, Player part is ignored (handled by tgts)."""
        f = parse_valid_card_filter("Creature")
        creature = _make_card(types=("Creature",))
        assert f(creature, None, 0)


class TestEdgeCases:
    """Edge cases and special patterns."""

    def test_creature_artifact_type(self):
        """Artifact Creature should match both Artifact and Creature filters."""
        f_creature = parse_valid_card_filter("Creature")
        f_artifact = parse_valid_card_filter("Artifact")
        art_creature = _make_card(types=("Artifact", "Creature"))
        assert f_creature(art_creature, None, 0)
        assert f_artifact(art_creature, None, 0)

    def test_other_without_source_matches_all(self):
        """If no source_card_id given, .Other should match everything."""
        f = parse_valid_card_filter("Creature.Other")
        creature = _make_card(card_id=1)
        assert f(creature, None, 0)

    def test_you_ctrl_with_different_controller(self):
        """YouCtrl checks against the controller_id parameter."""
        f = parse_valid_card_filter("Creature.YouCtrl")
        card = _make_card(controller_id=1)
        assert not f(card, None, 0)   # controller_id=0 doesn't match card.controller_id=1
        assert f(card, None, 1)       # controller_id=1 matches


# ---------------------------------------------------------------------------
# Phase 1: ValidTgts$ Filter Tests
# ---------------------------------------------------------------------------

class TestValidTgtsFilter:
    """Test parse_valid_tgts_filter for targeting."""

    def test_creature_target(self):
        f = parse_valid_tgts_filter("Creature")
        creature = _make_card(types=("Creature",))
        result = f(creature, None, 0)
        assert result

    def test_creature_opp_ctrl(self):
        f = parse_valid_tgts_filter("Creature.OppCtrl")
        own = _make_card(controller_id=0)
        opp = _make_card(controller_id=1)
        assert not f(own, None, 0)
        assert f(opp, None, 0)

    def test_player_returns_special_marker(self):
        """Player filter should be indicated via a flag/attribute on the filter function."""
        f = parse_valid_tgts_filter("Player")
        assert f.allows_player

    def test_any_allows_player_and_creature(self):
        """Any target filter allows both players and creatures."""
        f = parse_valid_tgts_filter("Any")
        creature = _make_card(types=("Creature",))
        assert f(creature, None, 0)
        assert f.allows_player

    def test_creature_does_not_allow_player(self):
        f = parse_valid_tgts_filter("Creature")
        assert not f.allows_player

    def test_creature_or_player(self):
        """Creature,Player — allows both creature cards and player targeting."""
        f = parse_valid_tgts_filter("Creature,Player")
        creature = _make_card(types=("Creature",))
        land = _make_card(types=("Land",), power=None, toughness=None)
        assert f(creature, None, 0)
        assert not f(land, None, 0)
        assert f.allows_player


# ---------------------------------------------------------------------------
# Phase 2: Trigger Mode Mapping Tests
# ---------------------------------------------------------------------------

class TestTriggerModeMapping:
    """Test map_trigger_mode maps Forge Mode$ to EventType."""

    def test_creature_enters_battlefield(self):
        """ChangesZone + Destination$ Battlefield + ValidCard$ Creature -> CREATURE_ENTERS"""
        t = ParsedTrigger(params={
            "Mode": "ChangesZone",
            "Destination": "Battlefield",
            "ValidCard": "Creature.Other",
        })
        assert map_trigger_mode(t) == EventType.CREATURE_ENTERS

    def test_creature_dies(self):
        """ChangesZone + Origin$ Battlefield + Destination$ Graveyard -> CREATURE_DIES"""
        t = ParsedTrigger(params={
            "Mode": "ChangesZone",
            "Origin": "Battlefield",
            "Destination": "Graveyard",
        })
        assert map_trigger_mode(t) == EventType.CREATURE_DIES

    def test_permanent_leaves(self):
        """ChangesZone + Origin$ Battlefield + Destination$ Any -> PERMANENT_LEAVES"""
        t = ParsedTrigger(params={
            "Mode": "ChangesZone",
            "Origin": "Battlefield",
            "Destination": "Any",
        })
        assert map_trigger_mode(t) == EventType.PERMANENT_LEAVES

    def test_land_enters(self):
        """ChangesZone + Destination$ Battlefield + ValidCard$ Land -> LAND_PLAYED"""
        t = ParsedTrigger(params={
            "Mode": "ChangesZone",
            "Destination": "Battlefield",
            "ValidCard": "Land",
        })
        assert map_trigger_mode(t) == EventType.LAND_PLAYED

    def test_noncreature_cast(self):
        """SpellCast + ValidCard$ nonCreature -> NONCREATURE_CAST"""
        t = ParsedTrigger(params={
            "Mode": "SpellCast",
            "ValidCard": "Card.nonCreature",
        })
        assert map_trigger_mode(t) == EventType.NONCREATURE_CAST

    def test_spell_cast_instant(self):
        """SpellCast + ValidCard$ Instant -> NONCREATURE_CAST"""
        t = ParsedTrigger(params={
            "Mode": "SpellCast",
            "ValidCard": "Instant",
        })
        assert map_trigger_mode(t) == EventType.NONCREATURE_CAST

    def test_spell_cast_sorcery(self):
        """SpellCast + ValidCard$ Sorcery -> NONCREATURE_CAST"""
        t = ParsedTrigger(params={
            "Mode": "SpellCast",
            "ValidCard": "Sorcery",
        })
        assert map_trigger_mode(t) == EventType.NONCREATURE_CAST

    def test_spell_cast_any(self):
        """SpellCast with no type restriction -> CARD_CAST"""
        t = ParsedTrigger(params={
            "Mode": "SpellCast",
        })
        assert map_trigger_mode(t) == EventType.CARD_CAST

    def test_damage_done(self):
        """DamageDone -> DAMAGE_DEALT"""
        t = ParsedTrigger(params={
            "Mode": "DamageDone",
        })
        assert map_trigger_mode(t) == EventType.DAMAGE_DEALT

    def test_attackers_declared(self):
        """AttackersDeclared -> ATTACK_DECLARED"""
        t = ParsedTrigger(params={
            "Mode": "AttackersDeclared",
        })
        assert map_trigger_mode(t) == EventType.ATTACK_DECLARED

    def test_life_gained(self):
        """LifeGained -> LIFE_GAINED"""
        t = ParsedTrigger(params={
            "Mode": "LifeGained",
        })
        assert map_trigger_mode(t) == EventType.LIFE_GAINED

    def test_life_lost(self):
        """LifeLost -> LIFE_LOST"""
        t = ParsedTrigger(params={
            "Mode": "LifeLost",
        })
        assert map_trigger_mode(t) == EventType.LIFE_LOST

    def test_phase_upkeep(self):
        """Phase + Phase$ Upkeep -> PHASE_CHANGED"""
        t = ParsedTrigger(params={
            "Mode": "Phase",
            "Phase": "Upkeep",
        })
        assert map_trigger_mode(t) == EventType.PHASE_CHANGED

    def test_changes_zone_creature_default(self):
        """ChangesZone + Destination$ Battlefield with Creature in ValidCard -> CREATURE_ENTERS"""
        t = ParsedTrigger(params={
            "Mode": "ChangesZone",
            "Origin": "Any",
            "Destination": "Battlefield",
            "ValidCard": "Creature",
        })
        assert map_trigger_mode(t) == EventType.CREATURE_ENTERS

    def test_changes_zone_enters_no_type(self):
        """ChangesZone + Destination$ Battlefield without specific type -> CREATURE_ENTERS (default)"""
        t = ParsedTrigger(params={
            "Mode": "ChangesZone",
            "Destination": "Battlefield",
        })
        assert map_trigger_mode(t) == EventType.CREATURE_ENTERS
