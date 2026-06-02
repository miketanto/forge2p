"""Parse 17Lands replay CSV into structured Python objects.

The 17Lands replay CSV has 2563 columns:
- 18 metadata columns (expansion through opening_hand)
- 32 columns per user turn × 30 turns
- 30 columns per oppo turn × 30 turns
- deck_*/sideboard_* columns
- oppo_turn_N_cards_drawn_or_tutored columns at the end

Card references are pipe-separated MTGA Arena IDs (e.g., '93757|95194|93863').

Usage:
    python -m forge2p.data.replay_parser --stats <csv_gz_path> [--max-games N]
    python -m forge2p.data.replay_parser --trace <csv_gz_path> [--max-games N]
"""

from __future__ import annotations

import csv
import gzip
import logging
import sys
from collections import Counter
from dataclasses import dataclass, field
from typing import Iterator, List, Optional

from .arena_id_mapper import ArenaIdMapper, _extract_arena_ids_from_value, is_ability_id

logger = logging.getLogger(__name__)

# Rank ordering for filtering
RANK_ORDER = {
    "bronze": 0,
    "silver": 1,
    "gold": 2,
    "platinum": 3,
    "diamond": 4,
    "mythic": 5,
}

# 32 user_turn columns (in order)
USER_TURN_COLS = [
    "cards_drawn",
    "cards_tutored",
    "cards_discarded",
    "lands_played",
    "creatures_cast",
    "non_creatures_cast",
    "user_instants_sorceries_cast",
    "oppo_instants_sorceries_cast",
    "user_abilities",
    "oppo_abilities",
    "creatures_attacked",
    "creatures_blocked",
    "creatures_unblocked",
    "creatures_blocking",
    "oppo_combat_damage_taken",
    "user_combat_damage_taken",
    "user_creatures_killed_combat",
    "oppo_creatures_killed_combat",
    "user_creatures_killed_non_combat",
    "oppo_creatures_killed_non_combat",
    "user_mana_spent",
    "oppo_mana_spent",
    "eot_user_cards_in_hand",
    "eot_oppo_cards_in_hand",
    "eot_user_lands_in_play",
    "eot_oppo_lands_in_play",
    "eot_user_creatures_in_play",
    "eot_oppo_creatures_in_play",
    "eot_user_non_creatures_in_play",
    "eot_oppo_non_creatures_in_play",
    "eot_user_life",
    "eot_oppo_life",
]

# 30 oppo_turn columns (no cards_drawn/cards_tutored)
OPPO_TURN_COLS = [
    "cards_discarded",
    "lands_played",
    "creatures_cast",
    "non_creatures_cast",
    "user_instants_sorceries_cast",
    "oppo_instants_sorceries_cast",
    "user_abilities",
    "oppo_abilities",
    "creatures_attacked",
    "creatures_blocked",
    "creatures_unblocked",
    "creatures_blocking",
    "oppo_combat_damage_taken",
    "user_combat_damage_taken",
    "user_creatures_killed_combat",
    "oppo_creatures_killed_combat",
    "user_creatures_killed_non_combat",
    "oppo_creatures_killed_non_combat",
    "user_mana_spent",
    "oppo_mana_spent",
    "eot_user_cards_in_hand",
    "eot_oppo_cards_in_hand",
    "eot_user_lands_in_play",
    "eot_oppo_lands_in_play",
    "eot_user_creatures_in_play",
    "eot_oppo_creatures_in_play",
    "eot_user_non_creatures_in_play",
    "eot_oppo_non_creatures_in_play",
    "eot_user_life",
    "eot_oppo_life",
]


def _extract_raw_ids(value: str) -> List[int]:
    """Extract all integer Arena IDs from a pipe-separated string."""
    if not value or value.strip() == "":
        return []
    ids: List[int] = []
    for part in value.split("|"):
        part = part.strip()
        if not part:
            continue
        try:
            ids.append(int(part))
        except ValueError:
            continue
    return ids


def _resolve_ids_with_fallback(value: str, mapper: ArenaIdMapper) -> List[str]:
    """Convert pipe-separated Arena IDs to card names.

    For IDs that can't be resolved to a name, includes a ``?<id>`` placeholder
    so we don't silently drop data.
    """
    if not value or value.strip() == "":
        return []
    names: List[str] = []
    for part in value.split("|"):
        part = part.strip()
        if not part:
            continue
        try:
            aid = int(part)
        except ValueError:
            continue
        name = mapper.card_name(aid)
        if name is not None:
            names.append(name)
        elif not is_ability_id(aid):
            names.append(f"?{aid}")
    return names


def _resolve_ids(value: str, mapper: ArenaIdMapper) -> List[str]:
    """Convert pipe-separated Arena IDs to card names, skipping non-card IDs."""
    if not value or value.strip() == "":
        return []
    names: List[str] = []
    for part in value.split("|"):
        part = part.strip()
        if not part:
            continue
        try:
            aid = int(part)
        except ValueError:
            continue
        name = mapper.card_name(aid)
        if name is not None:
            names.append(name)
    return names


def _parse_float(value: str, default: float = 0.0) -> float:
    """Parse a float value from CSV, handling empty strings."""
    if not value or value.strip() == "":
        return default
    try:
        return float(value)
    except ValueError:
        return default


def _parse_int(value: str, default: int = 0) -> int:
    """Parse an int value from CSV, handling empty/float strings."""
    if not value or value.strip() == "":
        return default
    try:
        return int(float(value))
    except ValueError:
        return default


@dataclass
class ReplayTurn:
    """Parsed data from one turn (user or opponent) of a 17Lands replay."""

    turn_number: int
    is_user_turn: bool

    # Actions taken (card names, resolved from Arena IDs)
    lands_played: List[str] = field(default_factory=list)
    creatures_cast: List[str] = field(default_factory=list)
    non_creatures_cast: List[str] = field(default_factory=list)
    instants_sorceries_cast: List[str] = field(default_factory=list)
    creatures_attacked: List[str] = field(default_factory=list)
    creatures_blocking: List[str] = field(default_factory=list)
    cards_drawn: List[str] = field(default_factory=list)
    cards_discarded: List[str] = field(default_factory=list)

    # Combat details (card names/raw IDs)
    creatures_blocked: List[str] = field(default_factory=list)
    creatures_unblocked: List[str] = field(default_factory=list)

    # Ability activations (raw Arena IDs — can't be resolved to card names)
    user_ability_ids: List[int] = field(default_factory=list)
    oppo_ability_ids: List[int] = field(default_factory=list)

    # Cross-player actions (opponent's instants during your turn, vice versa)
    oppo_instants_sorceries_cast: List[str] = field(default_factory=list)
    user_instants_sorceries_during_opp: List[str] = field(default_factory=list)

    # Creatures killed
    user_creatures_killed_combat: List[str] = field(default_factory=list)
    oppo_creatures_killed_combat: List[str] = field(default_factory=list)
    user_creatures_killed_non_combat: List[str] = field(default_factory=list)
    oppo_creatures_killed_non_combat: List[str] = field(default_factory=list)

    # Numeric stats
    user_mana_spent: float = 0.0
    oppo_mana_spent: float = 0.0
    oppo_combat_damage_taken: int = 0  # damage dealt TO opponent
    user_combat_damage_taken: int = 0  # damage dealt TO user

    # End-of-turn board snapshot (card names)
    eot_user_hand: List[str] = field(default_factory=list)
    eot_user_hand_count: int = 0
    eot_oppo_hand_count: int = 0
    eot_user_lands: List[str] = field(default_factory=list)
    eot_oppo_lands: List[str] = field(default_factory=list)
    eot_user_creatures: List[str] = field(default_factory=list)
    eot_oppo_creatures: List[str] = field(default_factory=list)
    eot_user_non_creatures: List[str] = field(default_factory=list)
    eot_oppo_non_creatures: List[str] = field(default_factory=list)
    eot_user_life: int = 20
    eot_oppo_life: int = 20


@dataclass
class ReplayGame:
    """A single parsed game from the 17Lands replay CSV."""

    game_id: str  # draft_id + match + game number
    draft_id: str
    rank: str
    opp_rank: str
    main_colors: str
    opp_colors: str
    on_play: bool
    won: bool
    num_turns: int
    num_mulligans: int
    opening_hand: List[str]  # card names
    turns: List[ReplayTurn] = field(default_factory=list)


def _has_turn_data(row: dict, prefix: str) -> bool:
    """Check if a turn has meaningful data (not just zero-filled padding)."""
    life_val = row.get(f"{prefix}eot_user_life", "")
    if not life_val:
        return False
    # Check if any action column has data (lands, creatures, etc.)
    for col in ("lands_played", "creatures_cast", "non_creatures_cast",
                "creatures_attacked", "creatures_blocking"):
        if row.get(f"{prefix}{col}", ""):
            return True
    # Check if life is non-zero (zero life in both = padding)
    opp_life = row.get(f"{prefix}eot_oppo_life", "")
    if _parse_float(life_val) > 0 or _parse_float(opp_life) > 0:
        return True
    # Check eot board state
    for col in ("eot_user_lands_in_play", "eot_user_creatures_in_play",
                "eot_oppo_creatures_in_play"):
        if row.get(f"{prefix}{col}", ""):
            return True
    return False


def _parse_user_turn(
    row: dict, turn_num: int, mapper: ArenaIdMapper
) -> Optional[ReplayTurn]:
    """Parse a user turn from a CSV row. Returns None if turn has no data."""
    prefix = f"user_turn_{turn_num}_"

    # Check if this turn exists (has any data)
    life_key = f"{prefix}eot_user_life"
    if life_key not in row or not _has_turn_data(row, prefix):
        return None

    turn = ReplayTurn(turn_number=turn_num, is_user_turn=True)

    turn.cards_drawn = _resolve_ids(row.get(f"{prefix}cards_drawn", ""), mapper)
    turn.cards_discarded = _resolve_ids(row.get(f"{prefix}cards_discarded", ""), mapper)
    turn.lands_played = _resolve_ids(row.get(f"{prefix}lands_played", ""), mapper)
    turn.creatures_cast = _resolve_ids(row.get(f"{prefix}creatures_cast", ""), mapper)
    turn.non_creatures_cast = _resolve_ids(
        row.get(f"{prefix}non_creatures_cast", ""), mapper
    )
    turn.instants_sorceries_cast = _resolve_ids(
        row.get(f"{prefix}user_instants_sorceries_cast", ""), mapper
    )
    turn.creatures_attacked = _resolve_ids_with_fallback(
        row.get(f"{prefix}creatures_attacked", ""), mapper
    )
    turn.creatures_blocking = _resolve_ids_with_fallback(
        row.get(f"{prefix}creatures_blocking", ""), mapper
    )

    # New combat detail fields
    turn.creatures_blocked = _resolve_ids_with_fallback(
        row.get(f"{prefix}creatures_blocked", ""), mapper
    )
    turn.creatures_unblocked = _resolve_ids_with_fallback(
        row.get(f"{prefix}creatures_unblocked", ""), mapper
    )

    # Ability IDs (raw integers — these can't be resolved to names)
    turn.user_ability_ids = _extract_raw_ids(
        row.get(f"{prefix}user_abilities", "")
    )
    turn.oppo_ability_ids = _extract_raw_ids(
        row.get(f"{prefix}oppo_abilities", "")
    )

    # Cross-player instants: opponent casts during user's turn
    turn.oppo_instants_sorceries_cast = _resolve_ids(
        row.get(f"{prefix}oppo_instants_sorceries_cast", ""), mapper
    )

    # Creatures killed
    turn.user_creatures_killed_combat = _resolve_ids_with_fallback(
        row.get(f"{prefix}user_creatures_killed_combat", ""), mapper
    )
    turn.oppo_creatures_killed_combat = _resolve_ids_with_fallback(
        row.get(f"{prefix}oppo_creatures_killed_combat", ""), mapper
    )
    turn.user_creatures_killed_non_combat = _resolve_ids_with_fallback(
        row.get(f"{prefix}user_creatures_killed_non_combat", ""), mapper
    )
    turn.oppo_creatures_killed_non_combat = _resolve_ids_with_fallback(
        row.get(f"{prefix}oppo_creatures_killed_non_combat", ""), mapper
    )

    turn.user_mana_spent = _parse_float(row.get(f"{prefix}user_mana_spent", ""))
    turn.oppo_mana_spent = _parse_float(row.get(f"{prefix}oppo_mana_spent", ""))
    turn.oppo_combat_damage_taken = _parse_int(
        row.get(f"{prefix}oppo_combat_damage_taken", "")
    )
    turn.user_combat_damage_taken = _parse_int(
        row.get(f"{prefix}user_combat_damage_taken", "")
    )

    # End-of-turn snapshot
    eot_hand_raw = row.get(f"{prefix}eot_user_cards_in_hand", "")
    turn.eot_user_hand = _resolve_ids(eot_hand_raw, mapper)
    turn.eot_user_hand_count = len(turn.eot_user_hand) if turn.eot_user_hand else _parse_int(eot_hand_raw)
    turn.eot_oppo_hand_count = _parse_int(
        row.get(f"{prefix}eot_oppo_cards_in_hand", "")
    )
    turn.eot_user_lands = _resolve_ids(
        row.get(f"{prefix}eot_user_lands_in_play", ""), mapper
    )
    turn.eot_oppo_lands = _resolve_ids(
        row.get(f"{prefix}eot_oppo_lands_in_play", ""), mapper
    )
    turn.eot_user_creatures = _resolve_ids(
        row.get(f"{prefix}eot_user_creatures_in_play", ""), mapper
    )
    turn.eot_oppo_creatures = _resolve_ids(
        row.get(f"{prefix}eot_oppo_creatures_in_play", ""), mapper
    )
    turn.eot_user_non_creatures = _resolve_ids(
        row.get(f"{prefix}eot_user_non_creatures_in_play", ""), mapper
    )
    turn.eot_oppo_non_creatures = _resolve_ids(
        row.get(f"{prefix}eot_oppo_non_creatures_in_play", ""), mapper
    )
    turn.eot_user_life = _parse_int(row.get(f"{prefix}eot_user_life", ""), 20)
    turn.eot_oppo_life = _parse_int(row.get(f"{prefix}eot_oppo_life", ""), 20)

    return turn


def _parse_oppo_turn(
    row: dict, turn_num: int, mapper: ArenaIdMapper
) -> Optional[ReplayTurn]:
    """Parse an opponent turn from a CSV row. Returns None if turn has no data."""
    prefix = f"oppo_turn_{turn_num}_"

    life_key = f"{prefix}eot_user_life"
    if life_key not in row or not _has_turn_data(row, prefix):
        return None

    turn = ReplayTurn(turn_number=turn_num, is_user_turn=False)

    turn.cards_discarded = _resolve_ids(row.get(f"{prefix}cards_discarded", ""), mapper)
    turn.lands_played = _resolve_ids(row.get(f"{prefix}lands_played", ""), mapper)
    turn.creatures_cast = _resolve_ids(row.get(f"{prefix}creatures_cast", ""), mapper)
    turn.non_creatures_cast = _resolve_ids(
        row.get(f"{prefix}non_creatures_cast", ""), mapper
    )
    turn.instants_sorceries_cast = _resolve_ids(
        row.get(f"{prefix}oppo_instants_sorceries_cast", ""), mapper
    )
    turn.creatures_attacked = _resolve_ids_with_fallback(
        row.get(f"{prefix}creatures_attacked", ""), mapper
    )
    turn.creatures_blocking = _resolve_ids_with_fallback(
        row.get(f"{prefix}creatures_blocking", ""), mapper
    )

    # New combat detail fields
    turn.creatures_blocked = _resolve_ids_with_fallback(
        row.get(f"{prefix}creatures_blocked", ""), mapper
    )
    turn.creatures_unblocked = _resolve_ids_with_fallback(
        row.get(f"{prefix}creatures_unblocked", ""), mapper
    )

    # Ability IDs (raw integers)
    turn.user_ability_ids = _extract_raw_ids(
        row.get(f"{prefix}user_abilities", "")
    )
    turn.oppo_ability_ids = _extract_raw_ids(
        row.get(f"{prefix}oppo_abilities", "")
    )

    # Cross-player instants: user casts during opponent's turn
    turn.user_instants_sorceries_during_opp = _resolve_ids(
        row.get(f"{prefix}user_instants_sorceries_cast", ""), mapper
    )

    # Creatures killed
    turn.user_creatures_killed_combat = _resolve_ids_with_fallback(
        row.get(f"{prefix}user_creatures_killed_combat", ""), mapper
    )
    turn.oppo_creatures_killed_combat = _resolve_ids_with_fallback(
        row.get(f"{prefix}oppo_creatures_killed_combat", ""), mapper
    )
    turn.user_creatures_killed_non_combat = _resolve_ids_with_fallback(
        row.get(f"{prefix}user_creatures_killed_non_combat", ""), mapper
    )
    turn.oppo_creatures_killed_non_combat = _resolve_ids_with_fallback(
        row.get(f"{prefix}oppo_creatures_killed_non_combat", ""), mapper
    )

    turn.user_mana_spent = _parse_float(row.get(f"{prefix}user_mana_spent", ""))
    turn.oppo_mana_spent = _parse_float(row.get(f"{prefix}oppo_mana_spent", ""))
    turn.oppo_combat_damage_taken = _parse_int(
        row.get(f"{prefix}oppo_combat_damage_taken", "")
    )
    turn.user_combat_damage_taken = _parse_int(
        row.get(f"{prefix}user_combat_damage_taken", "")
    )

    # End-of-turn snapshot
    eot_hand_raw = row.get(f"{prefix}eot_user_cards_in_hand", "")
    turn.eot_user_hand = _resolve_ids(eot_hand_raw, mapper)
    turn.eot_user_hand_count = len(turn.eot_user_hand) if turn.eot_user_hand else _parse_int(eot_hand_raw)
    turn.eot_oppo_hand_count = _parse_int(
        row.get(f"{prefix}eot_oppo_cards_in_hand", "")
    )
    turn.eot_user_lands = _resolve_ids(
        row.get(f"{prefix}eot_user_lands_in_play", ""), mapper
    )
    turn.eot_oppo_lands = _resolve_ids(
        row.get(f"{prefix}eot_oppo_lands_in_play", ""), mapper
    )
    turn.eot_user_creatures = _resolve_ids(
        row.get(f"{prefix}eot_user_creatures_in_play", ""), mapper
    )
    turn.eot_oppo_creatures = _resolve_ids(
        row.get(f"{prefix}eot_oppo_creatures_in_play", ""), mapper
    )
    turn.eot_user_non_creatures = _resolve_ids(
        row.get(f"{prefix}eot_user_non_creatures_in_play", ""), mapper
    )
    turn.eot_oppo_non_creatures = _resolve_ids(
        row.get(f"{prefix}eot_oppo_non_creatures_in_play", ""), mapper
    )
    turn.eot_user_life = _parse_int(row.get(f"{prefix}eot_user_life", ""), 20)
    turn.eot_oppo_life = _parse_int(row.get(f"{prefix}eot_oppo_life", ""), 20)

    return turn


def _rank_at_least(rank: str, min_rank: str) -> bool:
    """Check if a rank meets the minimum threshold."""
    r = RANK_ORDER.get(rank.lower().strip(), -1)
    m = RANK_ORDER.get(min_rank.lower().strip(), 0)
    return r >= m


def parse_games(
    csv_gz_path: str,
    mapper: ArenaIdMapper,
    min_rank: Optional[str] = None,
    max_games: Optional[int] = None,
    min_turns: int = 1,
) -> Iterator[ReplayGame]:
    """Stream-parse a 17Lands replay CSV into ReplayGame objects.

    Args:
        csv_gz_path: Path to gzipped (or plain) CSV file.
        mapper: ArenaIdMapper for resolving Arena IDs to card names.
        min_rank: Minimum rank filter (e.g., 'platinum'). None = no filter.
        max_games: Maximum number of games to yield. None = all.
        min_turns: Minimum number of turns for a valid game.

    Yields:
        ReplayGame objects.
    """
    yielded = 0

    opener = gzip.open if csv_gz_path.endswith(".gz") else open
    with opener(csv_gz_path, "rt", encoding="utf-8") as f:  # type: ignore[call-overload]
        reader = csv.DictReader(f)
        for row in reader:
            # Rank filter
            rank = row.get("rank", "").strip()
            if min_rank and not _rank_at_least(rank, min_rank):
                continue

            # Parse metadata
            num_turns = _parse_int(row.get("num_turns", "0"))
            if num_turns < min_turns:
                continue

            draft_id = row.get("draft_id", "")
            match_num = row.get("match_number", "0")
            game_num = row.get("game_number", "0")
            game_id = f"{draft_id}-{match_num}-{game_num}"

            opening_hand = _resolve_ids(row.get("opening_hand", ""), mapper)

            game = ReplayGame(
                game_id=game_id,
                draft_id=draft_id,
                rank=rank,
                opp_rank=row.get("opp_rank", "").strip(),
                main_colors=row.get("main_colors", "").strip(),
                opp_colors=row.get("opp_colors", "").strip(),
                on_play=row.get("on_play", "").strip().lower() == "true",
                won=row.get("won", "").strip().lower() == "true",
                num_turns=num_turns,
                num_mulligans=_parse_int(row.get("num_mulligans", "0")),
                opening_hand=opening_hand,
            )

            # Parse turns (interleaved user/oppo), only up to num_turns
            # The CSV fills remaining turn slots with 0.0 values, so we
            # must stop at the reported game length.
            for t in range(1, num_turns + 1):
                user_turn = _parse_user_turn(row, t, mapper)
                if user_turn is not None:
                    game.turns.append(user_turn)

                oppo_turn = _parse_oppo_turn(row, t, mapper)
                if oppo_turn is not None:
                    game.turns.append(oppo_turn)

            yield game
            yielded += 1

            if max_games is not None and yielded >= max_games:
                return


def print_game_summary(game: ReplayGame) -> str:
    """Pretty-print a single game for debugging. Returns the formatted string."""
    lines: List[str] = []
    result = "Won" if game.won else "Lost"
    play_draw = "Play" if game.on_play else "Draw"
    lines.append(
        f"=== Game {game.game_id} ({game.main_colors} vs {game.opp_colors}, "
        f"{result}, {play_draw}, {game.rank}) ==="
    )
    lines.append(f"Opening hand: {', '.join(game.opening_hand) or '(empty)'}")
    if game.num_mulligans > 0:
        lines.append(f"Mulligans: {game.num_mulligans}")

    for turn in game.turns:
        prefix = "user" if turn.is_user_turn else "opp "
        parts: List[str] = []

        if turn.is_user_turn and turn.cards_drawn:
            if len(turn.cards_drawn) == 1:
                parts.append(f"Draw {turn.cards_drawn[0]}")
            else:
                parts.append(f"Draw {', '.join(turn.cards_drawn)}")

        if turn.lands_played:
            parts.append(f"Play {', '.join(turn.lands_played)}")

        all_cast = turn.creatures_cast + turn.non_creatures_cast + turn.instants_sorceries_cast
        if all_cast:
            parts.append(f"Cast {', '.join(all_cast)}")

        if turn.cards_discarded:
            parts.append(f"Discard {', '.join(turn.cards_discarded)}")

        action_str = ". ".join(parts) if parts else "(no actions)"
        life_str = f"[Life: {turn.eot_user_life}/{turn.eot_oppo_life}]"
        lines.append(f"  Turn {turn.turn_number} ({prefix}): {action_str} {life_str}")

        # Combat details sub-line
        if turn.creatures_attacked:
            combat_parts: List[str] = []
            combat_parts.append(f"Attack [{', '.join(turn.creatures_attacked)}]")
            if turn.creatures_unblocked:
                combat_parts.append(f"unblocked: {', '.join(turn.creatures_unblocked)}")
            if turn.creatures_blocked:
                combat_parts.append(f"blocked: {', '.join(turn.creatures_blocked)}")
            if turn.creatures_blocking:
                combat_parts.append(f"blockers: {', '.join(turn.creatures_blocking)}")
            dmg_parts: List[str] = []
            if turn.oppo_combat_damage_taken > 0:
                dmg_parts.append(f"{turn.oppo_combat_damage_taken} dmg to opp")
            if turn.user_combat_damage_taken > 0:
                dmg_parts.append(f"{turn.user_combat_damage_taken} dmg to user")
            if dmg_parts:
                combat_parts.append(" + ".join(dmg_parts))
            lines.append(f"    Combat: {' | '.join(combat_parts)}")
        elif turn.oppo_combat_damage_taken > 0 or turn.user_combat_damage_taken > 0:
            dmg_parts = []
            if turn.oppo_combat_damage_taken > 0:
                dmg_parts.append(f"{turn.oppo_combat_damage_taken} dmg to opp")
            if turn.user_combat_damage_taken > 0:
                dmg_parts.append(f"{turn.user_combat_damage_taken} dmg to user")
            lines.append(f"    Combat: {' + '.join(dmg_parts)}")

        # Abilities sub-line
        if turn.user_ability_ids or turn.oppo_ability_ids:
            ab_parts: List[str] = []
            if turn.user_ability_ids:
                ab_parts.append(f"user: {turn.user_ability_ids}")
            if turn.oppo_ability_ids:
                ab_parts.append(f"opp: {turn.oppo_ability_ids}")
            lines.append(f"    Abilities: {', '.join(ab_parts)}")

        # Cross-player instants sub-line
        if turn.oppo_instants_sorceries_cast:
            lines.append(f"    Opp instants: {', '.join(turn.oppo_instants_sorceries_cast)}")
        if turn.user_instants_sorceries_during_opp:
            lines.append(f"    User instants (response): {', '.join(turn.user_instants_sorceries_during_opp)}")

        # Kills sub-line
        kills: List[str] = []
        if turn.oppo_creatures_killed_combat:
            kills.append(f"opp killed (combat): {', '.join(turn.oppo_creatures_killed_combat)}")
        if turn.oppo_creatures_killed_non_combat:
            kills.append(f"opp killed (removal): {', '.join(turn.oppo_creatures_killed_non_combat)}")
        if turn.user_creatures_killed_combat:
            kills.append(f"user killed (combat): {', '.join(turn.user_creatures_killed_combat)}")
        if turn.user_creatures_killed_non_combat:
            kills.append(f"user killed (removal): {', '.join(turn.user_creatures_killed_non_combat)}")
        if kills:
            lines.append(f"    Kills: {' | '.join(kills)}")

    return "\n".join(lines)


def main() -> None:
    """CLI entry point."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    if len(sys.argv) < 3:
        print("Usage:")
        print("  python -m forge2p.data.replay_parser --stats <csv_gz_path> [--max-games N]")
        print("  python -m forge2p.data.replay_parser --trace <csv_gz_path> [--max-games N]")
        sys.exit(1)

    mode = sys.argv[1]
    csv_path = sys.argv[2]
    max_games = None
    if "--max-games" in sys.argv:
        idx = sys.argv.index("--max-games")
        max_games = int(sys.argv[idx + 1])

    mapper = ArenaIdMapper()
    if mapper.cache_size == 0:
        print("Warning: Arena ID cache is empty. Run 'arena_id_mapper build' first.")
        print("Proceeding with raw IDs...")

    if mode == "--stats":
        total = 0
        wins = 0
        total_turns = 0
        rank_counts: Counter[str] = Counter()
        card_counts: Counter[str] = Counter()

        for game in parse_games(csv_path, mapper, max_games=max_games):
            total += 1
            if game.won:
                wins += 1
            total_turns += len([t for t in game.turns if t.is_user_turn])
            rank_counts[game.rank] += 1

            for turn in game.turns:
                for name in turn.creatures_cast + turn.non_creatures_cast + turn.instants_sorceries_cast:
                    card_counts[name] += 1

            if total % 10000 == 0:
                print(f"  Processed {total} games...")

        print(f"\n=== 17Lands Replay Stats ===")
        print(f"Games parsed: {total}")
        if total > 0:
            print(f"Win rate: {100 * wins / total:.1f}%")
            print(f"Avg user turns per game: {total_turns / total:.1f}")
            print(f"\nRank distribution:")
            for rank, count in rank_counts.most_common():
                print(f"  {rank}: {count} ({100 * count / total:.1f}%)")
            print(f"\nTop 20 cards cast:")
            for name, count in card_counts.most_common(20):
                print(f"  {name}: {count}")

    elif mode == "--trace":
        count = 0
        limit = max_games or 3
        for game in parse_games(csv_path, mapper, max_games=limit):
            print(print_game_summary(game))
            print()
            count += 1

    else:
        print(f"Unknown mode: {mode}")
        sys.exit(1)


if __name__ == "__main__":
    main()
