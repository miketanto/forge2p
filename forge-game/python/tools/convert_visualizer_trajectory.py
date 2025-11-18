#!/usr/bin/env python3
"""Convert visualizer JSONL step logs into PPO imitation trajectories."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Aggregate the FastAPI visualizer's per-step JSONL export into the"
            " imitation-friendly JSON format expected by ``rl_self_play_ppo_lstm_il``."
        )
    )
    parser.add_argument(
        "input",
        type=Path,
        help="Path to the visualizer's JSONL step log (e.g. python/data/trajectory.jsonl)",
    )
    parser.add_argument(
        "output",
        type=Path,
        help="Where to write the aggregated trajectories (typically a .json file)",
    )
    parser.add_argument(
        "--default-seed",
        type=int,
        default=0,
        help=(
            "Seed to attach to each synthesized trajectory. If the log spans multiple games,"
            " every game reuses this value unless --increment-seed is specified."
        ),
    )
    parser.add_argument(
        "--increment-seed",
        action="store_true",
        help="Increment the seed for each trajectory (default: reuse --default-seed).",
    )
    parser.add_argument(
        "--max-games",
        type=int,
        default=None,
        help="Optional cap on the number of trajectories to emit.",
    )
    parser.add_argument(
        "--keep-fields",
        nargs="*",
        default=["action", "is_human"],
        help=(
            "Fields to preserve from each step. The default keeps only the action string"
            " and the optional is_human flag to minimize file size."
        ),
    )
    return parser.parse_args()


def _read_records(path: Path) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_no, raw_line in enumerate(handle, start=1):
            stripped = raw_line.strip()
            if not stripped:
                continue
            try:
                record = json.loads(stripped)
            except json.JSONDecodeError as exc:  # pragma: no cover - user data issue
                raise ValueError(f"Unable to parse JSON on line {line_no}: {exc}") from exc
            action = record.get("action")
            if not isinstance(action, str):
                # Skip bookkeeping rows (e.g. mulligans) that do not record an action.
                continue
            records.append(record)
    if not records:
        raise ValueError("No actionable records found in the provided log.")
    return records


def _is_new_game(
    current: Sequence[Dict[str, Any]],
    record: Dict[str, Any],
    prev_turn: Optional[int],
) -> bool:
    if not current:
        return False
    observation = record.get("observation") or {}
    turn = observation.get("turn")
    if turn is None or prev_turn is None:
        return False
    if turn < prev_turn:
        return True
    if turn == 1 and prev_turn > 1:
        phase = observation.get("phase")
        if isinstance(phase, str) and phase.upper().startswith("BEGIN"):
            return True
    return False


def _split_games(records: Sequence[Dict[str, Any]]) -> Iterable[List[Dict[str, Any]]]:
    games: List[List[Dict[str, Any]]] = []
    current: List[Dict[str, Any]] = []
    prev_turn: Optional[int] = None
    for record in records:
        if _is_new_game(current, record, prev_turn):
            if current:
                games.append(current)
            current = []
            prev_turn = None
        current.append(record)
        observation = record.get("observation") or {}
        turn = observation.get("turn")
        prev_turn = turn if isinstance(turn, int) else prev_turn
        reward = record.get("reward")
        if isinstance(reward, (int, float)) and reward != 0:
            games.append(current)
            current = []
            prev_turn = None
    if current:
        games.append(current)
    return games


def _trim_step(record: Dict[str, Any], keep_fields: Sequence[str]) -> Dict[str, Any]:
    if not keep_fields:
        return {"action": record.get("action"), "is_human": record.get("is_human", True)}
    trimmed: Dict[str, Any] = {}
    for field in keep_fields:
        if field in record:
            trimmed[field] = record[field]
    if "action" not in trimmed:
        trimmed["action"] = record.get("action")
    if "is_human" not in trimmed:
        trimmed["is_human"] = record.get("is_human", True)
    return trimmed


def convert(
    input_path: Path,
    output_path: Path,
    default_seed: int,
    increment_seed: bool,
    max_games: Optional[int],
    keep_fields: Sequence[str],
) -> None:
    records = _read_records(input_path)
    games = list(_split_games(records))
    if not games:
        raise ValueError("The provided log did not contain a complete game.")
    if max_games is not None:
        games = games[:max_games]
    trajectories = []
    for game_index, game_steps in enumerate(games):
        seed = default_seed + game_index if increment_seed else default_seed
        trimmed_steps = [_trim_step(step, keep_fields) for step in game_steps]
        trajectories.append({"seed": seed, "steps": trimmed_steps})
    if output_path.suffix.lower() == ".jsonl":
        with output_path.open("w", encoding="utf-8") as handle:
            for trajectory in trajectories:
                handle.write(json.dumps(trajectory) + "\n")
    else:
        with output_path.open("w", encoding="utf-8") as handle:
            json.dump(trajectories, handle, indent=2)
            handle.write("\n")


def main() -> None:
    args = parse_args()
    convert(
        input_path=args.input,
        output_path=args.output,
        default_seed=args.default_seed,
        increment_seed=args.increment_seed,
        max_games=args.max_games,
        keep_fields=args.keep_fields,
    )


if __name__ == "__main__":
    main()
