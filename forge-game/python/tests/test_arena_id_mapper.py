"""Tests for ArenaIdMapper: cache, lookup, bulk_resolve, CSV scanning."""

import json
import os
import tempfile
from unittest.mock import patch, MagicMock

import pytest

from forge2p.data.arena_id_mapper import (
    ArenaIdMapper,
    _extract_arena_ids_from_value,
    _KNOWN_TOKENS,
    is_ability_id,
    scan_csv_for_ids,
)


class TestExtractArenaIds:
    def test_pipe_separated(self):
        ids = _extract_arena_ids_from_value("93757|95194|93863")
        assert ids == {93757, 95194, 93863}

    def test_single_id(self):
        ids = _extract_arena_ids_from_value("95194")
        assert ids == {95194}

    def test_empty_string(self):
        assert _extract_arena_ids_from_value("") == set()

    def test_none_like(self):
        assert _extract_arena_ids_from_value("  ") == set()

    def test_non_numeric(self):
        assert _extract_arena_ids_from_value("abc|def") == set()

    def test_mixed(self):
        ids = _extract_arena_ids_from_value("93757|abc|95194")
        assert ids == {93757, 95194}


class TestArenaIdMapper:
    def test_empty_cache(self, tmp_path):
        cache_path = str(tmp_path / "cache.json")
        mapper = ArenaIdMapper(cache_path)
        assert mapper.cache_size == 0
        assert mapper.lookup(95194) is None
        assert mapper.card_name(95194) is None

    def test_save_and_load(self, tmp_path):
        cache_path = str(tmp_path / "cache.json")
        mapper = ArenaIdMapper(cache_path)

        # Manually populate cache
        mapper._cache["95194"] = {
            "name": "Island",
            "mana_cost": "",
            "cmc": 0.0,
            "type_line": "Basic Land — Island",
            "power": None,
            "toughness": None,
            "colors": [],
            "keywords": [],
            "set": "fdn",
        }
        mapper.save()

        # Load into new mapper
        mapper2 = ArenaIdMapper(cache_path)
        assert mapper2.cache_size == 1
        assert mapper2.card_name(95194) == "Island"

    def test_lookup_returns_entry(self, tmp_path):
        cache_path = str(tmp_path / "cache.json")
        mapper = ArenaIdMapper(cache_path)
        mapper._cache["93757"] = {
            "name": "Kaito, Cunning Infiltrator",
            "mana_cost": "{1}{U}{B}",
            "cmc": 3.0,
            "type_line": "Legendary Planeswalker — Kaito",
            "power": None,
            "toughness": None,
            "colors": ["U", "B"],
            "keywords": [],
            "set": "fdn",
        }
        entry = mapper.lookup(93757)
        assert entry is not None
        assert entry["name"] == "Kaito, Cunning Infiltrator"
        assert entry["cmc"] == 3.0

    def test_non_card_id(self, tmp_path):
        cache_path = str(tmp_path / "cache.json")
        mapper = ArenaIdMapper(cache_path)
        mapper._cache["175796"] = {"name": None, "type": "ability_or_token"}

        assert mapper.card_name(175796) is None
        entry = mapper.lookup(175796)
        assert entry is not None
        assert entry["type"] == "ability_or_token"

    def test_stats(self, tmp_path):
        cache_path = str(tmp_path / "cache.json")
        mapper = ArenaIdMapper(cache_path)
        mapper._cache["95194"] = {"name": "Island", "set": "fdn"}
        mapper._cache["93757"] = {"name": "Kaito, Cunning Infiltrator", "set": "fdn"}
        mapper._cache["175796"] = {"name": None, "type": "ability_or_token"}

        stats = mapper.stats()
        assert stats["total"] == 3
        assert stats["cards"] == 2
        assert stats["non_cards"] == 1

    def test_fetch_and_cache_uses_cache(self, tmp_path):
        """If ID is already cached, no API call should be made."""
        cache_path = str(tmp_path / "cache.json")
        mapper = ArenaIdMapper(cache_path)
        mapper._cache["95194"] = {"name": "Island"}

        result = mapper.fetch_and_cache(95194)
        assert result["name"] == "Island"

    @patch("forge2p.data.arena_id_mapper.urllib.request.urlopen")
    def test_fetch_and_cache_api_call(self, mock_urlopen, tmp_path):
        """Test fetching from Scryfall API (mocked)."""
        cache_path = str(tmp_path / "cache.json")
        mapper = ArenaIdMapper(cache_path)

        mock_response = MagicMock()
        mock_response.read.return_value = json.dumps({
            "name": "Island",
            "mana_cost": "",
            "cmc": 0.0,
            "type_line": "Basic Land — Island",
            "power": None,
            "toughness": None,
            "colors": [],
            "keywords": [],
            "set": "fdn",
        }).encode("utf-8")
        mock_response.__enter__ = lambda s: s
        mock_response.__exit__ = MagicMock(return_value=False)
        mock_urlopen.return_value = mock_response

        result = mapper.fetch_and_cache(95194)
        assert result is not None
        assert result["name"] == "Island"
        assert mapper.cache_size == 1
        mock_urlopen.assert_called_once()

    @patch("forge2p.data.arena_id_mapper.urllib.request.urlopen")
    def test_fetch_and_cache_404_known_token(self, mock_urlopen, tmp_path):
        """Test that 404 for a known token ID resolves via _KNOWN_TOKENS."""
        import urllib.error

        cache_path = str(tmp_path / "cache.json")
        mapper = ArenaIdMapper(cache_path)

        mock_urlopen.side_effect = urllib.error.HTTPError(
            url="", code=404, msg="Not Found", hdrs=None, fp=None  # type: ignore
        )

        result = mapper.fetch_and_cache(94156)  # Cat Token
        assert result is not None
        assert result["name"] == "Cat Token"
        assert result["type"] == "token"
        assert result["type_line"] == "Token Creature — Cat"
        assert mapper.cache_size == 1

    @patch("forge2p.data.arena_id_mapper.urllib.request.urlopen")
    def test_fetch_and_cache_404_unknown_token(self, mock_urlopen, tmp_path):
        """Test that 404 for an unknown non-ability ID is cached as unknown_token."""
        import urllib.error

        cache_path = str(tmp_path / "cache.json")
        mapper = ArenaIdMapper(cache_path)

        mock_urlopen.side_effect = urllib.error.HTTPError(
            url="", code=404, msg="Not Found", hdrs=None, fp=None  # type: ignore
        )

        # Use a low ID that is not in _KNOWN_TOKENS and not an ability
        result = mapper.fetch_and_cache(9999)
        assert result is not None
        assert result["name"] is None
        assert result["type"] == "unknown_token"

    def test_fetch_and_cache_ability_id_skips_network(self, tmp_path):
        """Ability IDs (>=10000, not in token map) are cached without API call."""
        cache_path = str(tmp_path / "cache.json")
        mapper = ArenaIdMapper(cache_path)

        result = mapper.fetch_and_cache(175796)
        assert result is not None
        assert result["name"] is None
        assert result["type"] == "ability"
        assert mapper.cache_size == 1

    @patch("forge2p.data.arena_id_mapper.urllib.request.urlopen")
    def test_bulk_resolve(self, mock_urlopen, tmp_path):
        """Test bulk_resolve with mocked API."""
        cache_path = str(tmp_path / "cache.json")
        mapper = ArenaIdMapper(cache_path)

        # Pre-cache one ID
        mapper._cache["95194"] = {"name": "Island"}

        def make_response(name: str):
            mock = MagicMock()
            mock.read.return_value = json.dumps({
                "name": name,
                "mana_cost": "",
                "cmc": 0.0,
                "type_line": f"Card - {name}",
                "colors": [],
                "keywords": [],
                "set": "fdn",
            }).encode("utf-8")
            mock.__enter__ = lambda s: s
            mock.__exit__ = MagicMock(return_value=False)
            return mock

        mock_urlopen.return_value = make_response("Plains")

        result = mapper.bulk_resolve({95194, 95195}, delay=0)
        assert mapper.cache_size == 2
        # 95194 was already cached, so only 95195 fetched
        assert mock_urlopen.call_count == 1


class TestScanCsvForIds:
    def test_scan_small_csv(self, tmp_path):
        """Test scanning a small CSV file for Arena IDs."""
        csv_path = str(tmp_path / "test.csv")
        with open(csv_path, "w") as f:
            f.write("expansion,opening_hand,user_turn_1_lands_played,user_turn_1_creatures_cast\n")
            f.write("FDN,93757|95194|93863,95194,93757\n")
            f.write("FDN,95195|93800,,\n")

        ids = scan_csv_for_ids(csv_path)
        assert 93757 in ids
        assert 95194 in ids
        assert 93863 in ids
        assert 95195 in ids
        assert 93800 in ids

    def test_scan_max_games(self, tmp_path):
        csv_path = str(tmp_path / "test.csv")
        with open(csv_path, "w") as f:
            f.write("expansion,opening_hand\n")
            f.write("FDN,93757|95194\n")
            f.write("FDN,93800|93801\n")
            f.write("FDN,93900|93901\n")

        ids = scan_csv_for_ids(csv_path, max_games=1)
        assert 93757 in ids
        assert 95194 in ids
        # Second row should not be included
        assert 93800 not in ids


class TestTokenMap:
    def test_known_tokens_have_names(self):
        """All entries in _KNOWN_TOKENS should have a name."""
        for aid, entry in _KNOWN_TOKENS.items():
            assert entry["name"] is not None, f"Token {aid} has no name"
            assert entry["type_line"], f"Token {aid} has no type_line"

    def test_known_token_ids_are_in_range(self):
        """Token IDs should be in the 94xxx range for FDN."""
        for aid in _KNOWN_TOKENS:
            assert 90000 <= aid <= 99999, f"Token {aid} outside expected range"


class TestIsAbilityId:
    def test_ability_ids(self):
        assert is_ability_id(175796) is True
        assert is_ability_id(100001) is True
        assert is_ability_id(200000) is True

    def test_card_ids(self):
        assert is_ability_id(93757) is False
        assert is_ability_id(95194) is False
        assert is_ability_id(9999) is False
        assert is_ability_id(10001) is False  # 5-digit card IDs are not abilities

    def test_known_tokens_are_not_abilities(self):
        """Known token IDs should NOT be classified as abilities."""
        for aid in _KNOWN_TOKENS:
            assert is_ability_id(aid) is False, f"Token {aid} misclassified as ability"


class TestStatsTokensAndAbilities:
    def test_stats_reports_tokens_and_abilities(self, tmp_path):
        cache_path = str(tmp_path / "cache.json")
        mapper = ArenaIdMapper(cache_path)
        mapper._cache["95194"] = {"name": "Island", "set": "fdn"}
        mapper._cache["94156"] = {"name": "Cat Token", "type": "token", "type_line": "Token Creature — Cat"}
        mapper._cache["175796"] = {"name": None, "type": "ability"}
        mapper._cache["99999"] = {"name": None, "type": "unknown_token"}

        stats = mapper.stats()
        assert stats["total"] == 4
        assert stats["cards"] == 2  # Island + Cat Token both have names
        assert stats["tokens"] == 1
        assert stats["abilities"] == 1
