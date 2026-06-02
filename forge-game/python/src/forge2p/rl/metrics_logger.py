"""Lightweight, dependency-free metrics persistence for training and evaluation.

The self-play trainers historically only ``print()`` their win-rate/loss to
stdout and persisted nothing, which made it impossible to tell after the fact
whether a run learned anything (see ``docs/PROGRESS.md``).  ``MetricsLogger``
fixes that by appending structured rows to:

* ``<run_dir>/episodes.csv`` — one row per training episode (loss, win, rolling
  win-rate, epsilon, transitions, wall-clock).  Easy to load in pandas / plot.
* ``<run_dir>/events.jsonl`` — heterogeneous events (checkpoint saves,
  head-to-head evaluations, config snapshots) as one JSON object per line.
* ``<run_dir>/config.json`` — the run configuration, written once.

It deliberately avoids TensorBoard/pandas so it works inside the project's
minimal venv; the CSV/JSONL can be fed to either later.
"""

from __future__ import annotations

import csv
import json
import os
import time
from typing import Any, Dict, List, Optional


class MetricsLogger:
    """Append-only CSV + JSONL logger for a single run."""

    def __init__(self, run_dir: str, config: Optional[Dict[str, Any]] = None) -> None:
        self.run_dir = run_dir
        os.makedirs(run_dir, exist_ok=True)
        self.episodes_path = os.path.join(run_dir, "episodes.csv")
        self.events_path = os.path.join(run_dir, "events.jsonl")
        self.config_path = os.path.join(run_dir, "config.json")
        self._start = time.time()
        self._episode_fields: Optional[List[str]] = None
        # If resuming into an existing CSV, keep its column order so rows stay aligned.
        if os.path.exists(self.episodes_path):
            try:
                with open(self.episodes_path, "r", newline="") as handle:
                    header = next(csv.reader(handle), None)
                if header:
                    self._episode_fields = header
            except OSError:
                self._episode_fields = None
        if config is not None:
            self.write_config(config)

    # -- config -----------------------------------------------------------
    def write_config(self, config: Dict[str, Any]) -> None:
        payload = dict(config)
        payload.setdefault("_started_at", time.strftime("%Y-%m-%dT%H:%M:%S"))
        with open(self.config_path, "w") as handle:
            json.dump(payload, handle, indent=2, default=str)

    # -- per-episode rows -------------------------------------------------
    def log_episode(self, **fields: Any) -> None:
        fields.setdefault("elapsed_s", round(time.time() - self._start, 3))
        if self._episode_fields is None:
            self._episode_fields = list(fields.keys())
            with open(self.episodes_path, "w", newline="") as handle:
                csv.writer(handle).writerow(self._episode_fields)
        row = [fields.get(name, "") for name in self._episode_fields]
        with open(self.episodes_path, "a", newline="") as handle:
            csv.writer(handle).writerow(row)

    # -- arbitrary events -------------------------------------------------
    def log_event(self, kind: str, **fields: Any) -> None:
        record = {"kind": kind, "elapsed_s": round(time.time() - self._start, 3)}
        record.update(fields)
        with open(self.events_path, "a") as handle:
            handle.write(json.dumps(record, default=str) + "\n")

    def close(self) -> None:  # symmetry / future-proofing; nothing buffered today
        pass
