"""Tests for W4: Card Library + Integration Testing (Sprint 3)."""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

from forge2p.card_script.token_scripts import parse_token_script_name, create_token_from_script
from tools.card_coverage import analyze_card_script, analyze_cardsfolder, generate_report


class TestParseTokenScriptName:
    """Test parsing token script names like 'g_3_3_beast'."""

    def test_green_beast(self):
        info = parse_token_script_name("g_3_3_beast")
        assert info["colors"] == ["Green"]
        assert info["power"] == 3
        assert info["toughness"] == 3
        assert info["subtypes"] == ["Beast"]
        assert info["keywords"] == []

    def test_white_soldier(self):
        info = parse_token_script_name("w_1_1_soldier")
        assert info["colors"] == ["White"]
        assert info["power"] == 1
        assert info["toughness"] == 1
        assert info["subtypes"] == ["Soldier"]

    def test_red_goblin(self):
        info = parse_token_script_name("r_1_1_goblin")
        assert info["colors"] == ["Red"]
        assert info["power"] == 1
        assert info["toughness"] == 1
        assert info["subtypes"] == ["Goblin"]

    def test_black_zombie(self):
        info = parse_token_script_name("b_2_2_zombie")
        assert info["colors"] == ["Black"]
        assert info["power"] == 2
        assert info["toughness"] == 2
        assert info["subtypes"] == ["Zombie"]

    def test_blue_drake_flying(self):
        info = parse_token_script_name("u_2_2_drake_flying")
        assert info["colors"] == ["Blue"]
        assert info["power"] == 2
        assert info["toughness"] == 2
        assert info["subtypes"] == ["Drake"]
        assert info["keywords"] == ["Flying"]

    def test_white_spirit_flying(self):
        info = parse_token_script_name("w_1_1_spirit_flying")
        assert info["colors"] == ["White"]
        assert info["power"] == 1
        assert info["toughness"] == 1
        assert info["subtypes"] == ["Spirit"]
        assert info["keywords"] == ["Flying"]

    def test_red_dragon_flying(self):
        info = parse_token_script_name("r_5_5_dragon_flying")
        assert info["colors"] == ["Red"]
        assert info["power"] == 5
        assert info["toughness"] == 5
        assert info["subtypes"] == ["Dragon"]
        assert info["keywords"] == ["Flying"]

    def test_treasure_artifact(self):
        info = parse_token_script_name("c_a_treasure_sac")
        assert info["colors"] == []
        assert info["power"] is None
        assert info["toughness"] is None
        assert info["subtypes"] == ["Treasure"]
        assert info["is_artifact"] is True

    def test_food_artifact(self):
        info = parse_token_script_name("c_a_food_sac")
        assert info["colors"] == []
        assert info["power"] is None
        assert info["toughness"] is None
        assert info["subtypes"] == ["Food"]
        assert info["is_artifact"] is True

    def test_multicolor_token(self):
        info = parse_token_script_name("bg_1_1_insect_flying")
        assert set(info["colors"]) == {"Black", "Green"}
        assert info["power"] == 1
        assert info["toughness"] == 1
        assert info["subtypes"] == ["Insect"]
        assert info["keywords"] == ["Flying"]

    def test_elf_warrior_two_subtypes(self):
        info = parse_token_script_name("g_1_1_elf_warrior")
        assert info["colors"] == ["Green"]
        assert info["power"] == 1
        assert info["toughness"] == 1
        assert info["subtypes"] == ["Elf", "Warrior"]

    def test_blue_ninja(self):
        info = parse_token_script_name("u_2_1_ninja")
        assert info["colors"] == ["Blue"]
        assert info["power"] == 2
        assert info["toughness"] == 1
        assert info["subtypes"] == ["Ninja"]


class TestCreateTokenFromScript:
    """Test creating actual Card objects from token script names."""

    def test_create_goblin_token(self):
        token = create_token_from_script("r_1_1_goblin", owner_id=0, card_id=100)
        assert token.name == "Goblin"
        assert token.power == 1
        assert token.toughness == 1
        assert token.owner_id == 0
        assert token.card_id == 100
        assert token.is_token is True
        assert "Creature" in token.types
        assert "Goblin" in token.subtypes

    def test_create_beast_token(self):
        token = create_token_from_script("g_3_3_beast", owner_id=1, card_id=200)
        assert token.name == "Beast"
        assert token.power == 3
        assert token.toughness == 3
        assert token.is_token is True

    def test_create_spirit_token_with_flying(self):
        token = create_token_from_script("w_1_1_spirit_flying", owner_id=0, card_id=300)
        assert token.name == "Spirit"
        assert token.power == 1
        assert token.toughness == 1
        assert token.has_keyword("FLYING")

    def test_create_treasure_token(self):
        token = create_token_from_script("c_a_treasure_sac", owner_id=0, card_id=400)
        assert token.name == "Treasure"
        assert token.is_token is True
        assert "Artifact" in token.types
        assert token.power is None
        assert token.toughness is None

    def test_create_food_token(self):
        token = create_token_from_script("c_a_food_sac", owner_id=1, card_id=500)
        assert token.name == "Food"
        assert token.is_token is True
        assert "Artifact" in token.types

    def test_create_elf_warrior_token(self):
        token = create_token_from_script("g_1_1_elf_warrior", owner_id=0, card_id=600)
        assert token.name == "Elf Warrior"
        assert token.power == 1
        assert token.toughness == 1
        assert "Elf" in token.subtypes
        assert "Warrior" in token.subtypes

    def test_create_dragon_token_with_flying(self):
        token = create_token_from_script("r_5_5_dragon_flying", owner_id=0, card_id=700)
        assert token.name == "Dragon"
        assert token.power == 5
        assert token.toughness == 5
        assert token.has_keyword("FLYING")


class TestCardNameToPath:
    """Test conversion of card names to Forge repo file paths."""

    def test_simple_two_word_name(self):
        from tools.download_cards import card_name_to_path
        assert card_name_to_path("Lightning Bolt") == "l/lightning_bolt.txt"

    def test_single_word_name(self):
        from tools.download_cards import card_name_to_path
        assert card_name_to_path("Counterspell") == "c/counterspell.txt"

    def test_three_word_name(self):
        from tools.download_cards import card_name_to_path
        assert card_name_to_path("Serra Angel") == "s/serra_angel.txt"

    def test_grizzly_bears(self):
        from tools.download_cards import card_name_to_path
        assert card_name_to_path("Grizzly Bears") == "g/grizzly_bears.txt"

    def test_apostrophe_in_name(self):
        from tools.download_cards import card_name_to_path
        # Forge uses the apostrophe stripped: "Nature's Claim" -> "n/natures_claim.txt"
        assert card_name_to_path("Nature's Claim") == "n/natures_claim.txt"

    def test_hyphen_in_name(self):
        from tools.download_cards import card_name_to_path
        # Forge keeps hyphens but lowered: "Ill-Tempered Loner" -> "i/ill_tempered_loner.txt"
        assert card_name_to_path("Ill-Tempered Loner") == "i/ill_tempered_loner.txt"

    def test_comma_in_name(self):
        from tools.download_cards import card_name_to_path
        # "Gonti, Lord of Luxury" -> "g/gonti_lord_of_luxury.txt"
        assert card_name_to_path("Gonti, Lord of Luxury") == "g/gonti_lord_of_luxury.txt"

    def test_case_insensitive(self):
        from tools.download_cards import card_name_to_path
        assert card_name_to_path("LIGHTNING BOLT") == "l/lightning_bolt.txt"

    def test_forge_download_url(self):
        from tools.download_cards import card_name_to_download_url
        url = card_name_to_download_url("Lightning Bolt")
        assert url == (
            "https://raw.githubusercontent.com/Card-Forge/forge/"
            "master/forge-gui/res/cardsfolder/l/lightning_bolt.txt"
        )


class TestCardCoverageAnalysis:
    """Test the card coverage analysis tool."""

    def _write_script(self, tmpdir: Path, name: str, content: str) -> Path:
        first = name[0].lower()
        slug = name.lower().replace(" ", "_")
        d = tmpdir / first
        d.mkdir(parents=True, exist_ok=True)
        f = d / f"{slug}.txt"
        f.write_text(content)
        return f

    def test_vanilla_creature_is_simple(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            p = Path(tmpdir)
            f = self._write_script(p, "Grizzly Bears",
                "Name:Grizzly Bears\nManaCost:1 G\nTypes:Creature Bear\nPT:2/2\n")
            result = analyze_card_script(f)
            assert result.status == "SIMPLE"
            assert result.name == "Grizzly Bears"
            assert len(result.unsupported_features) == 0

    def test_keyword_creature_is_simple(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            p = Path(tmpdir)
            f = self._write_script(p, "Serra Angel",
                "Name:Serra Angel\nManaCost:3 W W\nTypes:Creature Angel\nPT:4/4\nK:Flying\nK:Vigilance\n")
            result = analyze_card_script(f)
            assert result.status == "SIMPLE"
            assert "keyword:Flying" in result.features_used
            assert "keyword:Vigilance" in result.features_used

    def test_damage_spell_is_supported(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            p = Path(tmpdir)
            f = self._write_script(p, "Lightning Bolt",
                "Name:Lightning Bolt\nManaCost:R\nTypes:Instant\n"
                "A:SP$ DealDamage | ValidTgts$ Any | NumDmg$ 3\n")
            result = analyze_card_script(f)
            assert result.status == "SUPPORTED"
            assert "api:DealDamage" in result.features_used

    def test_unsupported_api_type(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            p = Path(tmpdir)
            f = self._write_script(p, "Weird Card",
                "Name:Weird Card\nManaCost:1\nTypes:Sorcery\n"
                "A:SP$ SomeNewApi | Foo$ Bar\n")
            result = analyze_card_script(f)
            assert result.status == "UNSUPPORTED"
            assert "api:SomeNewApi" in result.unsupported_features

    def test_partial_support(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            p = Path(tmpdir)
            f = self._write_script(p, "Mixed Card",
                "Name:Mixed Card\nManaCost:2 R\nTypes:Sorcery\n"
                "A:SP$ DealDamage | NumDmg$ 3 | SubAbility$ DBWeirdThing\n"
                "SVar:DBWeirdThing:DB$ SomeNewApi | Foo$ Bar\n")
            result = analyze_card_script(f)
            assert result.status == "PARTIAL"

    def test_trigger_mode_supported(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            p = Path(tmpdir)
            f = self._write_script(p, "Trigger Card",
                "Name:Trigger Card\nManaCost:W\nTypes:Creature Human\nPT:1/1\n"
                "T:Mode$ ChangesZone | Origin$ Any | Destination$ Battlefield\n")
            result = analyze_card_script(f)
            assert result.is_supported
            assert "trigger:ChangesZone" in result.features_used

    def test_analyze_folder(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            p = Path(tmpdir)
            self._write_script(p, "Bear",
                "Name:Bear\nManaCost:1 G\nTypes:Creature Bear\nPT:2/2\n")
            self._write_script(p, "Bolt",
                "Name:Bolt\nManaCost:R\nTypes:Instant\n"
                "A:SP$ DealDamage | NumDmg$ 3\n")
            results = analyze_cardsfolder(p)
            assert len(results) == 2

    def test_generate_report(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            p = Path(tmpdir)
            self._write_script(p, "Bear",
                "Name:Bear\nManaCost:1 G\nTypes:Creature Bear\nPT:2/2\n")
            self._write_script(p, "Bolt",
                "Name:Bolt\nManaCost:R\nTypes:Instant\n"
                "A:SP$ DealDamage | NumDmg$ 3\n")
            results = analyze_cardsfolder(p)
            report = generate_report(results)
            assert report["total_cards"] == 2
            assert report["fully_supported"] == 2

    def test_real_lightning_bolt_script(self):
        """Test analysis of the actual downloaded Lightning Bolt script."""
        bolt_path = Path(__file__).parent.parent / "cardsfolder" / "l" / "lightning_bolt.txt"
        if not bolt_path.exists():
            pytest.skip("Lightning Bolt script not downloaded")
        result = analyze_card_script(bolt_path)
        assert result.name == "Lightning Bolt"
        assert result.is_supported

    def test_real_serra_angel_script(self):
        """Test analysis of the actual downloaded Serra Angel script."""
        path = Path(__file__).parent.parent / "cardsfolder" / "s" / "serra_angel.txt"
        if not path.exists():
            pytest.skip("Serra Angel script not downloaded")
        result = analyze_card_script(path)
        assert result.name == "Serra Angel"
        assert result.status == "SIMPLE"

    def test_real_grizzly_bears_script(self):
        """Test analysis of the actual downloaded Grizzly Bears script."""
        path = Path(__file__).parent.parent / "cardsfolder" / "g" / "grizzly_bears.txt"
        if not path.exists():
            pytest.skip("Grizzly Bears script not downloaded")
        result = analyze_card_script(path)
        assert result.name == "Grizzly Bears"
        assert result.status == "SIMPLE"
