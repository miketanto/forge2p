"""Tests for the card script parser (W1 Sprint 3)."""

import os
import tempfile

import pytest

from forge2p.card import Card
from forge2p.card_script.card_database import CardDatabase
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


# ── Phase 3: Keyword Line Parser ────────────────────────────────────────────


class TestParseKeywords:
    def test_serra_angel_flying_vigilance(self):
        text = """\
Name:Serra Angel
ManaCost:3 W W
Types:Creature Angel
PT:4/4
K:Flying
K:Vigilance
Oracle:Flying, vigilance
"""
        cs = parse_card_script(text)
        assert "Flying" in cs.keywords
        assert "Vigilance" in cs.keywords
        assert len(cs.keywords) == 2

    def test_monastery_swiftspear_haste_prowess(self):
        text = """\
Name:Monastery Swiftspear
ManaCost:R
Types:Creature Human Monk
PT:1/2
K:Haste
K:Prowess
Oracle:Haste, prowess
"""
        cs = parse_card_script(text)
        assert "Haste" in cs.keywords
        assert "Prowess" in cs.keywords

    def test_goblin_bushwhacker_kicker(self):
        text = """\
Name:Goblin Bushwhacker
ManaCost:R
Types:Creature Goblin Warrior
PT:1/1
K:Kicker:R
Oracle:Kicker {R}
"""
        cs = parse_card_script(text)
        assert "Kicker" in cs.keywords
        assert cs.keyword_params["Kicker"] == "R"

    def test_flashback_parameterized(self):
        text = """\
Name:Firebolt
ManaCost:R
Types:Sorcery
K:Flashback:4 R
Oracle:Firebolt deals 2 damage to any target. Flashback {4}{R}
"""
        cs = parse_card_script(text)
        assert "Flashback" in cs.keywords
        assert cs.keyword_params["Flashback"] == "4 R"

    def test_equip_parameterized(self):
        text = """\
Name:Bonesplitter
ManaCost:1
Types:Artifact Equipment
K:Equip:1
Oracle:Equipped creature gets +2/+0. Equip {1}
"""
        cs = parse_card_script(text)
        assert "Equip" in cs.keywords
        assert cs.keyword_params["Equip"] == "1"

    def test_cycling_parameterized(self):
        text = """\
Name:Test Cycler
ManaCost:3 U
Types:Instant
K:Cycling:2
Oracle:Cycling {2}
"""
        cs = parse_card_script(text)
        assert "Cycling" in cs.keywords
        assert cs.keyword_params["Cycling"] == "2"

    def test_enchant_parameterized(self):
        text = """\
Name:Pacifism
ManaCost:1 W
Types:Enchantment Aura
K:Enchant:Creature
Oracle:Enchant creature. Enchanted creature can't attack or block.
"""
        cs = parse_card_script(text)
        assert "Enchant" in cs.keywords
        assert cs.keyword_params["Enchant"] == "Creature"

    def test_simple_keyword_no_params(self):
        text = """\
Name:Trained Armodon
ManaCost:1 G G
Types:Creature Elephant
PT:3/3
K:Trample
Oracle:Trample
"""
        cs = parse_card_script(text)
        assert "Trample" in cs.keywords
        assert "Trample" not in cs.keyword_params


# ── Phase 4: Ability Line Parser ────────────────────────────────────────────


class TestParseAbilityLines:
    def test_lightning_bolt_sp_deal_damage(self):
        text = """\
Name:Lightning Bolt
ManaCost:R
Types:Instant
A:SP$ DealDamage | ValidTgts$ Any | NumDmg$ 3 | SpellDescription$ CARDNAME deals 3 damage to any target.
Oracle:Lightning Bolt deals 3 damage to any target.
"""
        cs = parse_card_script(text)
        assert len(cs.abilities) == 1
        ab = cs.abilities[0]
        assert ab.record_type == "SP"
        assert ab.api_type == "DealDamage"
        assert ab.params["ValidTgts"] == "Any"
        assert ab.params["NumDmg"] == "3"
        assert "SpellDescription" in ab.params

    def test_giant_growth_sp_pump(self):
        text = """\
Name:Giant Growth
ManaCost:G
Types:Instant
A:SP$ Pump | ValidTgts$ Creature | NumAtt$ +3 | NumDef$ +3 | SpellDescription$ Target creature gets +3/+3 until end of turn.
Oracle:Target creature gets +3/+3 until end of turn.
"""
        cs = parse_card_script(text)
        assert len(cs.abilities) == 1
        ab = cs.abilities[0]
        assert ab.record_type == "SP"
        assert ab.api_type == "Pump"
        assert ab.params["NumAtt"] == "+3"
        assert ab.params["NumDef"] == "+3"

    def test_llanowar_elves_ab_mana(self):
        text = """\
Name:Llanowar Elves
ManaCost:G
Types:Creature Elf Druid
PT:1/1
A:AB$ Mana | Produced$ G | SpellDescription$ Add {G}.
Oracle:{T}: Add {G}.
"""
        cs = parse_card_script(text)
        assert len(cs.abilities) == 1
        ab = cs.abilities[0]
        assert ab.record_type == "AB"
        assert ab.api_type == "Mana"
        assert ab.params["Produced"] == "G"

    def test_wrath_of_god_sp_destroy_all(self):
        text = """\
Name:Wrath of God
ManaCost:2 W W
Types:Sorcery
A:SP$ DestroyAll | ValidCards$ Creature | SpellDescription$ Destroy all creatures. They can't be regenerated.
Oracle:Destroy all creatures. They can't be regenerated.
"""
        cs = parse_card_script(text)
        assert len(cs.abilities) == 1
        ab = cs.abilities[0]
        assert ab.record_type == "SP"
        assert ab.api_type == "DestroyAll"
        assert ab.params["ValidCards"] == "Creature"

    def test_multiple_abilities(self):
        text = """\
Name:Test Multi
ManaCost:1
Types:Creature Human
PT:1/1
A:AB$ Mana | Produced$ W | SpellDescription$ Add {W}.
A:AB$ Mana | Produced$ U | SpellDescription$ Add {U}.
Oracle:{T}: Add {W} or {U}.
"""
        cs = parse_card_script(text)
        assert len(cs.abilities) == 2
        assert cs.abilities[0].params["Produced"] == "W"
        assert cs.abilities[1].params["Produced"] == "U"


# ── Phase 5: Trigger, Static, Replacement, SVar Parsers ─────────────────────


class TestParseTriggerLines:
    SOUL_WARDEN = """\
Name:Soul Warden
ManaCost:W
Types:Creature Human Cleric
PT:1/1
T:Mode$ ChangesZone | Origin$ Any | Destination$ Battlefield | ValidCard$ Creature.Other | TriggerZones$ Battlefield | Execute$ TrigGainLife | TriggerDescription$ Whenever another creature enters the battlefield, you gain 1 life.
SVar:TrigGainLife:DB$ GainLife | Defined$ You | LifeAmount$ 1
Oracle:Whenever another creature enters the battlefield, you gain 1 life.
"""

    def test_soul_warden_trigger(self):
        cs = parse_card_script(self.SOUL_WARDEN)
        assert len(cs.triggers) == 1
        trig = cs.triggers[0]
        assert trig.mode == "ChangesZone"
        assert trig.execute == "TrigGainLife"
        assert trig.params["Origin"] == "Any"
        assert trig.params["Destination"] == "Battlefield"
        assert trig.params["ValidCard"] == "Creature.Other"
        assert trig.params["TriggerZones"] == "Battlefield"
        assert "another creature enters" in trig.description

    def test_soul_warden_svar(self):
        cs = parse_card_script(self.SOUL_WARDEN)
        assert "TrigGainLife" in cs.svars
        assert cs.svars["TrigGainLife"] == "DB$ GainLife | Defined$ You | LifeAmount$ 1"

    BLOOD_ARTIST = """\
Name:Blood Artist
ManaCost:1 B
Types:Creature Vampire
PT:0/1
T:Mode$ ChangesZone | Origin$ Battlefield | Destination$ Graveyard | ValidCard$ Creature | TriggerZones$ Battlefield | Execute$ TrigDrain | TriggerDescription$ Whenever Blood Artist or another creature dies, target opponent loses 1 life and you gain 1 life.
SVar:TrigDrain:DB$ LoseLife | Defined$ Targeted | LifeAmount$ 1 | SubAbility$ TrigGain
SVar:TrigGain:DB$ GainLife | Defined$ You | LifeAmount$ 1
Oracle:Whenever Blood Artist or another creature dies, target opponent loses 1 life and you gain 1 life.
"""

    def test_blood_artist_trigger(self):
        cs = parse_card_script(self.BLOOD_ARTIST)
        assert len(cs.triggers) == 1
        trig = cs.triggers[0]
        assert trig.mode == "ChangesZone"
        assert trig.execute == "TrigDrain"
        assert trig.params["Origin"] == "Battlefield"
        assert trig.params["Destination"] == "Graveyard"

    def test_blood_artist_chained_svars(self):
        cs = parse_card_script(self.BLOOD_ARTIST)
        assert "TrigDrain" in cs.svars
        assert "TrigGain" in cs.svars
        assert "SubAbility$ TrigGain" in cs.svars["TrigDrain"]

    def test_goblin_bushwhacker_trigger(self):
        text = """\
Name:Goblin Bushwhacker
ManaCost:R
Types:Creature Goblin Warrior
PT:1/1
K:Kicker:R
T:Mode$ ChangesZone | Origin$ Any | Destination$ Battlefield | ValidCard$ Card.Self | TriggerZones$ Battlefield | CheckSVar$ Kicked | SVarCompare$ GE1 | Execute$ TrigPump | TriggerDescription$ When CARDNAME enters the battlefield, if it was kicked, creatures you control get +1/+0 and gain haste until end of turn.
SVar:TrigPump:DB$ PumpAll | ValidCards$ Creature.YouCtrl | NumAtt$ +1 | NumDef$ +0
SVar:Kicked:Count$Kicked
Oracle:Kicker {R}. When Goblin Bushwhacker enters the battlefield, if it was kicked, creatures you control get +1/+0 and gain haste until end of turn.
"""
        cs = parse_card_script(text)
        assert len(cs.triggers) == 1
        trig = cs.triggers[0]
        assert trig.mode == "ChangesZone"
        assert trig.execute == "TrigPump"
        assert trig.params["CheckSVar"] == "Kicked"


class TestParseSVarLines:
    def test_simple_svar(self):
        text = """\
Name:Test
ManaCost:1
Types:Creature Human
PT:1/1
SVar:PlayMain1:TRUE
Oracle:Test.
"""
        cs = parse_card_script(text)
        assert cs.svars["PlayMain1"] == "TRUE"

    def test_db_svar(self):
        text = """\
Name:Test
ManaCost:1
Types:Creature Human
PT:1/1
SVar:TrigGainLife:DB$ GainLife | Defined$ You | LifeAmount$ 1
Oracle:Test.
"""
        cs = parse_card_script(text)
        assert cs.svars["TrigGainLife"] == "DB$ GainLife | Defined$ You | LifeAmount$ 1"

    def test_multiple_svars(self):
        text = """\
Name:Test
ManaCost:1
Types:Creature Human
PT:1/1
SVar:Var1:Value1
SVar:Var2:Value2
SVar:Var3:DB$ GainLife | LifeAmount$ 3
Oracle:Test.
"""
        cs = parse_card_script(text)
        assert len(cs.svars) == 3
        assert cs.svars["Var1"] == "Value1"
        assert cs.svars["Var2"] == "Value2"
        assert cs.svars["Var3"] == "DB$ GainLife | LifeAmount$ 3"


class TestParseStaticLines:
    def test_glorious_anthem_static(self):
        text = """\
Name:Glorious Anthem
ManaCost:1 W W
Types:Enchantment
S:Mode$ Continuous | Affected$ Creature.YouCtrl | AddPower$ 1 | AddToughness$ 1 | Description$ Creatures you control get +1/+1.
Oracle:Creatures you control get +1/+1.
"""
        cs = parse_card_script(text)
        assert len(cs.statics) == 1
        s = cs.statics[0]
        assert s.mode == "Continuous"
        assert s.params["Affected"] == "Creature.YouCtrl"
        assert s.params["AddPower"] == "1"
        assert s.params["AddToughness"] == "1"
        assert "get +1/+1" in s.description


class TestParseReplacementLines:
    def test_simple_replacement(self):
        text = """\
Name:Rest in Peace
ManaCost:1 W
Types:Enchantment
R:Event$ Moved | ValidCard$ Card.nonenchantment | Destination$ Graveyard | ReplaceWith$ Exile | Description$ If a card or token would be put into a graveyard from anywhere, exile it instead.
Oracle:If a card or token would be put into a graveyard from anywhere, exile it instead.
"""
        cs = parse_card_script(text)
        assert len(cs.replacements) == 1
        r = cs.replacements[0]
        assert r.event == "Moved"
        assert r.params["ValidCard"] == "Card.nonenchantment"
        assert r.params["Destination"] == "Graveyard"
        assert r.params["ReplaceWith"] == "Exile"
        assert "exile it instead" in r.description


# ── Phase 6: Full End-to-End Script Parser Tests ────────────────────────────


class TestFullParseCardScript:
    """End-to-end tests parsing real Forge card scripts."""

    def test_lightning_bolt_full(self):
        text = """\
Name:Lightning Bolt
ManaCost:R
Types:Instant
A:SP$ DealDamage | ValidTgts$ Any | NumDmg$ 3 | SpellDescription$ CARDNAME deals 3 damage to any target.
Oracle:Lightning Bolt deals 3 damage to any target.
"""
        cs = parse_card_script(text)
        assert cs.name == "Lightning Bolt"
        assert cs.mana_cost == "R"
        assert cs.types == ("Instant",)
        assert cs.pt is None
        assert len(cs.abilities) == 1
        assert cs.abilities[0].api_type == "DealDamage"

    def test_giant_growth_full(self):
        text = """\
Name:Giant Growth
ManaCost:G
Types:Instant
A:SP$ Pump | ValidTgts$ Creature | NumAtt$ +3 | NumDef$ +3 | SpellDescription$ Target creature gets +3/+3 until end of turn.
Oracle:Target creature gets +3/+3 until end of turn.
"""
        cs = parse_card_script(text)
        assert cs.name == "Giant Growth"
        assert cs.types == ("Instant",)
        assert cs.abilities[0].api_type == "Pump"
        assert cs.abilities[0].params["NumAtt"] == "+3"

    def test_serra_angel_full(self):
        text = """\
Name:Serra Angel
ManaCost:3 W W
Types:Creature Angel
PT:4/4
K:Flying
K:Vigilance
Oracle:Flying, vigilance
"""
        cs = parse_card_script(text)
        assert cs.name == "Serra Angel"
        assert cs.pt == (4, 4)
        assert "Flying" in cs.keywords
        assert "Vigilance" in cs.keywords
        assert len(cs.keywords) == 2

    def test_soul_warden_full(self):
        text = """\
Name:Soul Warden
ManaCost:W
Types:Creature Human Cleric
PT:1/1
T:Mode$ ChangesZone | Origin$ Any | Destination$ Battlefield | ValidCard$ Creature.Other | TriggerZones$ Battlefield | Execute$ TrigGainLife | TriggerDescription$ Whenever another creature enters the battlefield, you gain 1 life.
SVar:TrigGainLife:DB$ GainLife | Defined$ You | LifeAmount$ 1
Oracle:Whenever another creature enters the battlefield, you gain 1 life.
"""
        cs = parse_card_script(text)
        assert cs.name == "Soul Warden"
        assert cs.types == ("Creature",)
        assert cs.subtypes == ("Human", "Cleric")
        assert cs.pt == (1, 1)
        assert len(cs.triggers) == 1
        assert cs.triggers[0].mode == "ChangesZone"
        assert "TrigGainLife" in cs.svars

    def test_llanowar_elves_full(self):
        text = """\
Name:Llanowar Elves
ManaCost:G
Types:Creature Elf Druid
PT:1/1
A:AB$ Mana | Produced$ G | SpellDescription$ Add {G}.
Oracle:{T}: Add {G}.
"""
        cs = parse_card_script(text)
        assert cs.name == "Llanowar Elves"
        assert cs.subtypes == ("Elf", "Druid")
        assert cs.abilities[0].record_type == "AB"
        assert cs.abilities[0].api_type == "Mana"

    def test_grizzly_bears_full(self):
        text = """\
Name:Grizzly Bears
ManaCost:1 G
Types:Creature Bear
PT:2/2
Oracle:Grizzly Bears is a simple 2/2 for 1G.
"""
        cs = parse_card_script(text)
        assert cs.name == "Grizzly Bears"
        assert cs.mana_cost == "1 G"
        assert cs.pt == (2, 2)
        assert len(cs.abilities) == 0
        assert len(cs.keywords) == 0

    def test_blood_artist_full(self):
        text = """\
Name:Blood Artist
ManaCost:1 B
Types:Creature Vampire
PT:0/1
T:Mode$ ChangesZone | Origin$ Battlefield | Destination$ Graveyard | ValidCard$ Creature | TriggerZones$ Battlefield | Execute$ TrigDrain | TriggerDescription$ Whenever Blood Artist or another creature dies, target opponent loses 1 life and you gain 1 life.
SVar:TrigDrain:DB$ LoseLife | Defined$ Targeted | LifeAmount$ 1 | SubAbility$ TrigGain
SVar:TrigGain:DB$ GainLife | Defined$ You | LifeAmount$ 1
Oracle:Whenever Blood Artist or another creature dies, target opponent loses 1 life and you gain 1 life.
"""
        cs = parse_card_script(text)
        assert cs.name == "Blood Artist"
        assert cs.pt == (0, 1)
        assert len(cs.triggers) == 1
        assert len(cs.svars) == 2

    def test_monastery_swiftspear_full(self):
        text = """\
Name:Monastery Swiftspear
ManaCost:R
Types:Creature Human Monk
PT:1/2
K:Haste
K:Prowess
Oracle:Haste, prowess
"""
        cs = parse_card_script(text)
        assert cs.name == "Monastery Swiftspear"
        assert "Haste" in cs.keywords
        assert "Prowess" in cs.keywords
        assert cs.pt == (1, 2)

    def test_goblin_bushwhacker_full(self):
        text = """\
Name:Goblin Bushwhacker
ManaCost:R
Types:Creature Goblin Warrior
PT:1/1
K:Kicker:R
T:Mode$ ChangesZone | Origin$ Any | Destination$ Battlefield | ValidCard$ Card.Self | TriggerZones$ Battlefield | CheckSVar$ Kicked | SVarCompare$ GE1 | Execute$ TrigPump | TriggerDescription$ When CARDNAME enters the battlefield, if it was kicked, creatures you control get +1/+0 and gain haste until end of turn.
SVar:TrigPump:DB$ PumpAll | ValidCards$ Creature.YouCtrl | NumAtt$ +1 | NumDef$ +0
SVar:Kicked:Count$Kicked
Oracle:Kicker {R}. When Goblin Bushwhacker enters the battlefield, if it was kicked, creatures you control get +1/+0 and gain haste until end of turn.
"""
        cs = parse_card_script(text)
        assert cs.name == "Goblin Bushwhacker"
        assert "Kicker" in cs.keywords
        assert cs.keyword_params["Kicker"] == "R"
        assert len(cs.triggers) == 1
        assert len(cs.svars) == 2

    def test_wrath_of_god_full(self):
        text = """\
Name:Wrath of God
ManaCost:2 W W
Types:Sorcery
A:SP$ DestroyAll | ValidCards$ Creature | SpellDescription$ Destroy all creatures. They can't be regenerated.
Oracle:Destroy all creatures. They can't be regenerated.
"""
        cs = parse_card_script(text)
        assert cs.name == "Wrath of God"
        assert cs.types == ("Sorcery",)
        assert cs.abilities[0].api_type == "DestroyAll"

    def test_alternate_section_skipped(self):
        text = """\
Name:Delver of Secrets
ManaCost:U
Types:Creature Human Wizard
PT:1/1
Oracle:At the beginning of your upkeep, look at the top card of your library. You may reveal that card. If an instant or sorcery card is revealed this way, transform Delver of Secrets.
ALTERNATE
Name:Insectile Aberration
ManaCost:U
Types:Creature Human Insect
PT:3/2
K:Flying
Oracle:Flying
"""
        cs = parse_card_script(text)
        assert cs.name == "Delver of Secrets"
        assert cs.pt == (1, 1)
        # Should NOT pick up the alternate side's properties
        assert "Flying" not in cs.keywords

    def test_unknown_lines_skipped(self):
        text = """\
Name:Test Card
ManaCost:1
Types:Instant
UnknownField:some value
AnotherWeirdLine
A:SP$ DealDamage | NumDmg$ 1 | ValidTgts$ Any | SpellDescription$ Deal 1.
Oracle:Test.
"""
        cs = parse_card_script(text)
        assert cs.name == "Test Card"
        assert len(cs.abilities) == 1

    def test_missing_name_raises(self):
        text = """\
ManaCost:R
Types:Instant
Oracle:Test.
"""
        with pytest.raises(ValueError, match="Name"):
            parse_card_script(text)

    def test_no_cost_mana(self):
        text = """\
Name:Ancestral Vision
ManaCost:no cost
Types:Sorcery
Oracle:Suspend 4—{U}. Target player draws three cards.
"""
        cs = parse_card_script(text)
        assert cs.mana_cost is None


# ── Phase 7: CardDatabase ───────────────────────────────────────────────────


class TestCardDatabase:
    def test_load_script_and_lookup(self):
        db = CardDatabase()
        script = CardScript(name="Test Card", mana_cost="1", types=("Creature",), pt=(1, 1))
        db.load_script(script)
        assert db.get_script("Test Card") is script
        assert db.card_count() == 1

    def test_get_script_not_found(self):
        db = CardDatabase()
        assert db.get_script("Nonexistent") is None

    def test_list_cards(self):
        db = CardDatabase()
        db.load_script(CardScript(name="Zebra"))
        db.load_script(CardScript(name="Alpha"))
        db.load_script(CardScript(name="Middle"))
        assert db.list_cards() == ["Alpha", "Middle", "Zebra"]

    def test_create_card_creature(self):
        db = CardDatabase()
        script = CardScript(
            name="Serra Angel",
            mana_cost="3 W W",
            types=("Creature",),
            subtypes=("Angel",),
            pt=(4, 4),
            keywords=frozenset({"Flying", "Vigilance"}),
        )
        db.load_script(script)
        card = db.create_card("Serra Angel", card_id=1, owner_id=0)
        assert card.name == "Serra Angel"
        assert card.mana_cost == "3 W W"
        assert card.types == ("Creature",)
        assert card.subtypes == ("Angel",)
        assert card.power == 4
        assert card.toughness == 4
        assert card.has_keyword("FLYING")
        assert card.has_keyword("VIGILANCE")
        assert card.card_script is script

    def test_create_card_with_kicker(self):
        db = CardDatabase()
        script = CardScript(
            name="Goblin Bushwhacker",
            mana_cost="R",
            types=("Creature",),
            subtypes=("Goblin", "Warrior"),
            pt=(1, 1),
            keywords=frozenset({"Kicker"}),
            keyword_params={"Kicker": "R"},
        )
        db.load_script(script)
        card = db.create_card("Goblin Bushwhacker", card_id=2, owner_id=1)
        assert card.kicker_cost == "R"
        assert card.has_keyword("KICKER")

    def test_create_card_with_flashback(self):
        db = CardDatabase()
        script = CardScript(
            name="Firebolt",
            mana_cost="R",
            types=("Sorcery",),
            keywords=frozenset({"Flashback"}),
            keyword_params={"Flashback": "4 R"},
        )
        db.load_script(script)
        card = db.create_card("Firebolt", card_id=3, owner_id=0)
        assert card.flashback_cost == "4 R"

    def test_create_card_instant(self):
        db = CardDatabase()
        script = CardScript(
            name="Lightning Bolt", mana_cost="R", types=("Instant",),
        )
        db.load_script(script)
        card = db.create_card("Lightning Bolt", card_id=4, owner_id=0)
        assert card.power is None
        assert card.toughness is None
        assert card.card_script is script

    def test_create_card_not_found(self):
        db = CardDatabase()
        with pytest.raises(KeyError, match="Nonexistent"):
            db.create_card("Nonexistent", card_id=1, owner_id=0)

    def test_load_folder(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            # Write a few .txt card scripts
            with open(os.path.join(tmpdir, "Lightning_Bolt.txt"), "w") as f:
                f.write("Name:Lightning Bolt\nManaCost:R\nTypes:Instant\nOracle:Deals 3.\n")
            with open(os.path.join(tmpdir, "Grizzly_Bears.txt"), "w") as f:
                f.write("Name:Grizzly Bears\nManaCost:1 G\nTypes:Creature Bear\nPT:2/2\nOracle:Bear.\n")
            # Write a non-.txt file (should be ignored)
            with open(os.path.join(tmpdir, "readme.md"), "w") as f:
                f.write("Not a card script.\n")
            # Write a subdirectory with a card
            subdir = os.path.join(tmpdir, "subdir")
            os.mkdir(subdir)
            with open(os.path.join(subdir, "Serra_Angel.txt"), "w") as f:
                f.write("Name:Serra Angel\nManaCost:3 W W\nTypes:Creature Angel\nPT:4/4\nK:Flying\nK:Vigilance\nOracle:FV.\n")

            db = CardDatabase()
            loaded = db.load_folder(tmpdir)
            assert loaded == 3
            assert db.card_count() == 3
            assert db.get_script("Lightning Bolt") is not None
            assert db.get_script("Grizzly Bears") is not None
            assert db.get_script("Serra Angel") is not None

    def test_load_folder_skips_bad_files(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            # Write a valid card
            with open(os.path.join(tmpdir, "Good.txt"), "w") as f:
                f.write("Name:Good Card\nTypes:Instant\nOracle:OK.\n")
            # Write an invalid card (missing Name)
            with open(os.path.join(tmpdir, "Bad.txt"), "w") as f:
                f.write("Types:Instant\nOracle:No name.\n")

            db = CardDatabase()
            loaded = db.load_folder(tmpdir)
            assert loaded == 1
            assert db.get_script("Good Card") is not None


class TestCardScriptField:
    """Test that Card.card_script field works correctly."""

    def test_card_script_defaults_none(self):
        from forge2p.card import Card
        card = Card(card_id=1, name="Test", owner_id=0)
        assert card.card_script is None

    def test_card_script_set_via_database(self):
        db = CardDatabase()
        script = CardScript(name="Test", mana_cost="1", types=("Creature",), pt=(1, 1))
        db.load_script(script)
        card = db.create_card("Test", card_id=1, owner_id=0)
        assert card.card_script is script
        assert card.card_script.name == "Test"


# ── Phase 8: Game Integration ───────────────────────────────────────────────


class TestGameIntegration:
    """Test CardDatabase integration with Game class."""

    def _make_game(self, card_database=None):
        from forge2p.player import Player
        from forge2p.game import Game
        p1 = Player(player_id=0, name="P1")
        p2 = Player(player_id=1, name="P2")
        return Game(players=[p1, p2], card_database=card_database)

    def test_create_card_from_db(self):
        db = CardDatabase()
        script = CardScript(
            name="Serra Angel",
            mana_cost="3 W W",
            types=("Creature",),
            subtypes=("Angel",),
            pt=(4, 4),
            keywords=frozenset({"Flying", "Vigilance"}),
        )
        db.load_script(script)
        game = self._make_game(card_database=db)
        card = game.create_card_from_db("Serra Angel", owner_id=0)
        assert card.name == "Serra Angel"
        assert card.power == 4
        assert card.toughness == 4
        assert card.has_keyword("FLYING")
        assert card.has_keyword("VIGILANCE")
        assert card.card_script is script

    def test_create_card_from_db_no_database(self):
        game = self._make_game()
        with pytest.raises(RuntimeError, match="No CardDatabase"):
            game.create_card_from_db("Serra Angel", owner_id=0)

    def test_create_card_from_db_card_not_found(self):
        db = CardDatabase()
        game = self._make_game(card_database=db)
        with pytest.raises(KeyError, match="Nonexistent"):
            game.create_card_from_db("Nonexistent", owner_id=0)

    def test_game_without_database_still_works(self):
        """Backward compatibility: Game works fine without CardDatabase."""
        game = self._make_game()
        assert game.card_database is None
        # Manual card creation still works
        card = Card(card_id=1, name="Test Bear", owner_id=0,
                    types=("Creature",), subtypes=("Bear",),
                    power=2, toughness=2)
        assert card.name == "Test Bear"

    def test_mix_manual_and_script_cards(self):
        """Both manual and script-created cards coexist in the same game."""
        db = CardDatabase()
        db.load_script(CardScript(
            name="Bolt", mana_cost="R", types=("Instant",),
        ))
        game = self._make_game(card_database=db)

        # Create a script-based card
        script_card = game.create_card_from_db("Bolt", owner_id=0)
        # Create a manual card
        manual_card = Card(card_id=99, name="Manual Bear", owner_id=0,
                           types=("Creature",), power=2, toughness=2)

        assert script_card.card_script is not None
        assert manual_card.card_script is None
        assert script_card.name == "Bolt"
        assert manual_card.name == "Manual Bear"

    def test_card_ids_increment(self):
        """create_card_from_db generates unique card IDs."""
        db = CardDatabase()
        db.load_script(CardScript(name="A", mana_cost="1", types=("Instant",)))
        db.load_script(CardScript(name="B", mana_cost="2", types=("Sorcery",)))
        game = self._make_game(card_database=db)
        card_a = game.create_card_from_db("A", owner_id=0)
        card_b = game.create_card_from_db("B", owner_id=0)
        assert card_a.card_id != card_b.card_id
