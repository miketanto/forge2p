"""End-to-end pipeline validation and statistics.

Ties together the full pipeline: CSV → parse → resolve IDs → reconstruct states
→ aggregate statistics.

Usage:
    python -m forge2p.data.pipeline_stats ~/Downloads/replay_data_public.FDN.PremierDraft.csv.gz --max-games 10000
"""

from __future__ import annotations

import json
import logging
import os
import sys
from collections import Counter, defaultdict
from typing import Dict, List, Optional

from .arena_id_mapper import ArenaIdMapper
from .card_factory import ReplayCardFactory
from .replay_parser import parse_games, ReplayGame
from .state_reconstructor import reconstruct_turns, TurnSample

logger = logging.getLogger(__name__)


def compute_stats(
    csv_gz_path: str,
    mapper: ArenaIdMapper,
    factory: ReplayCardFactory,
    max_games: Optional[int] = None,
    min_rank: Optional[str] = None,
    output_sample_json: Optional[str] = None,
) -> Dict:
    """Run the full pipeline and compute statistics.

    Returns a dict with all computed stats.
    """
    total_games = 0
    total_wins = 0
    total_user_turns = 0
    total_samples = 0

    rank_counts: Counter[str] = Counter()
    rank_wins: Counter[str] = Counter()
    cast_counts: Counter[str] = Counter()
    land_counts: Counter[str] = Counter()
    color_counts: Counter[str] = Counter()

    # Turn-by-turn stats
    land_play_by_turn: Dict[int, int] = defaultdict(int)
    total_by_turn: Dict[int, int] = defaultdict(int)
    hand_size_by_turn: Dict[int, List[int]] = defaultdict(list)
    board_size_by_turn: Dict[int, List[int]] = defaultdict(list)
    lands_by_turn: Dict[int, List[int]] = defaultdict(list)
    life_by_turn: Dict[int, List[int]] = defaultdict(list)

    # Mana curve: CMC of spells cast per turn
    cmc_by_turn: Dict[int, List[float]] = defaultdict(list)

    sample_games: List[dict] = []

    for game in parse_games(csv_gz_path, mapper, min_rank=min_rank, max_games=max_games):
        total_games += 1
        if game.won:
            total_wins += 1
        rank_counts[game.rank] += 1
        if game.won:
            rank_wins[game.rank] += 1
        color_counts[game.main_colors] += 1

        # Reconstruct turns
        samples = reconstruct_turns(game, factory)
        total_samples += len(samples)

        for sample in samples:
            t = sample.state.turn_number
            total_by_turn[t] += 1
            total_user_turns += 1

            # Track actions
            if sample.actions.land_played:
                land_play_by_turn[t] += 1
                land_counts[sample.actions.land_played] += 1

            for spell in sample.actions.spells_cast:
                cast_counts[spell] += 1

            # Track state sizes
            hand_size_by_turn[t].append(len(sample.state.hand))
            board_size_by_turn[t].append(
                len(sample.state.board_creatures) + len(sample.state.board_non_creatures)
            )
            lands_by_turn[t].append(len(sample.state.board_lands))
            life_by_turn[t].append(sample.state.user_life)

        # Save sample games for JSON output
        if output_sample_json and len(sample_games) < 10:
            sample_games.append({
                "game_id": game.game_id,
                "rank": game.rank,
                "colors": game.main_colors,
                "won": game.won,
                "num_turns": game.num_turns,
                "opening_hand": game.opening_hand,
                "turns": [
                    {
                        "turn": s.state.turn_number,
                        "hand": [c.name for c in s.state.hand],
                        "lands": [c.name for c in s.state.board_lands],
                        "creatures": [c.name for c in s.state.board_creatures],
                        "life": s.state.user_life,
                        "opp_life": s.state.opp_life,
                        "actions": {
                            "land": s.actions.land_played,
                            "spells": s.actions.spells_cast,
                            "attackers": s.actions.creatures_attacked,
                        },
                    }
                    for s in samples
                ],
            })

        if total_games % 5000 == 0:
            logger.info("  Processed %d games, %d samples...", total_games, total_samples)

    # Compute averages
    def avg(values: List) -> float:
        return sum(values) / len(values) if values else 0.0

    stats = {
        "total_games": total_games,
        "total_wins": total_wins,
        "win_rate": total_wins / total_games if total_games else 0,
        "total_user_turns": total_user_turns,
        "total_samples": total_samples,
        "avg_user_turns": total_user_turns / total_games if total_games else 0,
        "rank_distribution": dict(rank_counts.most_common()),
        "rank_win_rates": {
            r: rank_wins[r] / rank_counts[r] if rank_counts[r] else 0
            for r in rank_counts
        },
        "color_distribution": dict(color_counts.most_common(20)),
        "top_cast": dict(cast_counts.most_common(30)),
        "top_lands": dict(land_counts.most_common(10)),
        "land_play_rate_by_turn": {
            t: land_play_by_turn[t] / total_by_turn[t] if total_by_turn[t] else 0
            for t in sorted(total_by_turn.keys())
        },
        "avg_hand_size_by_turn": {
            t: avg(hand_size_by_turn[t]) for t in sorted(hand_size_by_turn.keys()) if t <= 15
        },
        "avg_board_size_by_turn": {
            t: avg(board_size_by_turn[t]) for t in sorted(board_size_by_turn.keys()) if t <= 15
        },
        "avg_lands_by_turn": {
            t: avg(lands_by_turn[t]) for t in sorted(lands_by_turn.keys()) if t <= 15
        },
        "avg_life_by_turn": {
            t: avg(life_by_turn[t]) for t in sorted(life_by_turn.keys()) if t <= 15
        },
    }

    # Save sample JSON
    if output_sample_json and sample_games:
        os.makedirs(os.path.dirname(output_sample_json) or ".", exist_ok=True)
        with open(output_sample_json, "w") as f:
            json.dump(sample_games, f, indent=2)
        logger.info("Saved %d sample games to %s", len(sample_games), output_sample_json)

    return stats


def print_stats(stats: Dict) -> None:
    """Pretty-print pipeline statistics."""
    print("\n=== 17Lands Replay Pipeline Stats ===")
    print(f"Games parsed: {stats['total_games']}")
    print(f"Win rate: {100 * stats['win_rate']:.1f}%")
    print(f"Total user-turn samples: {stats['total_samples']}")
    print(f"Avg user turns per game: {stats['avg_user_turns']:.1f}")

    print(f"\nRank distribution:")
    for rank, count in stats["rank_distribution"].items():
        wr = stats["rank_win_rates"].get(rank, 0)
        pct = 100 * count / stats["total_games"] if stats["total_games"] else 0
        print(f"  {rank}: {count} ({pct:.1f}%) — win rate {100 * wr:.1f}%")

    print(f"\nTop color pairs:")
    for colors, count in list(stats["color_distribution"].items())[:10]:
        print(f"  {colors}: {count}")

    print(f"\nTop 20 cards cast:")
    for name, count in list(stats["top_cast"].items())[:20]:
        print(f"  {name}: {count}")

    print(f"\nTurn-by-turn land play rate:")
    rates = stats.get("land_play_rate_by_turn", {})
    parts = []
    for t in sorted(rates.keys(), key=lambda x: int(x)):
        if int(t) <= 10:
            parts.append(f"T{t}: {100 * rates[t]:.0f}%")
    print(f"  {', '.join(parts)}")

    print(f"\nAvg board state by turn:")
    for t in sorted(stats.get("avg_hand_size_by_turn", {}).keys(), key=lambda x: int(x)):
        if int(t) <= 8:
            hand = stats["avg_hand_size_by_turn"].get(t, 0)
            board = stats["avg_board_size_by_turn"].get(t, 0)
            lands = stats["avg_lands_by_turn"].get(t, 0)
            life = stats["avg_life_by_turn"].get(t, 0)
            print(
                f"  Turn {t}: Hand {hand:.1f}, Lands {lands:.1f}, "
                f"Board {board:.1f}, Life {life:.1f}"
            )


def main() -> None:
    """CLI entry point."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    if len(sys.argv) < 2:
        print("Usage:")
        print("  python -m forge2p.data.pipeline_stats <csv_gz_path> [options]")
        print("Options:")
        print("  --max-games N        Limit number of games to parse")
        print("  --min-rank RANK      Minimum rank filter (bronze/silver/gold/platinum/diamond/mythic)")
        print("  --sample-json PATH   Write sample games to JSON file")
        sys.exit(1)

    csv_path = sys.argv[1]
    max_games = None
    min_rank = None
    sample_json = None

    args = sys.argv[2:]
    i = 0
    while i < len(args):
        if args[i] == "--max-games":
            max_games = int(args[i + 1])
            i += 2
        elif args[i] == "--min-rank":
            min_rank = args[i + 1]
            i += 2
        elif args[i] == "--sample-json":
            sample_json = args[i + 1]
            i += 2
        else:
            i += 1

    mapper = ArenaIdMapper()
    if mapper.cache_size == 0:
        print("Warning: Arena ID cache is empty. Run 'arena_id_mapper build' first.")

    factory = ReplayCardFactory(mapper)

    stats = compute_stats(
        csv_path,
        mapper,
        factory,
        max_games=max_games,
        min_rank=min_rank,
        output_sample_json=sample_json,
    )
    print_stats(stats)


if __name__ == "__main__":
    main()
