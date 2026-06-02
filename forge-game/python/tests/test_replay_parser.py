"""Tests for replay_parser: CSV parsing, rank filtering, turn parsing."""

import os
import tempfile
from typing import List

import pytest

from forge2p.data.arena_id_mapper import ArenaIdMapper
from forge2p.data.replay_parser import (
    ReplayGame,
    ReplayTurn,
    _extract_raw_ids,
    _parse_float,
    _parse_int,
    _rank_at_least,
    _resolve_ids,
    _resolve_ids_with_fallback,
    parse_games,
    print_game_summary,
)


@pytest.fixture
def mapper(tmp_path) -> ArenaIdMapper:
    """Create a mapper with some pre-cached entries."""
    cache_path = str(tmp_path / "cache.json")
    m = ArenaIdMapper(cache_path)
    m._cache = {
        "95194": {"name": "Island", "type_line": "Basic Land — Island"},
        "95195": {"name": "Plains", "type_line": "Basic Land — Plains"},
        "95196": {"name": "Swamp", "type_line": "Basic Land — Swamp"},
        "93757": {"name": "Kaito, Cunning Infiltrator", "type_line": "Legendary Planeswalker — Kaito"},
        "93863": {"name": "Aegis Turtle", "type_line": "Creature — Turtle"},
        "93965": {"name": "Gleaming Barrier", "type_line": "Artifact Creature — Wall"},
        "93782": {"name": "Murder", "type_line": "Instant"},
        "93743": {"name": "Think Twice", "type_line": "Instant"},
        "93831": {"name": "Into the Flood Maw", "type_line": "Instant"},
        "70762": {"name": "Island", "type_line": "Basic Land — Island"},
        "175796": {"name": None, "type": "ability_or_token"},
    }
    return m


def _write_csv(tmp_path, rows: List[str], header: str = None) -> str:
    """Write a CSV file with the given header and rows."""
    csv_path = str(tmp_path / "test.csv")

    if header is None:
        # Minimal 17Lands-compatible header
        cols = [
            "expansion", "event_type", "draft_id", "draft_time", "build_index",
            "match_number", "game_number", "game_time",
            "rank", "opp_rank", "main_colors", "splash_colors",
            "on_play", "num_mulligans", "opp_num_mulligans", "opp_colors",
            "num_turns", "won",
            "candidate_hand_1", "candidate_hand_2", "candidate_hand_3",
            "candidate_hand_4", "candidate_hand_5", "candidate_hand_6",
            "candidate_hand_7", "opening_hand",
        ]
        # Add user_turn_1 columns (32)
        user_turn_suffixes = [
            "cards_drawn", "cards_tutored", "cards_discarded", "lands_played",
            "creatures_cast", "non_creatures_cast",
            "user_instants_sorceries_cast", "oppo_instants_sorceries_cast",
            "user_abilities", "oppo_abilities",
            "creatures_attacked", "creatures_blocked",
            "creatures_unblocked", "creatures_blocking",
            "oppo_combat_damage_taken", "user_combat_damage_taken",
            "user_creatures_killed_combat", "oppo_creatures_killed_combat",
            "user_creatures_killed_non_combat", "oppo_creatures_killed_non_combat",
            "user_mana_spent", "oppo_mana_spent",
            "eot_user_cards_in_hand", "eot_oppo_cards_in_hand",
            "eot_user_lands_in_play", "eot_oppo_lands_in_play",
            "eot_user_creatures_in_play", "eot_oppo_creatures_in_play",
            "eot_user_non_creatures_in_play", "eot_oppo_non_creatures_in_play",
            "eot_user_life", "eot_oppo_life",
        ]
        for suffix in user_turn_suffixes:
            cols.append(f"user_turn_1_{suffix}")

        # Add oppo_turn_1 columns (30 - no cards_drawn/cards_tutored)
        oppo_turn_suffixes = [s for s in user_turn_suffixes if s not in ("cards_drawn", "cards_tutored")]
        for suffix in oppo_turn_suffixes:
            cols.append(f"oppo_turn_1_{suffix}")

        # Add user_turn_2 and oppo_turn_2
        for suffix in user_turn_suffixes:
            cols.append(f"user_turn_2_{suffix}")
        for suffix in oppo_turn_suffixes:
            cols.append(f"oppo_turn_2_{suffix}")

        header = ",".join(cols)

    with open(csv_path, "w") as f:
        f.write(header + "\n")
        for row in rows:
            f.write(row + "\n")

    return csv_path


def _make_row(
    rank="platinum",
    main_colors="UB",
    opp_colors="WU",
    on_play="True",
    won="True",
    num_turns="2",
    opening_hand="93757|95194|93863",
    # Turn 1 user data
    t1_lands_played="95194",
    t1_creatures_cast="",
    t1_eot_hand="93757|93863",
    t1_eot_user_life="20.0",
    t1_eot_oppo_life="20.0",
    # Turn 1 oppo data
    o1_lands_played="70762",
    o1_eot_user_life="20.0",
    o1_eot_oppo_life="20.0",
    # Turn 2 user data
    t2_lands_played="",
    t2_creatures_cast="93863",
    t2_creatures_attacked="",
    t2_creatures_blocked="",
    t2_creatures_unblocked="",
    t2_creatures_blocking="",
    t2_user_abilities="",
    t2_oppo_abilities="",
    t2_oppo_instants_sorceries="",
    t2_user_creatures_killed_combat="",
    t2_oppo_creatures_killed_combat="",
    t2_user_creatures_killed_non_combat="",
    t2_oppo_creatures_killed_non_combat="",
    t2_cards_discarded="",
    t2_eot_hand="93757",
    t2_eot_user_life="20.0",
    t2_eot_oppo_life="18.0",
    # Turn 2 oppo data (empty = game over)
    o2_eot_user_life="",
    o2_eot_oppo_life="",
) -> str:
    """Build a CSV row matching the header from _write_csv."""
    # Metadata (26 columns)
    meta = [
        "FDN", "PremierDraft", "testdraft123", "2024-11-12", "0",
        "1", "1", "2024-11-12",
        rank, "None", main_colors, "",
        on_play, "0", "0", opp_colors,
        num_turns, won,
        "", "", "", "", "", "", "",  # candidate hands
        opening_hand,
    ]

    # User turn 1 (32 columns)
    ut1 = [
        "",  # cards_drawn
        "",  # cards_tutored
        "",  # cards_discarded
        t1_lands_played,
        t1_creatures_cast,
        "",  # non_creatures_cast
        "",  # user_instants_sorceries
        "",  # oppo_instants_sorceries
        "",  # user_abilities
        "",  # oppo_abilities
        "",  # creatures_attacked
        "",  # creatures_blocked
        "",  # creatures_unblocked
        "",  # creatures_blocking
        "0",  # oppo_combat_damage_taken
        "0",  # user_combat_damage_taken
        "",  # user_creatures_killed_combat
        "",  # oppo_creatures_killed_combat
        "",  # user_creatures_killed_non_combat
        "",  # oppo_creatures_killed_non_combat
        "0.0",  # user_mana_spent
        "0.0",  # oppo_mana_spent
        t1_eot_hand,  # eot_user_cards_in_hand
        "7.0",  # eot_oppo_cards_in_hand
        "95194",  # eot_user_lands_in_play
        "",  # eot_oppo_lands_in_play
        "",  # eot_user_creatures_in_play
        "",  # eot_oppo_creatures_in_play
        "",  # eot_user_non_creatures_in_play
        "",  # eot_oppo_non_creatures_in_play
        t1_eot_user_life,
        t1_eot_oppo_life,
    ]

    # Oppo turn 1 (30 columns)
    ot1 = [
        "",  # cards_discarded
        o1_lands_played,
        "",  # creatures_cast
        "",  # non_creatures_cast
        "",  # user_instants_sorceries
        "",  # oppo_instants_sorceries
        "",  # user_abilities
        "",  # oppo_abilities
        "",  # creatures_attacked
        "",  # creatures_blocked
        "",  # creatures_unblocked
        "",  # creatures_blocking
        "0",  # oppo_combat_damage_taken
        "0",  # user_combat_damage_taken
        "",  # user_creatures_killed_combat
        "",  # oppo_creatures_killed_combat
        "",  # user_creatures_killed_non_combat
        "",  # oppo_creatures_killed_non_combat
        "0.0",  # user_mana_spent
        "0.0",  # oppo_mana_spent
        "93757|93863",  # eot_user_cards_in_hand
        "7.0",  # eot_oppo_cards_in_hand
        "95194",  # eot_user_lands_in_play
        "70762",  # eot_oppo_lands_in_play
        "",  # eot_user_creatures_in_play
        "",  # eot_oppo_creatures_in_play
        "",  # eot_user_non_creatures_in_play
        "",  # eot_oppo_non_creatures_in_play
        o1_eot_user_life,
        o1_eot_oppo_life,
    ]

    # User turn 2 (32 columns)
    ut2 = [
        "",  # cards_drawn
        "",  # cards_tutored
        t2_cards_discarded,  # cards_discarded
        t2_lands_played,
        t2_creatures_cast,
        "",  # non_creatures_cast
        "",  # user_instants_sorceries
        t2_oppo_instants_sorceries,  # oppo_instants_sorceries
        t2_user_abilities,  # user_abilities
        t2_oppo_abilities,  # oppo_abilities
        t2_creatures_attacked,  # creatures_attacked
        t2_creatures_blocked,  # creatures_blocked
        t2_creatures_unblocked,  # creatures_unblocked
        t2_creatures_blocking,  # creatures_blocking
        "2",  # oppo_combat_damage_taken
        "0",  # user_combat_damage_taken
        t2_user_creatures_killed_combat,  # user_creatures_killed_combat
        t2_oppo_creatures_killed_combat,  # oppo_creatures_killed_combat
        t2_user_creatures_killed_non_combat,  # user_creatures_killed_non_combat
        t2_oppo_creatures_killed_non_combat,  # oppo_creatures_killed_non_combat
        "1.0",  # user_mana_spent
        "0.0",  # oppo_mana_spent
        t2_eot_hand,
        "6.0",  # eot_oppo_cards_in_hand
        "95194",  # eot_user_lands_in_play
        "70762",  # eot_oppo_lands_in_play
        "93863",  # eot_user_creatures_in_play
        "",  # eot_oppo_creatures_in_play
        "",  # eot_user_non_creatures_in_play
        "",  # eot_oppo_non_creatures_in_play
        t2_eot_user_life,
        t2_eot_oppo_life,
    ]

    # Oppo turn 2 (30 columns) - may be empty
    ot2 = [
        "",  # cards_discarded
        "",  # lands_played
        "",  # creatures_cast
        "",  # non_creatures_cast
        "",  # user_instants_sorceries
        "",  # oppo_instants_sorceries
        "",  # user_abilities
        "",  # oppo_abilities
        "",  # creatures_attacked
        "",  # creatures_blocked
        "",  # creatures_unblocked
        "",  # creatures_blocking
        "",  # oppo_combat_damage_taken
        "",  # user_combat_damage_taken
        "",  # user_creatures_killed_combat
        "",  # oppo_creatures_killed_combat
        "",  # user_creatures_killed_non_combat
        "",  # oppo_creatures_killed_non_combat
        "",  # user_mana_spent
        "",  # oppo_mana_spent
        "",  # eot_user_cards_in_hand
        "",  # eot_oppo_cards_in_hand
        "",  # eot_user_lands_in_play
        "",  # eot_oppo_lands_in_play
        "",  # eot_user_creatures_in_play
        "",  # eot_oppo_creatures_in_play
        "",  # eot_user_non_creatures_in_play
        "",  # eot_oppo_non_creatures_in_play
        o2_eot_user_life,
        o2_eot_oppo_life,
    ]

    return ",".join(meta + ut1 + ot1 + ut2 + ot2)


class TestHelpers:
    def test_parse_float(self):
        assert _parse_float("3.5") == 3.5
        assert _parse_float("") == 0.0
        assert _parse_float("abc") == 0.0
        assert _parse_float("  ") == 0.0

    def test_parse_int(self):
        assert _parse_int("7") == 7
        assert _parse_int("7.0") == 7
        assert _parse_int("") == 0
        assert _parse_int("abc") == 0

    def test_rank_at_least(self):
        assert _rank_at_least("mythic", "platinum")
        assert _rank_at_least("diamond", "platinum")
        assert _rank_at_least("platinum", "platinum")
        assert not _rank_at_least("gold", "platinum")
        assert not _rank_at_least("bronze", "platinum")
        assert _rank_at_least("bronze", "bronze")

    def test_resolve_ids(self, mapper):
        names = _resolve_ids("93757|95194|93863", mapper)
        assert names == ["Kaito, Cunning Infiltrator", "Island", "Aegis Turtle"]

    def test_resolve_ids_skips_non_cards(self, mapper):
        names = _resolve_ids("93757|175796|95194", mapper)
        assert names == ["Kaito, Cunning Infiltrator", "Island"]

    def test_resolve_ids_empty(self, mapper):
        assert _resolve_ids("", mapper) == []
        assert _resolve_ids("  ", mapper) == []

    def test_extract_raw_ids(self):
        assert _extract_raw_ids("175796|12345") == [175796, 12345]
        assert _extract_raw_ids("") == []
        assert _extract_raw_ids("abc") == []

    def test_resolve_ids_with_fallback_includes_placeholders(self, mapper):
        """Unresolved non-ability IDs get ?<id> placeholders."""
        names = _resolve_ids_with_fallback("93757|99001|95194", mapper)
        assert names == ["Kaito, Cunning Infiltrator", "?99001", "Island"]

    def test_resolve_ids_with_fallback_skips_abilities(self, mapper):
        """Ability IDs (>=10000, not in token map) are dropped."""
        names = _resolve_ids_with_fallback("93757|175796", mapper)
        assert names == ["Kaito, Cunning Infiltrator"]


class TestParseGames:
    def test_parse_basic_game(self, tmp_path, mapper):
        row = _make_row()
        csv_path = _write_csv(tmp_path, [row])

        games = list(parse_games(csv_path, mapper))
        assert len(games) == 1

        game = games[0]
        assert game.rank == "platinum"
        assert game.main_colors == "UB"
        assert game.on_play is True
        assert game.won is True
        assert game.num_turns == 2
        assert "Kaito, Cunning Infiltrator" in game.opening_hand
        assert "Island" in game.opening_hand
        assert "Aegis Turtle" in game.opening_hand

    def test_turns_parsed(self, tmp_path, mapper):
        row = _make_row()
        csv_path = _write_csv(tmp_path, [row])

        game = list(parse_games(csv_path, mapper))[0]
        # Should have user turn 1, oppo turn 1, user turn 2
        user_turns = [t for t in game.turns if t.is_user_turn]
        oppo_turns = [t for t in game.turns if not t.is_user_turn]

        assert len(user_turns) == 2
        assert len(oppo_turns) == 1

        # Turn 1 user: played Island
        assert user_turns[0].turn_number == 1
        assert "Island" in user_turns[0].lands_played

        # Turn 2 user: cast Aegis Turtle
        assert user_turns[1].turn_number == 2
        assert "Aegis Turtle" in user_turns[1].creatures_cast

    def test_rank_filter(self, tmp_path, mapper):
        rows = [
            _make_row(rank="gold"),
            _make_row(rank="platinum"),
            _make_row(rank="diamond"),
        ]
        csv_path = _write_csv(tmp_path, rows)

        # Filter platinum+
        games = list(parse_games(csv_path, mapper, min_rank="platinum"))
        assert len(games) == 2
        ranks = {g.rank for g in games}
        assert ranks == {"platinum", "diamond"}

    def test_max_games(self, tmp_path, mapper):
        rows = [_make_row() for _ in range(5)]
        csv_path = _write_csv(tmp_path, rows)

        games = list(parse_games(csv_path, mapper, max_games=2))
        assert len(games) == 2

    def test_min_turns_filter(self, tmp_path, mapper):
        rows = [
            _make_row(num_turns="1"),
            _make_row(num_turns="5"),
        ]
        csv_path = _write_csv(tmp_path, rows)

        games = list(parse_games(csv_path, mapper, min_turns=3))
        assert len(games) == 1
        assert games[0].num_turns == 5

    def test_eot_snapshot(self, tmp_path, mapper):
        row = _make_row()
        csv_path = _write_csv(tmp_path, [row])

        game = list(parse_games(csv_path, mapper))[0]
        user_turn_1 = game.turns[0]

        assert "Island" in user_turn_1.eot_user_lands
        assert user_turn_1.eot_user_life == 20
        assert user_turn_1.eot_oppo_life == 20
        # Hand should have Kaito and Aegis Turtle
        assert "Kaito, Cunning Infiltrator" in user_turn_1.eot_user_hand
        assert "Aegis Turtle" in user_turn_1.eot_user_hand

    def test_combat_damage(self, tmp_path, mapper):
        row = _make_row()
        csv_path = _write_csv(tmp_path, [row])

        game = list(parse_games(csv_path, mapper))[0]
        user_turn_2 = [t for t in game.turns if t.is_user_turn][1]
        assert user_turn_2.oppo_combat_damage_taken == 2
        assert user_turn_2.eot_oppo_life == 18


class TestCombatFields:
    def test_creatures_blocked_and_unblocked(self, tmp_path, mapper):
        """Test parsing creatures_blocked and creatures_unblocked."""
        row = _make_row(
            t2_creatures_attacked="93863",
            t2_creatures_unblocked="93863",
        )
        csv_path = _write_csv(tmp_path, [row])
        game = list(parse_games(csv_path, mapper))[0]
        user_turn_2 = [t for t in game.turns if t.is_user_turn][1]
        assert "Aegis Turtle" in user_turn_2.creatures_attacked
        assert "Aegis Turtle" in user_turn_2.creatures_unblocked
        assert user_turn_2.creatures_blocked == []

    def test_creatures_blocking_parsed(self, tmp_path, mapper):
        """Test blocking data is parsed from the CSV."""
        row = _make_row(
            t2_creatures_attacked="93863",
            t2_creatures_blocked="93863",
            t2_creatures_blocking="93965",
        )
        csv_path = _write_csv(tmp_path, [row])
        game = list(parse_games(csv_path, mapper))[0]
        user_turn_2 = [t for t in game.turns if t.is_user_turn][1]
        assert "Aegis Turtle" in user_turn_2.creatures_blocked
        assert "Gleaming Barrier" in user_turn_2.creatures_blocking

    def test_ability_ids_parsed(self, tmp_path, mapper):
        """Test user_abilities and oppo_abilities are parsed as raw IDs."""
        row = _make_row(
            t2_user_abilities="175796|12345",
            t2_oppo_abilities="175800",
        )
        csv_path = _write_csv(tmp_path, [row])
        game = list(parse_games(csv_path, mapper))[0]
        user_turn_2 = [t for t in game.turns if t.is_user_turn][1]
        assert user_turn_2.user_ability_ids == [175796, 12345]
        assert user_turn_2.oppo_ability_ids == [175800]

    def test_cross_player_instants(self, tmp_path, mapper):
        """Test opponent instants during user's turn."""
        row = _make_row(
            t2_oppo_instants_sorceries="93782",  # Murder
        )
        csv_path = _write_csv(tmp_path, [row])
        game = list(parse_games(csv_path, mapper))[0]
        user_turn_2 = [t for t in game.turns if t.is_user_turn][1]
        assert "Murder" in user_turn_2.oppo_instants_sorceries_cast

    def test_creatures_killed_combat(self, tmp_path, mapper):
        """Test combat kill parsing."""
        row = _make_row(
            t2_creatures_attacked="93863",
            t2_oppo_creatures_killed_combat="93965",
        )
        csv_path = _write_csv(tmp_path, [row])
        game = list(parse_games(csv_path, mapper))[0]
        user_turn_2 = [t for t in game.turns if t.is_user_turn][1]
        assert "Gleaming Barrier" in user_turn_2.oppo_creatures_killed_combat
        assert user_turn_2.user_creatures_killed_combat == []

    def test_creatures_killed_non_combat(self, tmp_path, mapper):
        """Test non-combat (removal) kill parsing."""
        row = _make_row(
            t2_oppo_creatures_killed_non_combat="93965",
        )
        csv_path = _write_csv(tmp_path, [row])
        game = list(parse_games(csv_path, mapper))[0]
        user_turn_2 = [t for t in game.turns if t.is_user_turn][1]
        assert "Gleaming Barrier" in user_turn_2.oppo_creatures_killed_non_combat

    def test_cards_discarded(self, tmp_path, mapper):
        """Test discard parsing."""
        row = _make_row(t2_cards_discarded="93863")
        csv_path = _write_csv(tmp_path, [row])
        game = list(parse_games(csv_path, mapper))[0]
        user_turn_2 = [t for t in game.turns if t.is_user_turn][1]
        assert "Aegis Turtle" in user_turn_2.cards_discarded


class TestPrintGameSummary:
    def test_produces_readable_output(self, tmp_path, mapper):
        row = _make_row()
        csv_path = _write_csv(tmp_path, [row])

        game = list(parse_games(csv_path, mapper))[0]
        summary = print_game_summary(game)

        assert "Game testdraft123-1-1" in summary
        assert "UB vs WU" in summary
        assert "Won" in summary
        assert "Turn 1" in summary
        assert "Island" in summary

    def test_combat_details_in_summary(self, tmp_path, mapper):
        """Test that combat sub-lines appear in the trace."""
        row = _make_row(
            t2_creatures_attacked="93863",
            t2_creatures_unblocked="93863",
            t2_oppo_creatures_killed_combat="93965",
        )
        csv_path = _write_csv(tmp_path, [row])
        game = list(parse_games(csv_path, mapper))[0]
        summary = print_game_summary(game)

        assert "Combat:" in summary
        assert "Attack" in summary
        assert "Kills:" in summary

    def test_ability_details_in_summary(self, tmp_path, mapper):
        """Test that ability sub-lines appear in the trace."""
        row = _make_row(t2_user_abilities="175796")
        csv_path = _write_csv(tmp_path, [row])
        game = list(parse_games(csv_path, mapper))[0]
        summary = print_game_summary(game)

        assert "Abilities:" in summary
