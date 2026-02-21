"""Tests for the card script parser (W1 Sprint 3)."""

import pytest

from forge2p.card_script.parser import (
    CardScript,
    ParsedAbility,
    ParsedReplacement,
    ParsedStatic,
    ParsedTrigger,
    parse_card_script,
    parse_type_line,
)


# ── Phase 1: DataClass Construction ──────────────────────────────────────────


class TestParsedAbility:
    def test_construct_spell_ability(self):
        ab = ParsedAbility(
            record_type="SP",
            api_type="DealDamage",
            params={"ValidTgts": "Any", "NumDmg": "3"},
        )
        assert ab.record_type == "SP"
        assert ab.api_type == "DealDamage"
        assert ab.params["NumDmg"] == "3"

    def test_construct_activated_ability(self):
        ab = ParsedAbility(
            record_type="AB",
            api_type="Mana",
            params={"Produced": "G", "SpellDescription": "Add {G}."},
        )
        assert ab.record_type == "AB"
        assert ab.api_type == "Mana"
        assert ab.params["Produced"] == "G"

    def test_frozen(self):
        ab = ParsedAbility(record_type="SP", api_type="Pump")
        with pytest.raises(AttributeError):
            ab.record_type = "AB"  # type: ignore[misc]


class TestParsedTrigger:
    def test_construct_trigger(self):
        trig = ParsedTrigger(
            mode="ChangesZone",
            execute="TrigGainLife",
            description="Whenever a creature enters, gain 1 life.",
            params={"Origin": "Any", "Destination": "Battlefield", "ValidCard": "Creature.Other"},
        )
        assert trig.mode == "ChangesZone"
        assert trig.execute == "TrigGainLife"
        assert trig.params["ValidCard"] == "Creature.Other"

    def test_frozen(self):
        trig = ParsedTrigger(mode="SpellCast", execute="TrigDmg")
        with pytest.raises(AttributeError):
            trig.mode = "Attacks"  # type: ignore[misc]


class TestParsedStatic:
    def test_construct_static(self):
        s = ParsedStatic(
            mode="Continuous",
            description="Creatures you control get +1/+1.",
            params={"Affected": "Creature.YouCtrl", "AddPower": "1", "AddToughness": "1"},
        )
        assert s.mode == "Continuous"
        assert s.params["AddPower"] == "1"

    def test_frozen(self):
        s = ParsedStatic(mode="Continuous")
        with pytest.raises(AttributeError):
            s.mode = "Prevention"  # type: ignore[misc]


class TestParsedReplacement:
    def test_construct_replacement(self):
        r = ParsedReplacement(
            event="Moved",
            description="If a card would go to graveyard, exile it instead.",
            params={"ValidCard": "Card", "Destination": "Graveyard", "ReplaceWith": "ExileInstead"},
        )
        assert r.event == "Moved"
        assert r.params["ReplaceWith"] == "ExileInstead"

    def test_frozen(self):
        r = ParsedReplacement(event="DamageDone")
        with pytest.raises(AttributeError):
            r.event = "Moved"  # type: ignore[misc]


class TestCardScript:
    def test_construct_minimal(self):
        cs = CardScript(name="Grizzly Bears")
        assert cs.name == "Grizzly Bears"
        assert cs.mana_cost is None
        assert cs.types == ()
        assert cs.subtypes == ()
        assert cs.pt is None
        assert cs.keywords == frozenset()
        assert cs.keyword_params == {}
        assert cs.abilities == ()
        assert cs.triggers == ()
        assert cs.statics == ()
        assert cs.replacements == ()
        assert cs.svars == {}
        assert cs.oracle == ""
        assert cs.loyalty is None
        assert cs.deck_has is None

    def test_construct_creature(self):
        cs = CardScript(
            name="Grizzly Bears",
            mana_cost="1 G",
            types=("Creature",),
            subtypes=("Bear",),
            pt=(2, 2),
            oracle="",
        )
        assert cs.mana_cost == "1 G"
        assert cs.types == ("Creature",)
        assert cs.subtypes == ("Bear",)
        assert cs.pt == (2, 2)

    def test_construct_full(self):
        ab = ParsedAbility(record_type="SP", api_type="DealDamage", params={"NumDmg": "3"})
        trig = ParsedTrigger(mode="ChangesZone", execute="TrigGain")
        stat = ParsedStatic(mode="Continuous")
        repl = ParsedReplacement(event="Moved")
        cs = CardScript(
            name="Test Card",
            mana_cost="2 W W",
            types=("Creature",),
            subtypes=("Human", "Wizard"),
            pt=(4, 4),
            keywords=frozenset({"Flying", "Vigilance"}),
            keyword_params={"Kicker": "R"},
            abilities=(ab,),
            triggers=(trig,),
            statics=(stat,),
            replacements=(repl,),
            svars={"TrigGain": "DB$ GainLife | LifeAmount$ 1"},
            oracle="Test oracle text.",
            loyalty=None,
            deck_has="Ability$Sacrifice",
        )
        assert cs.name == "Test Card"
        assert "Flying" in cs.keywords
        assert "Vigilance" in cs.keywords
        assert cs.keyword_params["Kicker"] == "R"
        assert len(cs.abilities) == 1
        assert cs.abilities[0].api_type == "DealDamage"
        assert len(cs.triggers) == 1
        assert len(cs.statics) == 1
        assert len(cs.replacements) == 1
        assert cs.svars["TrigGain"] == "DB$ GainLife | LifeAmount$ 1"

    def test_frozen(self):
        cs = CardScript(name="Test")
        with pytest.raises(AttributeError):
            cs.name = "Other"  # type: ignore[misc]


# ── Phase 2: Base Field Parser ───────────────────────────────────────────────


class TestParseTypeLine:
    def test_creature_with_subtypes(self):
        types, subtypes = parse_type_line("Creature Human Wizard")
        assert types == ("Creature",)
        assert subtypes == ("Human", "Wizard")

    def test_instant(self):
        types, subtypes = parse_type_line("Instant")
        assert types == ("Instant",)
        assert subtypes == ()

    def test_land(self):
        types, subtypes = parse_type_line("Land")
        assert types == ("Land",)
        assert subtypes == ()

    def test_basic_land(self):
        types, subtypes = parse_type_line("Basic Land Forest")
        assert types == ("Land",)
        assert subtypes == ("Forest",)

    def test_legendary_creature(self):
        types, subtypes = parse_type_line("Legendary Creature Angel")
        assert types == ("Creature",)
        assert subtypes == ("Angel",)

    def test_artifact_creature(self):
        types, subtypes = parse_type_line("Artifact Creature Golem")
        assert types == ("Artifact", "Creature")
        assert subtypes == ("Golem",)

    def test_enchantment_aura(self):
        types, subtypes = parse_type_line("Enchantment Aura")
        assert types == ("Enchantment",)
        assert subtypes == ("Aura",)


class TestParseHeaderFields:
    """Test parsing real Forge card script header fields."""

    GRIZZLY_BEARS = """\
Name:Grizzly Bears
ManaCost:1 G
Types:Creature Bear
PT:2/2
Oracle:Grizzly Bears is a simple 2/2 for 1G.
"""

    def test_grizzly_bears_name(self):
        cs = parse_card_script(self.GRIZZLY_BEARS)
        assert cs.name == "Grizzly Bears"

    def test_grizzly_bears_mana_cost(self):
        cs = parse_card_script(self.GRIZZLY_BEARS)
        assert cs.mana_cost == "1 G"

    def test_grizzly_bears_types(self):
        cs = parse_card_script(self.GRIZZLY_BEARS)
        assert cs.types == ("Creature",)
        assert cs.subtypes == ("Bear",)

    def test_grizzly_bears_pt(self):
        cs = parse_card_script(self.GRIZZLY_BEARS)
        assert cs.pt == (2, 2)

    def test_grizzly_bears_oracle(self):
        cs = parse_card_script(self.GRIZZLY_BEARS)
        assert "2/2" in cs.oracle

    SERRA_ANGEL = """\
Name:Serra Angel
ManaCost:3 W W
Types:Creature Angel
PT:4/4
K:Flying
K:Vigilance
Oracle:Flying, vigilance
"""

    def test_serra_angel_header(self):
        cs = parse_card_script(self.SERRA_ANGEL)
        assert cs.name == "Serra Angel"
        assert cs.mana_cost == "3 W W"
        assert cs.types == ("Creature",)
        assert cs.subtypes == ("Angel",)
        assert cs.pt == (4, 4)

    LIGHTNING_BOLT = """\
Name:Lightning Bolt
ManaCost:R
Types:Instant
A:SP$ DealDamage | ValidTgts$ Any | NumDmg$ 3 | SpellDescription$ CARDNAME deals 3 damage to any target.
Oracle:Lightning Bolt deals 3 damage to any target.
"""

    def test_lightning_bolt_header(self):
        cs = parse_card_script(self.LIGHTNING_BOLT)
        assert cs.name == "Lightning Bolt"
        assert cs.mana_cost == "R"
        assert cs.types == ("Instant",)
        assert cs.subtypes == ()
        assert cs.pt is None

    MOUNTAIN = """\
Name:Mountain
Types:Basic Land Mountain
A:AB$ Mana | Produced$ R | SpellDescription$ Add {R}.
Oracle:{T}: Add {R}.
"""

    def test_mountain_no_mana_cost(self):
        cs = parse_card_script(self.MOUNTAIN)
        assert cs.name == "Mountain"
        assert cs.mana_cost is None
        assert cs.types == ("Land",)
        assert cs.subtypes == ("Mountain",)

    def test_loyalty_field(self):
        text = """\
Name:Chandra, Torch of Defiance
ManaCost:2 R R
Types:Legendary Planeswalker Chandra
Loyalty:4
Oracle:Test oracle.
"""
        cs = parse_card_script(text)
        assert cs.loyalty == 4
        assert cs.pt is None

    def test_deck_has_field(self):
        text = """\
Name:Test Card
ManaCost:1
Types:Creature Human
PT:1/1
DeckHas:Ability$Sacrifice
Oracle:Test.
"""
        cs = parse_card_script(text)
        assert cs.deck_has == "Ability$Sacrifice"

    def test_text_field(self):
        text = """\
Name:Test Card
ManaCost:1
Types:Instant
Text:This is flavor text.
Oracle:Do a thing.
"""
        cs = parse_card_script(text)
        assert cs.text == "This is flavor text."
