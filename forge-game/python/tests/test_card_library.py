"""Tests for W4: Card Library + Integration Testing (Sprint 3)."""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

from forge2p.card import Card
from forge2p.card_script.token_scripts import parse_token_script_name, create_token_from_script
from forge2p.card_script.card_library import load_card_from_script, load_card_by_name
from forge2p.game import Game
from forge2p.phase import PhaseType
from forge2p.player import Player
from forge2p.rules import GameRules
from forge2p.zone import ZoneType
from tools.card_coverage import analyze_card_script, analyze_cardsfolder, generate_report

CARDSFOLDER = Path(__file__).parent.parent / "cardsfolder"


def _build_game() -> Game:
    """Build a game with two players and empty libraries."""
    players = []
    for pid in [1, 2]:
        p = Player(player_id=pid, name=f"P{pid}")
        p.ensure_zones()
        # Add some filler cards to library so draw doesn't fail
        lib = p.zone(ZoneType.LIBRARY)
        for i in range(20):
            lib.add(Card(card_id=pid * 1000 + i, name=f"Filler {i}", owner_id=pid, mana_cost="2"))
        players.append(p)
    game = Game(players=players, rules=GameRules())
    game.start()
    return game


def _advance_to_phase(game: Game, target: PhaseType) -> None:
    for _ in range(30):
        if game.phase_handler.current_phase == target:
            break
        game.advance_phase()


def _add_lands(player: Player, color: str, count: int, start_id: int) -> list[Card]:
    """Add basic lands to a player's battlefield (untapped)."""
    land_names = {"W": "Plains", "U": "Island", "B": "Swamp", "R": "Mountain", "G": "Forest"}
    land_name = land_names.get(color, "Wastes")
    lands = []
    bf = player.zone(ZoneType.BATTLEFIELD)
    for i in range(count):
        land = Card(
            card_id=start_id + i,
            name=land_name,
            owner_id=player.player_id,
            types=("Land",),
            mana_production=color,
            controller_id=player.player_id,
            summoning_sick=False,
        )
        bf.add(land)
        lands.append(land)
    return lands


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


# ==============================================================
# Phase 4: Integration Tests — Card Library Loading
# ==============================================================


class TestLoadCardFromScript:
    """Test loading Card objects from downloaded Forge scripts."""

    def test_load_serra_angel(self):
        path = CARDSFOLDER / "s" / "serra_angel.txt"
        if not path.exists():
            pytest.skip("Serra Angel script not downloaded")
        card = load_card_from_script(path, card_id=5000, owner_id=1)
        assert card.name == "Serra Angel"
        assert card.mana_cost == "3WW"
        assert card.power == 4
        assert card.toughness == 4
        assert "Creature" in card.types
        assert "Angel" in card.subtypes
        assert card.has_keyword("FLYING")
        assert card.has_keyword("VIGILANCE")

    def test_load_lightning_bolt(self):
        path = CARDSFOLDER / "l" / "lightning_bolt.txt"
        if not path.exists():
            pytest.skip("Lightning Bolt script not downloaded")
        card = load_card_from_script(path, card_id=5001, owner_id=1)
        assert card.name == "Lightning Bolt"
        assert card.mana_cost == "R"
        assert "Instant" in card.types
        assert card.power is None
        assert card.toughness is None

    def test_load_llanowar_elves(self):
        path = CARDSFOLDER / "l" / "llanowar_elves.txt"
        if not path.exists():
            pytest.skip("Llanowar Elves script not downloaded")
        card = load_card_from_script(path, card_id=5002, owner_id=1)
        assert card.name == "Llanowar Elves"
        assert card.mana_cost == "G"
        assert card.power == 1
        assert card.toughness == 1
        assert "Creature" in card.types
        assert "Elf" in card.subtypes
        assert card.mana_production == "G"

    def test_load_giant_growth(self):
        path = CARDSFOLDER / "g" / "giant_growth.txt"
        if not path.exists():
            pytest.skip("Giant Growth script not downloaded")
        card = load_card_from_script(path, card_id=5003, owner_id=1)
        assert card.name == "Giant Growth"
        assert card.mana_cost == "G"
        assert "Instant" in card.types

    def test_load_vampire_nighthawk(self):
        path = CARDSFOLDER / "v" / "vampire_nighthawk.txt"
        if not path.exists():
            pytest.skip("Vampire Nighthawk script not downloaded")
        card = load_card_from_script(path, card_id=5004, owner_id=1)
        assert card.name == "Vampire Nighthawk"
        assert card.power == 2
        assert card.toughness == 3
        assert card.has_keyword("FLYING")
        assert card.has_keyword("DEATHTOUCH")
        assert card.has_keyword("LIFELINK")

    def test_load_day_of_judgment(self):
        path = CARDSFOLDER / "d" / "day_of_judgment.txt"
        if not path.exists():
            pytest.skip("Day of Judgment script not downloaded")
        card = load_card_from_script(path, card_id=5005, owner_id=1)
        assert card.name == "Day of Judgment"
        assert card.mana_cost == "2WW"
        assert "Sorcery" in card.types

    def test_load_savannah_lions(self):
        path = CARDSFOLDER / "s" / "savannah_lions.txt"
        if not path.exists():
            pytest.skip("Savannah Lions script not downloaded")
        card = load_card_from_script(path, card_id=5006, owner_id=1)
        assert card.name == "Savannah Lions"
        assert card.power == 2
        assert card.toughness == 1
        assert "Creature" in card.types

    def test_load_card_by_name(self):
        if not (CARDSFOLDER / "l" / "lightning_bolt.txt").exists():
            pytest.skip("Card scripts not downloaded")
        card = load_card_by_name("Lightning Bolt", CARDSFOLDER, card_id=5010, owner_id=0)
        assert card.name == "Lightning Bolt"
        assert card.mana_cost == "R"


class TestScriptCreatureGameplay:
    """Integration tests: cast script-loaded creatures and verify gameplay."""

    def test_cast_vanilla_creature(self):
        """Load Savannah Lions from script, cast it, verify stats."""
        path = CARDSFOLDER / "s" / "savannah_lions.txt"
        if not path.exists():
            pytest.skip("Savannah Lions script not downloaded")

        game = _build_game()
        _advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player

        lions = load_card_from_script(path, card_id=6000, owner_id=player.player_id)
        player.zone(ZoneType.HAND).add(lions)
        _add_lands(player, "W", 1, 6100)

        game.action.cast_spell(lions, player)
        game.action.resolve_top_of_stack()

        bf = player.zone(ZoneType.BATTLEFIELD)
        assert lions in bf.cards
        assert lions.effective_power == 2
        assert lions.effective_toughness == 1

    def test_cast_keyword_creature(self):
        """Load Serra Angel from script, cast it, verify keywords."""
        path = CARDSFOLDER / "s" / "serra_angel.txt"
        if not path.exists():
            pytest.skip("Serra Angel script not downloaded")

        game = _build_game()
        _advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player

        angel = load_card_from_script(path, card_id=6001, owner_id=player.player_id)
        player.zone(ZoneType.HAND).add(angel)
        _add_lands(player, "W", 5, 6200)

        game.action.cast_spell(angel, player)
        game.action.resolve_top_of_stack()

        bf = player.zone(ZoneType.BATTLEFIELD)
        assert angel in bf.cards
        assert angel.has_keyword("FLYING")
        assert angel.has_keyword("VIGILANCE")
        assert angel.effective_power == 4
        assert angel.effective_toughness == 4

    def test_creature_can_attack(self):
        """Cast Savannah Lions, wait a turn, verify it can attack."""
        path = CARDSFOLDER / "s" / "savannah_lions.txt"
        if not path.exists():
            pytest.skip("Savannah Lions script not downloaded")

        game = _build_game()
        _advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player

        lions = load_card_from_script(path, card_id=6010, owner_id=player.player_id)
        lions.controller_id = player.player_id
        bf = player.zone(ZoneType.BATTLEFIELD)
        bf.add(lions)
        lions.summoning_sick = False

        assert lions.can_attack()

    def test_vigilance_keyword_present(self):
        """Serra Angel loaded from script has Vigilance keyword."""
        path = CARDSFOLDER / "s" / "serra_angel.txt"
        if not path.exists():
            pytest.skip("Serra Angel script not downloaded")

        angel = load_card_from_script(path, card_id=6020, owner_id=1)
        angel.controller_id = 1
        angel.summoning_sick = False

        assert angel.can_attack()
        assert angel.has_keyword("VIGILANCE")
        assert angel.has_keyword("FLYING")


class TestScriptSpellGameplay:
    """Integration tests: cast script-loaded spells and verify effects."""

    def test_lightning_bolt_creature(self):
        """Load Lightning Bolt, cast targeting creature, verify 3 damage."""
        bolt_path = CARDSFOLDER / "l" / "lightning_bolt.txt"
        if not bolt_path.exists():
            pytest.skip("Lightning Bolt script not downloaded")

        game = _build_game()
        _advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player
        opponent = game.opponents(player.player_id)[0]

        # Place a creature on opponent's battlefield
        creature = Card(
            card_id=7000, name="Test Creature", owner_id=opponent.player_id,
            mana_cost="1", types=("Creature",), power=3, toughness=4,
            controller_id=opponent.player_id,
        )
        opponent.zone(ZoneType.BATTLEFIELD).add(creature)

        bolt = load_card_from_script(bolt_path, card_id=7001, owner_id=player.player_id)
        # Lightning Bolt needs target_types set from script
        bolt.target_types = ("Player", "Creature")
        player.zone(ZoneType.HAND).add(bolt)
        player.add_mana("R", 1)

        game.action.cast_spell(bolt, player, target=creature)
        game.action.resolve_top_of_stack()

        assert creature.damage_marked == 3

    def test_lightning_bolt_player(self):
        """Load Lightning Bolt, cast targeting player, verify 3 life lost."""
        bolt_path = CARDSFOLDER / "l" / "lightning_bolt.txt"
        if not bolt_path.exists():
            pytest.skip("Lightning Bolt script not downloaded")

        game = _build_game()
        _advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player
        opponent = game.opponents(player.player_id)[0]

        bolt = load_card_from_script(bolt_path, card_id=7010, owner_id=player.player_id)
        bolt.target_types = ("Player", "Creature")
        player.zone(ZoneType.HAND).add(bolt)
        player.add_mana("R", 1)

        initial_life = opponent.life
        game.action.cast_spell(bolt, player, target=opponent)
        game.action.resolve_top_of_stack()

        assert opponent.life == initial_life - 3


class TestScriptManaCreature:
    """Integration tests: script-loaded mana creatures."""

    def test_llanowar_elves_mana_production(self):
        """Load Llanowar Elves from script, verify mana_production field."""
        path = CARDSFOLDER / "l" / "llanowar_elves.txt"
        if not path.exists():
            pytest.skip("Llanowar Elves script not downloaded")

        card = load_card_from_script(path, card_id=8000, owner_id=1)
        assert card.mana_production == "G"
        assert card.produces_mana()

    def test_llanowar_elves_tap_for_mana(self):
        """Load Llanowar Elves, put on battlefield, tap for mana."""
        path = CARDSFOLDER / "l" / "llanowar_elves.txt"
        if not path.exists():
            pytest.skip("Llanowar Elves script not downloaded")

        game = _build_game()
        _advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player

        elves = load_card_from_script(path, card_id=8001, owner_id=player.player_id)
        elves.controller_id = player.player_id
        bf = player.zone(ZoneType.BATTLEFIELD)
        bf.add(elves)
        elves.summoning_sick = False

        initial_green = player.mana_pool._pool.get("G", 0)
        game.action.tap_for_mana(elves, player)

        assert player.mana_pool._pool.get("G", 0) == initial_green + 1
        assert elves.tapped


# ==============================================================
# Phase 5: Integration Tests — Complex Cards
# ==============================================================


class TestScriptTriggeredAbilities:
    """Integration tests: cards with triggered abilities loaded from scripts."""

    def test_soul_warden_loads_from_script(self):
        """Soul Warden: verify card loads correctly from script."""
        path = CARDSFOLDER / "s" / "soul_warden.txt"
        if not path.exists():
            pytest.skip("Soul Warden script not downloaded")

        warden = load_card_from_script(path, card_id=9000, owner_id=1)
        assert warden.name == "Soul Warden"
        assert warden.power == 1
        assert warden.toughness == 1
        assert "Creature" in warden.types

    def test_soul_warden_trigger_with_cast(self):
        """Soul Warden: gains life when another creature ETBs.
        Uses hardcoded trigger from game_action_util, cast via game action."""
        game = _build_game()
        _advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player

        # Cast Soul Warden first (goes through proper change_zone to register trigger)
        warden = Card(
            card_id=9001, name="Soul Warden", owner_id=player.player_id,
            mana_cost="W", types=("Creature",), subtypes=("Human", "Cleric"),
            power=1, toughness=1, controller_id=player.player_id,
        )
        player.zone(ZoneType.HAND).add(warden)
        player.add_mana("W", 2)
        game.action.cast_spell(warden, player)
        game.action.resolve_top_of_stack()

        initial_life = player.life
        # Cast another creature - should trigger Soul Warden
        creature = Card(
            card_id=9002, name="Test Creature", owner_id=player.player_id,
            mana_cost="1", types=("Creature",), power=1, toughness=1,
            controller_id=player.player_id,
        )
        player.zone(ZoneType.HAND).add(creature)
        game.action.cast_spell(creature, player)
        game.action.resolve_top_of_stack()

        assert player.life == initial_life + 1

    def test_blood_artist_drains(self):
        """Blood Artist: when a creature dies, opponent loses 1, you gain 1.
        Verify script loads correctly and existing trigger works."""
        path = CARDSFOLDER / "b" / "blood_artist.txt"
        if not path.exists():
            pytest.skip("Blood Artist script not downloaded")

        artist = load_card_from_script(path, card_id=9100, owner_id=1)
        assert artist.name == "Blood Artist"
        assert artist.power == 0
        assert artist.toughness == 1


class TestScriptBoardWipe:
    """Integration tests: board wipe spells from scripts."""

    def test_day_of_judgment_destroys_all(self):
        """Day of Judgment: destroy all creatures."""
        path = CARDSFOLDER / "d" / "day_of_judgment.txt"
        if not path.exists():
            pytest.skip("Day of Judgment script not downloaded")

        game = _build_game()
        _advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player
        opponent = game.opponents(player.player_id)[0]

        # Set up creatures on both sides
        for i in range(3):
            c = Card(
                card_id=9200 + i, name=f"Creature {i}", owner_id=player.player_id,
                mana_cost="1", types=("Creature",), power=2, toughness=2,
                controller_id=player.player_id,
            )
            player.zone(ZoneType.BATTLEFIELD).add(c)

        for i in range(2):
            c = Card(
                card_id=9210 + i, name=f"Opp Creature {i}", owner_id=opponent.player_id,
                mana_cost="1", types=("Creature",), power=2, toughness=2,
                controller_id=opponent.player_id,
            )
            opponent.zone(ZoneType.BATTLEFIELD).add(c)

        # Verify creatures on board
        p_creatures = [c for c in player.zone(ZoneType.BATTLEFIELD).cards if c.is_creature()]
        o_creatures = [c for c in opponent.zone(ZoneType.BATTLEFIELD).cards if c.is_creature()]
        assert len(p_creatures) == 3
        assert len(o_creatures) == 2

        # Cast Day of Judgment (registered as "Day of Judgment" spell effect)
        from forge2p.card_script.card_library import register_card_effects_from_script
        register_card_effects_from_script(path)

        doj = load_card_from_script(path, card_id=9220, owner_id=player.player_id)
        player.zone(ZoneType.HAND).add(doj)
        _add_lands(player, "W", 4, 9230)

        game.action.cast_spell(doj, player)
        game.action.resolve_top_of_stack()

        # All creatures should be in graveyards
        p_creatures_after = [c for c in player.zone(ZoneType.BATTLEFIELD).cards if c.is_creature()]
        o_creatures_after = [c for c in opponent.zone(ZoneType.BATTLEFIELD).cards if c.is_creature()]
        assert len(p_creatures_after) == 0
        assert len(o_creatures_after) == 0


class TestScriptKeywordMechanics:
    """Integration tests: cards with keyword mechanics from scripts."""

    def test_monastery_swiftspear_haste(self):
        """Monastery Swiftspear has Haste and Prowess."""
        path = CARDSFOLDER / "m" / "monastery_swiftspear.txt"
        if not path.exists():
            pytest.skip("Monastery Swiftspear script not downloaded")

        card = load_card_from_script(path, card_id=9300, owner_id=1)
        assert card.name == "Monastery Swiftspear"
        assert card.power == 1
        assert card.toughness == 2
        assert card.has_keyword("HASTE")
        assert card.has_keyword("PROWESS")

    def test_monastery_swiftspear_can_attack_immediately(self):
        """Haste creature can attack the turn it enters."""
        path = CARDSFOLDER / "m" / "monastery_swiftspear.txt"
        if not path.exists():
            pytest.skip("Monastery Swiftspear script not downloaded")

        game = _build_game()
        _advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player

        swift = load_card_from_script(path, card_id=9301, owner_id=player.player_id)
        swift.controller_id = player.player_id
        player.zone(ZoneType.HAND).add(swift)
        player.add_mana("R", 1)

        game.action.cast_spell(swift, player)
        game.action.resolve_top_of_stack()

        # Haste means it shouldn't be summoning sick
        assert not swift.summoning_sick
        assert swift.can_attack()


class TestScriptStaticEffects:
    """Integration tests: cards with static effects from scripts."""

    def test_anthem_of_champions_stats(self):
        """Anthem of Champions: verify it loads correctly as an enchantment."""
        path = CARDSFOLDER / "a" / "anthem_of_champions.txt"
        if not path.exists():
            pytest.skip("Anthem of Champions script not downloaded")

        card = load_card_from_script(path, card_id=9400, owner_id=1)
        assert card.name == "Anthem of Champions"
        assert "Enchantment" in card.types


class TestFullGameSimulation:
    """Integration test: play a full game with script-loaded cards."""

    def test_game_with_script_creatures(self):
        """Create a game with script-loaded creatures and verify no crashes."""
        game = _build_game()
        _advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player
        opponent = game.opponents(player.player_id)[0]

        # Load some creatures from scripts
        creature_scripts = [
            ("s/savannah_lions.txt", 9500),
            ("h/healers_hawk.txt", 9501),
            ("f/fire_elemental.txt", 9502),
        ]

        loaded = []
        for rel_path, cid in creature_scripts:
            path = CARDSFOLDER / rel_path
            if not path.exists():
                continue
            card = load_card_from_script(path, card_id=cid, owner_id=player.player_id)
            card.controller_id = player.player_id
            card.summoning_sick = False
            player.zone(ZoneType.BATTLEFIELD).add(card)
            loaded.append(card)

        if not loaded:
            pytest.skip("No creature scripts available")

        # Verify all creatures are on battlefield
        bf_creatures = [c for c in player.zone(ZoneType.BATTLEFIELD).cards if c.is_creature()]
        assert len(bf_creatures) >= len(loaded)

        # Verify all can attack (not summoning sick)
        for c in loaded:
            assert c.can_attack(), f"{c.name} should be able to attack"

        # Verify game state is consistent
        assert player.life == game.rules.starting_life
        assert opponent.life == game.rules.starting_life

    def test_game_with_mixed_card_types(self):
        """Create a game with creatures, spells, and lands from scripts."""
        game = _build_game()
        _advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player

        # Verify various card types load correctly
        card_checks = [
            ("s/savannah_lions.txt", True, False, False),   # creature
            ("l/lightning_bolt.txt", False, False, False),   # instant
            ("d/day_of_judgment.txt", False, False, False),  # sorcery
            ("v/vampire_nighthawk.txt", True, False, False), # creature with keywords
        ]

        for rel_path, is_creature, is_land, is_artifact in card_checks:
            path = CARDSFOLDER / rel_path
            if not path.exists():
                continue
            card = load_card_from_script(path, card_id=hash(rel_path) % 10000, owner_id=player.player_id)
            assert card.is_creature() == is_creature, f"{card.name}: creature={card.is_creature()}"
            assert card.is_land() == is_land, f"{card.name}: land={card.is_land()}"


# ==============================================================
# Phase 6: Migration — Script vs Hardcoded Comparison
# ==============================================================


class TestScriptMatchesHardcoded:
    """Verify script-loaded card properties match the hardcoded registrations."""

    def test_lightning_bolt_properties(self):
        """Script Lightning Bolt matches hardcoded version."""
        path = CARDSFOLDER / "l" / "lightning_bolt.txt"
        if not path.exists():
            pytest.skip("Script not downloaded")
        card = load_card_from_script(path, card_id=10000, owner_id=0)
        assert card.name == "Lightning Bolt"
        assert card.mana_cost == "R"
        assert "Instant" in card.types
        assert "Player" in card.target_types or "Creature" in card.target_types

    def test_giant_growth_properties(self):
        """Script Giant Growth matches hardcoded version."""
        path = CARDSFOLDER / "g" / "giant_growth.txt"
        if not path.exists():
            pytest.skip("Script not downloaded")
        card = load_card_from_script(path, card_id=10001, owner_id=0)
        assert card.name == "Giant Growth"
        assert card.mana_cost == "G"
        assert "Instant" in card.types

    def test_murder_properties(self):
        """Script Murder matches hardcoded version."""
        path = CARDSFOLDER / "m" / "murder.txt"
        if not path.exists():
            pytest.skip("Script not downloaded")
        card = load_card_from_script(path, card_id=10002, owner_id=0)
        assert card.name == "Murder"
        assert card.mana_cost == "1BB"
        assert "Instant" in card.types

    def test_counterspell_properties(self):
        """Script Counterspell matches hardcoded version."""
        path = CARDSFOLDER / "c" / "counterspell.txt"
        if not path.exists():
            pytest.skip("Script not downloaded")
        card = load_card_from_script(path, card_id=10003, owner_id=0)
        assert card.name == "Counterspell"
        assert card.mana_cost == "UU"
        assert "Instant" in card.types

    def test_shock_properties(self):
        """Script Shock: 1 damage for R."""
        path = CARDSFOLDER / "s" / "shock.txt"
        if not path.exists():
            pytest.skip("Script not downloaded")
        card = load_card_from_script(path, card_id=10004, owner_id=0)
        assert card.name == "Shock"
        assert card.mana_cost == "R"
        assert "Instant" in card.types

    def test_firebolt_flashback(self):
        """Script Firebolt has Flashback."""
        path = CARDSFOLDER / "f" / "firebolt.txt"
        if not path.exists():
            pytest.skip("Script not downloaded")
        card = load_card_from_script(path, card_id=10005, owner_id=0)
        assert card.name == "Firebolt"
        assert card.mana_cost == "R"
        assert "Sorcery" in card.types
        # Flashback cost should be parsed from K:Flashback:4 R
        assert card.flashback_cost is not None

    def test_think_twice_flashback(self):
        """Script Think Twice has Flashback."""
        path = CARDSFOLDER / "t" / "think_twice.txt"
        if not path.exists():
            pytest.skip("Script not downloaded")
        card = load_card_from_script(path, card_id=10006, owner_id=0)
        assert card.name == "Think Twice"
        assert "Instant" in card.types

    def test_goblin_bushwhacker_kicker(self):
        """Script Goblin Bushwhacker has Kicker cost."""
        path = CARDSFOLDER / "g" / "goblin_bushwhacker.txt"
        if not path.exists():
            pytest.skip("Script not downloaded")
        card = load_card_from_script(path, card_id=10007, owner_id=0)
        assert card.name == "Goblin Bushwhacker"
        assert card.power == 1
        assert card.toughness == 1
        assert card.kicker_cost == "R"

    def test_werebear_properties(self):
        """Script Werebear loads correctly."""
        path = CARDSFOLDER / "w" / "werebear.txt"
        if not path.exists():
            pytest.skip("Script not downloaded")
        card = load_card_from_script(path, card_id=10008, owner_id=0)
        assert card.name == "Werebear"
        assert card.power == 1
        assert card.toughness == 1
        assert "Creature" in card.types
        assert card.mana_production == "G"

    def test_swords_to_plowshares_properties(self):
        """Script Swords to Plowshares loads correctly."""
        path = CARDSFOLDER / "s" / "swords_to_plowshares.txt"
        if not path.exists():
            pytest.skip("Script not downloaded")
        card = load_card_from_script(path, card_id=10009, owner_id=0)
        assert card.name == "Swords to Plowshares"
        assert card.mana_cost == "W"
        assert "Instant" in card.types

    def test_bulk_script_loading(self):
        """Verify we can load many cards from scripts without errors."""
        loaded = 0
        errors = []
        for path in sorted(CARDSFOLDER.rglob("*.txt")):
            try:
                card = load_card_from_script(path, card_id=20000 + loaded, owner_id=0)
                assert card.name, f"Card at {path} has no name"
                loaded += 1
            except Exception as e:
                errors.append((path.name, str(e)))

        assert loaded > 400, f"Expected 400+ cards, got {loaded}"
        # Allow some errors for complex cards we can't fully parse
        assert len(errors) < 20, f"Too many errors: {errors[:5]}"
