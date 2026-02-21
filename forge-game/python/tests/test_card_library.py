"""Tests for W4: Card Library + Integration Testing (Sprint 3)."""

from __future__ import annotations

import pytest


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
