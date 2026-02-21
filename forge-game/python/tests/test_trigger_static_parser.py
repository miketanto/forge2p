"""Tests for card script trigger, static, and filter parsing (W3 Sprint 3)."""

import pytest
from forge2p.card import Card
from forge2p.events import EventType, Event
from forge2p.zone import ZoneType
from forge2p.card_script.filters import parse_valid_card_filter, parse_valid_tgts_filter
from forge2p.card_script.trigger_parser import (
    map_trigger_mode, build_trigger_condition, build_trigger_effect,
    register_card_triggers, ParsedTrigger,
)
from forge2p.card_script.static_parser import (
    build_static_effect, register_card_statics, ParsedStatic,
)
from forge2p.card_script.trigger_parser import (
    build_replacement_effect, register_card_replacements, ParsedReplacement,
)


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


# ---------------------------------------------------------------------------
# Phase 3: Trigger Condition Builder Tests
# ---------------------------------------------------------------------------

class TestBuildTriggerCondition:
    """Test build_trigger_condition creates correct predicates from trigger params."""

    def test_soul_warden_other_creature_enters(self):
        """Soul Warden: fires when another creature enters, not self."""
        source = _make_card(card_id=10, name="Soul Warden")
        parsed = ParsedTrigger(params={
            "Mode": "ChangesZone",
            "Destination": "Battlefield",
            "ValidCard": "Creature.Other",
            "TriggerZones": "Battlefield",
        })
        condition = build_trigger_condition(parsed, source)

        # Another creature enters — should trigger
        event_other = Event(EventType.CREATURE_ENTERS, {
            "card_id": 20, "card_name": "Grizzly Bears", "controller_id": 0,
        })
        assert condition(event_other)

        # Self enters — should NOT trigger (Other excludes self)
        event_self = Event(EventType.CREATURE_ENTERS, {
            "card_id": 10, "card_name": "Soul Warden", "controller_id": 0,
        })
        assert not condition(event_self)

    def test_blood_artist_any_creature_dies(self):
        """Blood Artist: fires when any creature (self or other) dies."""
        source = _make_card(card_id=10, name="Blood Artist")
        parsed = ParsedTrigger(params={
            "Mode": "ChangesZone",
            "Origin": "Battlefield",
            "Destination": "Graveyard",
            "ValidCard": "Creature",
            "TriggerZones": "Battlefield",
        })
        condition = build_trigger_condition(parsed, source)

        # Any creature dies — should trigger
        event = Event(EventType.CREATURE_DIES, {
            "card_id": 20, "card_name": "Bear", "controller_id": 0,
        })
        assert condition(event)

        # Self dies — should also trigger (no .Other qualifier)
        event_self = Event(EventType.CREATURE_DIES, {
            "card_id": 10, "card_name": "Blood Artist", "controller_id": 0,
        })
        assert condition(event_self)

    def test_goblin_bushwhacker_self_enters_kicked(self):
        """Goblin Bushwhacker: fires when self enters AND was kicked."""
        source = _make_card(card_id=10, name="Goblin Bushwhacker", was_kicked=True)
        parsed = ParsedTrigger(params={
            "Mode": "ChangesZone",
            "Destination": "Battlefield",
            "ValidCard": "Card.Self+kicked",
            "TriggerZones": "Battlefield",
        })
        condition = build_trigger_condition(parsed, source)

        # Self enters (and was kicked) — should trigger
        event_self = Event(EventType.CREATURE_ENTERS, {
            "card_id": 10, "card_name": "Goblin Bushwhacker", "controller_id": 0,
        })
        assert condition(event_self)

        # Other creature enters — should NOT trigger
        event_other = Event(EventType.CREATURE_ENTERS, {
            "card_id": 20, "card_name": "Bear", "controller_id": 0,
        })
        assert not condition(event_other)

    def test_goblin_bushwhacker_not_kicked(self):
        """Goblin Bushwhacker: does NOT fire when self enters but was NOT kicked."""
        source = _make_card(card_id=10, name="Goblin Bushwhacker", was_kicked=False)
        parsed = ParsedTrigger(params={
            "Mode": "ChangesZone",
            "Destination": "Battlefield",
            "ValidCard": "Card.Self+kicked",
            "TriggerZones": "Battlefield",
        })
        condition = build_trigger_condition(parsed, source)

        # Self enters but wasn't kicked — should NOT trigger
        event_self = Event(EventType.CREATURE_ENTERS, {
            "card_id": 10, "card_name": "Goblin Bushwhacker", "controller_id": 0,
        })
        assert not condition(event_self)

    def test_landfall_land_enters(self):
        """Landfall: fires when a land enters the battlefield under your control."""
        source = _make_card(card_id=10, name="Scythe Leopard", controller_id=0)
        parsed = ParsedTrigger(params={
            "Mode": "ChangesZone",
            "Destination": "Battlefield",
            "ValidCard": "Land.YouCtrl",
            "TriggerZones": "Battlefield",
        })
        condition = build_trigger_condition(parsed, source)

        # Your land enters — should trigger
        event = Event(EventType.LAND_PLAYED, {
            "card_id": 20, "card_name": "Forest", "controller_id": 0,
        })
        assert condition(event)

        # Opponent's land enters — should NOT trigger
        event_opp = Event(EventType.LAND_PLAYED, {
            "card_id": 21, "card_name": "Mountain", "controller_id": 1,
        })
        assert not condition(event_opp)

    def test_prowess_noncreature_cast(self):
        """Prowess: fires when you cast a noncreature spell."""
        source = _make_card(card_id=10, name="Monastery Swiftspear", controller_id=0)
        parsed = ParsedTrigger(params={
            "Mode": "SpellCast",
            "ValidCard": "Card.nonCreature",
            "TriggerZones": "Battlefield",
        })
        condition = build_trigger_condition(parsed, source)

        # You cast a noncreature spell — should trigger
        event = Event(EventType.NONCREATURE_CAST, {
            "card_id": 30, "card_name": "Lightning Bolt", "controller_id": 0,
        })
        assert condition(event)

    def test_condition_no_valid_card_matches_any(self):
        """If no ValidCard$ specified, condition matches any event of the right type."""
        source = _make_card(card_id=10)
        parsed = ParsedTrigger(params={
            "Mode": "DamageDone",
        })
        condition = build_trigger_condition(parsed, source)

        event = Event(EventType.DAMAGE_DEALT, {
            "card_id": 20, "amount": 3,
        })
        assert condition(event)


# ---------------------------------------------------------------------------
# Phase 4: Trigger Effect Builder + Registration Tests
# ---------------------------------------------------------------------------

class TestBuildTriggerEffect:
    """Test build_trigger_effect creates callable effects from trigger params."""

    def test_effect_calls_resolver_with_svar(self):
        """Execute$ references an SVar; effect should call the resolver with it."""
        source = _make_card(card_id=10, name="Soul Warden", controller_id=0)
        parsed = ParsedTrigger(params={
            "Mode": "ChangesZone",
            "Execute": "TrigGainLife",
        })
        svars = {"TrigGainLife": "DB$ GainLife | Defined$ You | LifeAmount$ 1"}

        # Track resolver calls
        calls = []
        def mock_resolver(db_string, src_card, game, event):
            calls.append((db_string, src_card.name, event.type))

        effect = build_trigger_effect(parsed, svars, source, None, effect_resolver=mock_resolver)

        event = Event(EventType.CREATURE_ENTERS, {
            "card_id": 20, "card_name": "Bear", "controller_id": 0,
        })
        effect(event)

        assert len(calls) == 1
        assert calls[0][0] == "DB$ GainLife | Defined$ You | LifeAmount$ 1"
        assert calls[0][1] == "Soul Warden"

    def test_effect_without_execute_is_noop(self):
        """If no Execute$ param, effect should be a no-op."""
        source = _make_card(card_id=10)
        parsed = ParsedTrigger(params={"Mode": "DamageDone"})
        effect = build_trigger_effect(parsed, {}, source, None)
        # Should not raise
        event = Event(EventType.DAMAGE_DEALT, {"card_id": 20, "amount": 3})
        effect(event)


class TestRegisterCardTriggers:
    """Test register_card_triggers wires T: lines into the TriggerHandler."""

    def test_register_single_trigger(self):
        """Register a single trigger from parsed data."""
        from forge2p.trigger import TriggerHandler

        handler = TriggerHandler()
        source = _make_card(card_id=10, name="Soul Warden", controller_id=0)

        triggers_data = [
            ParsedTrigger(params={
                "Mode": "ChangesZone",
                "Destination": "Battlefield",
                "ValidCard": "Creature.Other",
                "TriggerZones": "Battlefield",
                "Execute": "TrigGainLife",
            }),
        ]
        svars = {"TrigGainLife": "DB$ GainLife | Defined$ You | LifeAmount$ 1"}

        calls = []
        def mock_resolver(db_string, src_card, game, event):
            calls.append(db_string)

        triggers = register_card_triggers(
            source, triggers_data, svars, handler, None, effect_resolver=mock_resolver,
        )

        assert len(triggers) == 1
        assert triggers[0].event_type == EventType.CREATURE_ENTERS

        # Dispatch an event — should fire the trigger
        event = Event(EventType.CREATURE_ENTERS, {
            "card_id": 20, "card_name": "Bear", "controller_id": 0,
        })
        handler.dispatch(event)
        assert len(calls) == 1

    def test_register_does_not_fire_for_self(self):
        """Soul Warden trigger should not fire when Soul Warden itself enters."""
        from forge2p.trigger import TriggerHandler

        handler = TriggerHandler()
        source = _make_card(card_id=10, name="Soul Warden", controller_id=0)

        triggers_data = [
            ParsedTrigger(params={
                "Mode": "ChangesZone",
                "Destination": "Battlefield",
                "ValidCard": "Creature.Other",
                "TriggerZones": "Battlefield",
                "Execute": "TrigGainLife",
            }),
        ]
        svars = {"TrigGainLife": "DB$ GainLife | Defined$ You | LifeAmount$ 1"}

        calls = []
        def mock_resolver(db_string, src_card, game, event):
            calls.append(db_string)

        register_card_triggers(
            source, triggers_data, svars, handler, None, effect_resolver=mock_resolver,
        )

        # Self enters — should NOT trigger
        event_self = Event(EventType.CREATURE_ENTERS, {
            "card_id": 10, "card_name": "Soul Warden", "controller_id": 0,
        })
        handler.dispatch(event_self)
        assert len(calls) == 0

    def test_unregister_triggers(self):
        """Returned triggers can be unregistered from the handler."""
        from forge2p.trigger import TriggerHandler

        handler = TriggerHandler()
        source = _make_card(card_id=10, name="Soul Warden", controller_id=0)

        triggers_data = [
            ParsedTrigger(params={
                "Mode": "ChangesZone",
                "Destination": "Battlefield",
                "ValidCard": "Creature.Other",
                "Execute": "TrigGainLife",
            }),
        ]
        svars = {"TrigGainLife": "DB$ GainLife | Defined$ You | LifeAmount$ 1"}

        calls = []
        def mock_resolver(db_string, src_card, game, event):
            calls.append(db_string)

        triggers = register_card_triggers(
            source, triggers_data, svars, handler, None, effect_resolver=mock_resolver,
        )

        # Unregister
        for t in triggers:
            handler.unregister(t)

        # Dispatch — should NOT fire
        event = Event(EventType.CREATURE_ENTERS, {
            "card_id": 20, "card_name": "Bear", "controller_id": 0,
        })
        handler.dispatch(event)
        assert len(calls) == 0


# ---------------------------------------------------------------------------
# Phase 5: Static Effect Parser Tests
# ---------------------------------------------------------------------------

class TestBuildStaticEffect:
    """Test build_static_effect creates BoundStaticEffect from parsed S: lines."""

    def test_glorious_anthem_pump(self):
        """Glorious Anthem: Creatures you control get +1/+1."""
        source = _make_card(card_id=100, name="Glorious Anthem",
                           types=("Enchantment",), power=None, toughness=None,
                           controller_id=0)
        parsed = ParsedStatic(params={
            "Mode": "Continuous",
            "Affected": "Creature.YouCtrl",
            "AddPower": "1",
            "AddToughness": "1",
        })

        # Create some creatures
        own_creature = _make_card(card_id=1, name="Bear", controller_id=0, power=2, toughness=2)
        opp_creature = _make_card(card_id=2, name="Opp Bear", controller_id=1, power=2, toughness=2)
        own_land = _make_card(card_id=3, name="Forest", types=("Land",), power=None, toughness=None,
                             controller_id=0)

        all_cards = [own_creature, opp_creature, own_land]

        bound = build_static_effect(parsed, source, all_cards)
        assert bound is not None

        # Apply — should modify own creature only
        bound.apply()
        assert own_creature.power == 3  # 2 + 1
        assert own_creature.toughness == 3
        assert opp_creature.power == 2  # unchanged
        assert opp_creature.toughness == 2

    def test_add_keyword(self):
        """Static effect that grants a keyword to affected creatures."""
        source = _make_card(card_id=100, name="Archetype of Courage",
                           types=("Enchantment", "Creature"), power=2, toughness=2,
                           controller_id=0)
        parsed = ParsedStatic(params={
            "Mode": "Continuous",
            "Affected": "Creature.YouCtrl",
            "AddKeyword": "First Strike",
        })

        creature = _make_card(card_id=1, name="Bear", controller_id=0)
        bound = build_static_effect(parsed, source, [creature])
        bound.apply()
        assert creature.has_keyword("FIRST STRIKE")

    def test_pump_only_affects_matching(self):
        """Static effect should only pump matching cards."""
        source = _make_card(card_id=100, name="Lord", types=("Creature",),
                           controller_id=0)
        parsed = ParsedStatic(params={
            "Mode": "Continuous",
            "Affected": "Creature.YouCtrl+Other",
            "AddPower": "1",
            "AddToughness": "1",
        })

        other_own = _make_card(card_id=1, name="Bear", controller_id=0)
        self_creature = _make_card(card_id=100, name="Lord", controller_id=0)
        opp = _make_card(card_id=2, name="Opp Bear", controller_id=1)

        bound = build_static_effect(parsed, source, [other_own, self_creature, opp])
        bound.apply()
        assert other_own.power == 3  # pumped
        assert self_creature.power == 2  # not pumped (self = Other excludes)
        assert opp.power == 2  # not pumped (OppCtrl)


class TestRegisterCardStatics:
    """Test register_card_statics wires S: lines into StaticEffects."""

    def test_register_and_apply(self):
        """Register a static effect and apply all."""
        from forge2p.static_effects import StaticEffects

        static_effects = StaticEffects()
        source = _make_card(card_id=100, name="Anthem", types=("Enchantment",),
                           power=None, toughness=None, controller_id=0)

        statics_data = [
            ParsedStatic(params={
                "Mode": "Continuous",
                "Affected": "Creature.YouCtrl",
                "AddPower": "2",
                "AddToughness": "2",
            }),
        ]

        creature = _make_card(card_id=1, name="Bear", controller_id=0)
        all_cards = [creature]

        effects = register_card_statics(source, statics_data, static_effects, all_cards)
        assert len(effects) == 1

        static_effects.apply_all()
        assert creature.power == 4  # 2 + 2
        assert creature.toughness == 4

    def test_unregister(self):
        """Returned effects can be removed from StaticEffects."""
        from forge2p.static_effects import StaticEffects

        static_effects = StaticEffects()
        source = _make_card(card_id=100, name="Anthem", types=("Enchantment",),
                           power=None, toughness=None, controller_id=0)

        statics_data = [
            ParsedStatic(params={
                "Mode": "Continuous",
                "Affected": "Creature.YouCtrl",
                "AddPower": "1",
            }),
        ]

        creature = _make_card(card_id=1, name="Bear", controller_id=0)
        effects = register_card_statics(source, statics_data, static_effects, [creature])

        # Remove the effect
        for e in effects:
            static_effects.remove(e)

        # Reset creature stats and apply — should not change
        creature.power = 2
        static_effects.apply_all()
        assert creature.power == 2  # unchanged


# ---------------------------------------------------------------------------
# Phase 6: Replacement Effect Parser Tests
# ---------------------------------------------------------------------------

class TestBuildReplacementEffect:
    """Test build_replacement_effect creates ReplacementEffect from R: params."""

    def test_exile_instead_of_graveyard(self):
        """R: Event$ Moved | Destination$ Graveyard | ReplaceWith$ ExileInstead"""
        from forge2p.replacement import ReplacementEffect

        source = _make_card(card_id=100, name="Rest in Peace",
                           types=("Enchantment",), power=None, toughness=None,
                           controller_id=0)
        parsed = ParsedReplacement(params={
            "Event": "Moved",
            "Destination": "Graveyard",
            "ReplaceWith": "ExileInstead",
            "ValidCard": "Card",
        })

        effect = build_replacement_effect(parsed, source)
        assert isinstance(effect, ReplacementEffect)

        # Test predicate: matches a card moving to graveyard
        event_to_gy = Event(EventType.CARD_MOVED, {
            "card_id": 20, "from": "BATTLEFIELD", "to": "GRAVEYARD", "cause": "destroy",
        })
        assert effect.predicate(event_to_gy)

        # Test predicate: does NOT match a card moving to hand
        event_to_hand = Event(EventType.CARD_MOVED, {
            "card_id": 20, "from": "LIBRARY", "to": "HAND", "cause": "draw",
        })
        assert not effect.predicate(event_to_hand)

    def test_replacement_handler_modifies_event(self):
        """Replacement effect's handler should modify the event destination."""
        from forge2p.replacement import ReplacementEffect

        source = _make_card(card_id=100, name="Rest in Peace",
                           types=("Enchantment",), power=None, toughness=None,
                           controller_id=0)
        parsed = ParsedReplacement(params={
            "Event": "Moved",
            "Destination": "Graveyard",
            "ReplaceWith": "ExileInstead",
            "ValidCard": "Card",
        })

        effect = build_replacement_effect(parsed, source)
        event = Event(EventType.CARD_MOVED, {
            "card_id": 20, "from": "BATTLEFIELD", "to": "GRAVEYARD", "cause": "destroy",
        })

        # Handler should replace destination with EXILE
        modified = effect.handler(event)
        assert modified.payload["to"] == "EXILE"


class TestRegisterCardReplacements:
    """Test register_card_replacements wires R: lines into ReplacementHandler."""

    def test_register_and_apply(self):
        from forge2p.replacement import ReplacementHandler

        handler = ReplacementHandler()
        source = _make_card(card_id=100, name="Rest in Peace",
                           types=("Enchantment",), power=None, toughness=None,
                           controller_id=0)

        replacements_data = [
            ParsedReplacement(params={
                "Event": "Moved",
                "Destination": "Graveyard",
                "ReplaceWith": "ExileInstead",
                "ValidCard": "Card",
            }),
        ]

        effects = register_card_replacements(source, replacements_data, handler)
        assert len(effects) == 1

        # Apply — should modify destination
        event = Event(EventType.CARD_MOVED, {
            "card_id": 20, "from": "BATTLEFIELD", "to": "GRAVEYARD", "cause": "destroy",
        })
        modified = handler.apply(event)
        assert modified.payload["to"] == "EXILE"

    def test_unregister(self):
        from forge2p.replacement import ReplacementHandler

        handler = ReplacementHandler()
        source = _make_card(card_id=100, name="Rest in Peace",
                           types=("Enchantment",), power=None, toughness=None,
                           controller_id=0)

        replacements_data = [
            ParsedReplacement(params={
                "Event": "Moved",
                "Destination": "Graveyard",
                "ReplaceWith": "ExileInstead",
                "ValidCard": "Card",
            }),
        ]

        effects = register_card_replacements(source, replacements_data, handler)
        for e in effects:
            handler.remove(e)

        # After removal, event should pass through unchanged
        event = Event(EventType.CARD_MOVED, {
            "card_id": 20, "from": "BATTLEFIELD", "to": "GRAVEYARD", "cause": "destroy",
        })
        result = handler.apply(event)
        assert result.payload["to"] == "GRAVEYARD"


# ---------------------------------------------------------------------------
# Phase 7: Comprehensive Integration Tests
# ---------------------------------------------------------------------------

class TestIntegrationSoulWarden:
    """End-to-end: Soul Warden from script data."""

    def test_soul_warden_full_pipeline(self):
        """Parse Soul Warden trigger data → register → creature enters → effect fires."""
        from forge2p.trigger import TriggerHandler

        handler = TriggerHandler()
        soul_warden = _make_card(card_id=10, name="Soul Warden", controller_id=0)

        # Soul Warden's T: line data
        triggers = [ParsedTrigger(params={
            "Mode": "ChangesZone",
            "Origin": "Any",
            "Destination": "Battlefield",
            "ValidCard": "Creature.Other",
            "TriggerZones": "Battlefield",
            "Execute": "TrigGainLife",
            "TriggerDescription": "Whenever another creature enters, you gain 1 life.",
        })]
        svars = {"TrigGainLife": "DB$ GainLife | Defined$ You | LifeAmount$ 1"}

        # Track effect calls
        effect_calls = []
        def resolver(db_str, src, game, event):
            effect_calls.append({"db": db_str, "source": src.name, "event_card": event.payload.get("card_name")})

        registered = register_card_triggers(
            soul_warden, triggers, svars, handler, None, effect_resolver=resolver,
        )
        assert len(registered) == 1

        # Another creature enters — trigger fires
        handler.dispatch(Event(EventType.CREATURE_ENTERS, {
            "card_id": 20, "card_name": "Grizzly Bears", "controller_id": 0,
        }))
        assert len(effect_calls) == 1
        assert effect_calls[0]["db"] == "DB$ GainLife | Defined$ You | LifeAmount$ 1"
        assert effect_calls[0]["source"] == "Soul Warden"
        assert effect_calls[0]["event_card"] == "Grizzly Bears"

        # Soul Warden itself enters — trigger does NOT fire
        handler.dispatch(Event(EventType.CREATURE_ENTERS, {
            "card_id": 10, "card_name": "Soul Warden", "controller_id": 0,
        }))
        assert len(effect_calls) == 1  # still 1, didn't fire again

    def test_soul_warden_multiple_creatures(self):
        """Soul Warden triggers for each creature that enters."""
        from forge2p.trigger import TriggerHandler

        handler = TriggerHandler()
        soul_warden = _make_card(card_id=10, name="Soul Warden", controller_id=0)

        triggers = [ParsedTrigger(params={
            "Mode": "ChangesZone",
            "Destination": "Battlefield",
            "ValidCard": "Creature.Other",
            "Execute": "TrigGainLife",
        })]
        svars = {"TrigGainLife": "DB$ GainLife | Defined$ You | LifeAmount$ 1"}

        calls = []
        register_card_triggers(
            soul_warden, triggers, svars, handler, None,
            effect_resolver=lambda db, src, g, e: calls.append(1),
        )

        # 3 creatures enter
        for i in range(3):
            handler.dispatch(Event(EventType.CREATURE_ENTERS, {
                "card_id": 20 + i, "card_name": f"Bear {i}", "controller_id": 0,
            }))
        assert len(calls) == 3


class TestIntegrationBloodArtist:
    """End-to-end: Blood Artist from script data."""

    def test_blood_artist_any_creature_dies(self):
        """Blood Artist triggers when any creature dies (self or other)."""
        from forge2p.trigger import TriggerHandler

        handler = TriggerHandler()
        blood_artist = _make_card(card_id=10, name="Blood Artist", controller_id=0)

        triggers = [ParsedTrigger(params={
            "Mode": "ChangesZone",
            "Origin": "Battlefield",
            "Destination": "Graveyard",
            "ValidCard": "Creature",
            "TriggerZones": "Battlefield",
            "Execute": "TrigDrainLife",
        })]
        svars = {"TrigDrainLife": "DB$ LoseLife | Defined$ Opponent | LifeAmount$ 1"}

        calls = []
        register_card_triggers(
            blood_artist, triggers, svars, handler, None,
            effect_resolver=lambda db, src, g, e: calls.append(e.payload.get("card_name")),
        )

        # Another creature dies
        handler.dispatch(Event(EventType.CREATURE_DIES, {
            "card_id": 20, "card_name": "Bear", "controller_id": 0,
        }))
        assert len(calls) == 1
        assert calls[0] == "Bear"

        # Blood Artist itself dies
        handler.dispatch(Event(EventType.CREATURE_DIES, {
            "card_id": 10, "card_name": "Blood Artist", "controller_id": 0,
        }))
        assert len(calls) == 2
        assert calls[1] == "Blood Artist"


class TestIntegrationGloriousAnthem:
    """End-to-end: Glorious Anthem static effect from script data."""

    def test_anthem_pumps_your_creatures(self):
        """Glorious Anthem: all your creatures get +1/+1."""
        from forge2p.static_effects import StaticEffects

        static_effects = StaticEffects()
        anthem = _make_card(card_id=100, name="Glorious Anthem",
                           types=("Enchantment",), power=None, toughness=None,
                           controller_id=0)

        statics = [ParsedStatic(params={
            "Mode": "Continuous",
            "Affected": "Creature.YouCtrl",
            "AddPower": "1",
            "AddToughness": "1",
            "Description": "Creatures you control get +1/+1.",
        })]

        bear1 = _make_card(card_id=1, name="Bear", controller_id=0, power=2, toughness=2)
        bear2 = _make_card(card_id=2, name="Bear 2", controller_id=0, power=3, toughness=3)
        opp_bear = _make_card(card_id=3, name="Opp Bear", controller_id=1, power=2, toughness=2)
        all_cards = [bear1, bear2, opp_bear]

        register_card_statics(anthem, statics, static_effects, all_cards)
        static_effects.apply_all()

        assert bear1.power == 3 and bear1.toughness == 3
        assert bear2.power == 4 and bear2.toughness == 4
        assert opp_bear.power == 2 and opp_bear.toughness == 2  # unaffected


class TestIntegrationProwess:
    """End-to-end: Prowess trigger from script data."""

    def test_prowess_triggers_on_noncreature(self):
        """Prowess: whenever you cast a noncreature spell, this creature gets +1/+1 until EOT."""
        from forge2p.trigger import TriggerHandler

        handler = TriggerHandler()
        swiftspear = _make_card(card_id=10, name="Monastery Swiftspear", controller_id=0)

        triggers = [ParsedTrigger(params={
            "Mode": "SpellCast",
            "ValidCard": "Card.nonCreature",
            "TriggerZones": "Battlefield",
            "Execute": "TrigProwess",
        })]
        svars = {"TrigProwess": "DB$ Pump | Defined$ Self | NumAtt$ 1 | NumDef$ 1"}

        calls = []
        register_card_triggers(
            swiftspear, triggers, svars, handler, None,
            effect_resolver=lambda db, src, g, e: calls.append(db),
        )

        # Cast a noncreature spell
        handler.dispatch(Event(EventType.NONCREATURE_CAST, {
            "card_id": 30, "card_name": "Lightning Bolt", "controller_id": 0,
        }))
        assert len(calls) == 1
        assert "Pump" in calls[0]


class TestIntegrationBushwhacker:
    """End-to-end: Goblin Bushwhacker kicked ETB from script data."""

    def test_bushwhacker_kicked_enters(self):
        """When Goblin Bushwhacker enters kicked, pump your creatures."""
        from forge2p.trigger import TriggerHandler

        handler = TriggerHandler()
        bushwhacker = _make_card(card_id=10, name="Goblin Bushwhacker",
                                controller_id=0, was_kicked=True)

        triggers = [ParsedTrigger(params={
            "Mode": "ChangesZone",
            "Destination": "Battlefield",
            "ValidCard": "Card.Self+kicked",
            "TriggerZones": "Battlefield",
            "Execute": "TrigPump",
        })]
        svars = {"TrigPump": "DB$ PumpAll | ValidTgts$ Creature.YouCtrl | NumAtt$ 1 | NumDef$ 0"}

        calls = []
        register_card_triggers(
            bushwhacker, triggers, svars, handler, None,
            effect_resolver=lambda db, src, g, e: calls.append(db),
        )

        # Self enters kicked
        handler.dispatch(Event(EventType.CREATURE_ENTERS, {
            "card_id": 10, "card_name": "Goblin Bushwhacker", "controller_id": 0,
        }))
        assert len(calls) == 1
        assert "PumpAll" in calls[0]

    def test_bushwhacker_not_kicked_no_trigger(self):
        """When Goblin Bushwhacker enters NOT kicked, no pump."""
        from forge2p.trigger import TriggerHandler

        handler = TriggerHandler()
        bushwhacker = _make_card(card_id=10, name="Goblin Bushwhacker",
                                controller_id=0, was_kicked=False)

        triggers = [ParsedTrigger(params={
            "Mode": "ChangesZone",
            "Destination": "Battlefield",
            "ValidCard": "Card.Self+kicked",
            "Execute": "TrigPump",
        })]
        svars = {"TrigPump": "DB$ PumpAll | ValidTgts$ Creature.YouCtrl | NumAtt$ 1 | NumDef$ 0"}

        calls = []
        register_card_triggers(
            bushwhacker, triggers, svars, handler, None,
            effect_resolver=lambda db, src, g, e: calls.append(1),
        )

        handler.dispatch(Event(EventType.CREATURE_ENTERS, {
            "card_id": 10, "card_name": "Goblin Bushwhacker", "controller_id": 0,
        }))
        assert len(calls) == 0  # not kicked, no trigger
