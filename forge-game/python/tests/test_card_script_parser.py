"""Tests for the card script parser (W1 Sprint 3)."""

import pytest

from forge2p.card_script.parser import (
    CardScript,
    ParsedAbility,
    ParsedReplacement,
    ParsedStatic,
    ParsedTrigger,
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
