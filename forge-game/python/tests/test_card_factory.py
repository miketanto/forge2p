"""Tests for ReplayCardFactory: Tier 1 and Tier 2 card creation."""

import os

import pytest

from forge2p.card import Card
from forge2p.card_script.card_database import CardDatabase
from forge2p.data.arena_id_mapper import ArenaIdMapper
from forge2p.data.card_factory import (
    ReplayCardFactory,
    _parse_type_line,
    _parse_scryfall_mana_cost,
    _infer_mana_production,
)


@pytest.fixture
def mapper(tmp_path) -> ArenaIdMapper:
    """Mapper with sample Scryfall cache data."""
    cache_path = str(tmp_path / "cache.json")
    m = ArenaIdMapper(cache_path)
    m._cache = {
        "95194": {
            "name": "Island",
            "mana_cost": "",
            "cmc": 0.0,
            "type_line": "Basic Land — Island",
            "power": None,
            "toughness": None,
            "colors": [],
            "keywords": [],
            "set": "fdn",
        },
        "93863": {
            "name": "Aegis Turtle",
            "mana_cost": "{U}",
            "cmc": 1.0,
            "type_line": "Creature — Turtle",
            "power": "0",
            "toughness": "5",
            "colors": ["U"],
            "keywords": [],
            "set": "fdn",
        },
        "93757": {
            "name": "Kaito, Cunning Infiltrator",
            "mana_cost": "{1}{U}{B}",
            "cmc": 3.0,
            "type_line": "Legendary Planeswalker — Kaito",
            "power": None,
            "toughness": None,
            "colors": ["U", "B"],
            "keywords": [],
            "set": "fdn",
        },
        "99999": {
            "name": "Apothecary Stomper",
            "mana_cost": "{4}{G}{G}",
            "cmc": 6.0,
            "type_line": "Creature — Elephant",
            "power": "4",
            "toughness": "4",
            "colors": ["G"],
            "keywords": ["Vigilance"],
            "set": "fdn",
        },
        "88888": {
            "name": "Star Pupil",
            "mana_cost": "{W}",
            "cmc": 1.0,
            "type_line": "Creature — Human Wizard",
            "power": "0",
            "toughness": "0",
            "colors": ["W"],
            "keywords": [],
            "set": "fdn",
        },
        "175796": {"name": None, "type": "ability_or_token"},
    }
    return m


class TestParseTypeLine:
    def test_creature(self):
        types, subtypes = _parse_type_line("Creature — Turtle")
        assert "CREATURE" in types
        assert "Turtle" in subtypes

    def test_basic_land(self):
        types, subtypes = _parse_type_line("Basic Land — Island")
        assert "BASIC" in types
        assert "LAND" in types
        assert "Island" in subtypes

    def test_legendary_planeswalker(self):
        types, subtypes = _parse_type_line("Legendary Planeswalker — Kaito")
        assert "LEGENDARY" in types
        assert "PLANESWALKER" in types
        assert "Kaito" in subtypes

    def test_artifact_creature(self):
        types, subtypes = _parse_type_line("Artifact Creature — Wall")
        assert "ARTIFACT" in types
        assert "CREATURE" in types
        assert "Wall" in subtypes

    def test_instant(self):
        types, subtypes = _parse_type_line("Instant")
        assert "INSTANT" in types
        assert subtypes == ()

    def test_empty(self):
        types, subtypes = _parse_type_line("")
        assert types == ()
        assert subtypes == ()


class TestParseManaCost:
    def test_normal_cost(self):
        assert _parse_scryfall_mana_cost("{1}{U}{B}") == "1 U B"

    def test_empty(self):
        assert _parse_scryfall_mana_cost("") is None

    def test_colorless(self):
        assert _parse_scryfall_mana_cost("{3}") == "3"

    def test_mono_color(self):
        assert _parse_scryfall_mana_cost("{U}") == "U"

    def test_high_cmc(self):
        assert _parse_scryfall_mana_cost("{4}{G}{G}") == "4 G G"


class TestInferManaProduction:
    def test_basic_lands(self):
        assert _infer_mana_production("Island", "Basic Land — Island") == "U"
        assert _infer_mana_production("Plains", "Basic Land — Plains") == "W"
        assert _infer_mana_production("Swamp", "Basic Land — Swamp") == "B"
        assert _infer_mana_production("Mountain", "Basic Land — Mountain") == "R"
        assert _infer_mana_production("Forest", "Basic Land — Forest") == "G"

    def test_non_land(self):
        assert _infer_mana_production("Aegis Turtle", "Creature — Turtle") is None


class TestReplayCardFactory:
    def test_tier2_creature(self, mapper):
        """Test Tier 2 card creation from Scryfall cache."""
        factory = ReplayCardFactory(mapper, cardsfolder="/nonexistent")
        card = factory.create_card("Aegis Turtle")
        assert card.name == "Aegis Turtle"
        assert card.is_creature()
        assert card.power == 0
        assert card.toughness == 5
        assert card.mana_cost == "U"

    def test_tier2_land(self, mapper):
        """Test Tier 2 land with mana production."""
        factory = ReplayCardFactory(mapper, cardsfolder="/nonexistent")
        card = factory.create_card("Island")
        assert card.name == "Island"
        assert card.is_land()
        assert card.mana_production == "U"

    def test_tier2_planeswalker(self, mapper):
        """Test Tier 2 planeswalker (no P/T)."""
        factory = ReplayCardFactory(mapper, cardsfolder="/nonexistent")
        card = factory.create_card("Kaito, Cunning Infiltrator")
        assert card.name == "Kaito, Cunning Infiltrator"
        assert card.power is None
        assert card.toughness is None
        assert card.mana_cost == "1 U B"

    def test_tier2_with_keywords(self, mapper):
        """Test Tier 2 card with keywords from Scryfall."""
        factory = ReplayCardFactory(mapper, cardsfolder="/nonexistent")
        card = factory.create_card("Apothecary Stomper")
        assert card.name == "Apothecary Stomper"
        assert card.has_keyword("VIGILANCE")
        assert card.power == 4
        assert card.toughness == 4

    def test_unknown_card(self, mapper):
        """Test creating a completely unknown card returns minimal stub."""
        factory = ReplayCardFactory(mapper, cardsfolder="/nonexistent")
        card = factory.create_card("Totally Fake Card")
        assert card.name == "Totally Fake Card"
        assert card.types == ()

    def test_tier1_from_cardsfolder(self, mapper):
        """Test Tier 1 card creation when cardsfolder is available."""
        cardsfolder = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "cardsfolder",
        )
        if not os.path.isdir(cardsfolder):
            pytest.skip("cardsfolder not available")

        factory = ReplayCardFactory(mapper, cardsfolder=cardsfolder)
        # Check if Aegis Turtle exists in the cardsfolder
        if "Aegis Turtle" in factory._tier1_names:
            card = factory.create_card("Aegis Turtle")
            assert card.name == "Aegis Turtle"
            assert card.card_script is not None  # Tier 1 has CardScript

    def test_coverage_report(self, mapper):
        factory = ReplayCardFactory(mapper, cardsfolder="/nonexistent")
        report = factory.coverage_report()
        assert "tier1" in report
        assert "tier2" in report
        assert "unknown" in report
        # With no cardsfolder, everything should be tier2
        assert report["tier1"] == 0
        assert report["tier2"] > 0

    def test_auto_id_increment(self, mapper):
        factory = ReplayCardFactory(mapper, cardsfolder="/nonexistent")
        card1 = factory.create_card("Island")
        card2 = factory.create_card("Island")
        assert card1.card_id != card2.card_id

    def test_explicit_card_id(self, mapper):
        factory = ReplayCardFactory(mapper, cardsfolder="/nonexistent")
        card = factory.create_card("Island", card_id=42)
        assert card.card_id == 42

    def test_controller_id_set(self, mapper):
        factory = ReplayCardFactory(mapper, cardsfolder="/nonexistent")
        card = factory.create_card("Aegis Turtle", owner_id=1)
        assert card.owner_id == 1
        assert card.controller_id == 1


class TestCardFeatureEncoderCompatibility:
    """Test that cards created by the factory work with CardFeatureEncoder."""

    def test_descriptor_values(self, mapper):
        """All Tier 2 cards should produce valid descriptor vectors of the declared size."""
        from forge2p.features.observation_encoder import CardFeatureEncoder, CardTemplateVocab

        factory = ReplayCardFactory(mapper, cardsfolder="/nonexistent")
        vocab = CardTemplateVocab()
        encoder = CardFeatureEncoder(vocab)

        for name in ["Aegis Turtle", "Island", "Kaito, Cunning Infiltrator", "Apothecary Stomper"]:
            card = factory.create_card(name)
            desc = encoder.descriptor_values(card)
            assert len(desc) == encoder.descriptor_size, (
                f"Descriptor for {name} has {len(desc)} elements, expected {encoder.descriptor_size}"
            )
            # All values should be finite floats
            assert all(isinstance(v, float) for v in desc), f"Non-float in descriptor for {name}"

    def test_vocab_index(self, mapper):
        """CardTemplateVocab should assign consistent indices."""
        from forge2p.features.observation_encoder import CardTemplateVocab

        factory = ReplayCardFactory(mapper, cardsfolder="/nonexistent")
        vocab = CardTemplateVocab()

        card1 = factory.create_card("Aegis Turtle")
        card2 = factory.create_card("Aegis Turtle")

        idx1 = vocab.index_for(card1)
        idx2 = vocab.index_for(card2)
        assert idx1 == idx2, "Same card template should get same vocab index"
