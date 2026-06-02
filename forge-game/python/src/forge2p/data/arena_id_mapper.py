"""Arena ID to card name/properties mapper using Scryfall API with JSON cache.

Maps MTGA Arena numeric IDs (e.g., 95194=Island) to card names and properties.
Caches results locally to avoid redundant API calls.

Usage:
    # Build cache from 17Lands CSV (one-time, ~15 min for ~911 IDs)
    python -m forge2p.data.arena_id_mapper build ~/Downloads/replay_data_public.FDN.PremierDraft.csv.gz

    # Print cache stats
    python -m forge2p.data.arena_id_mapper stats
"""

from __future__ import annotations

import csv
import gzip
import json
import logging
import os
import re
import ssl
import sys
import time
import urllib.request
import urllib.error
from typing import Any, Dict, Optional, Set

logger = logging.getLogger(__name__)

_DEFAULT_CACHE_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "..",
    "data",
    "arena_id_cache.json",
)


# Known MTGA token IDs that Scryfall can't resolve (404).
# These are real tokens created by FDN set cards.
_KNOWN_TOKENS: Dict[int, Dict[str, Any]] = {
    94156: {"name": "Cat Token", "type_line": "Token Creature — Cat", "power": "1", "toughness": "1"},
    94158: {"name": "Ninja Token", "type_line": "Token Creature — Ninja", "power": "1", "toughness": "1"},
    94161: {"name": "Treasure Token", "type_line": "Token Artifact — Treasure", "power": None, "toughness": None},
    94163: {"name": "Drake Token", "type_line": "Token Creature — Drake", "power": "2", "toughness": "2"},
    94164: {"name": "Illusion Token", "type_line": "Token Creature — Illusion", "power": "1", "toughness": "1"},
    94167: {"name": "Ninja Token", "type_line": "Token Creature — Ninja", "power": "1", "toughness": "1"},
    94174: {"name": "Angel Token", "type_line": "Token Creature — Angel", "power": "4", "toughness": "4"},
    94177: {"name": "Aura Token", "type_line": "Token Enchantment — Aura", "power": None, "toughness": None},
    94178: {"name": "Treasure Token", "type_line": "Token Artifact — Treasure", "power": None, "toughness": None},
}

# Ability IDs live in the 100000+ range (e.g. 175796) and represent activated/triggered
# ability invocations.  They can never be resolved to a card name.
# Card IDs for recent sets are 5-digit (e.g. 93757, 95194), tokens are 94xxx.
_ABILITY_ID_MIN = 100000


def is_ability_id(arena_id: int) -> bool:
    """Return True if *arena_id* looks like an ability invocation, not a card/token."""
    return arena_id >= _ABILITY_ID_MIN


class ArenaIdMapper:
    """Maps MTGA Arena numeric IDs to card names and properties.

    Maintains a JSON cache and fetches unknown IDs from Scryfall API.
    """

    SCRYFALL_DELAY = 0.1  # 100ms between requests (Scryfall rate limit)

    def __init__(self, cache_path: str = _DEFAULT_CACHE_PATH) -> None:
        self.cache_path = os.path.abspath(cache_path)
        self._cache: Dict[str, Dict[str, Any]] = {}
        if os.path.exists(self.cache_path):
            self.load()

    def load(self) -> None:
        """Load cache from disk."""
        with open(self.cache_path, "r", encoding="utf-8") as f:
            self._cache = json.load(f)
        logger.info("Loaded %d entries from %s", len(self._cache), self.cache_path)

    def save(self) -> None:
        """Persist cache to disk."""
        os.makedirs(os.path.dirname(self.cache_path), exist_ok=True)
        with open(self.cache_path, "w", encoding="utf-8") as f:
            json.dump(self._cache, f, indent=2, sort_keys=True)
        logger.info("Saved %d entries to %s", len(self._cache), self.cache_path)

    def lookup(self, arena_id: int) -> Optional[Dict[str, Any]]:
        """Look up an Arena ID from cache only. Returns None if not cached."""
        return self._cache.get(str(arena_id))

    def card_name(self, arena_id: int) -> Optional[str]:
        """Convenience: return card name for an Arena ID, or None if unknown/non-card."""
        entry = self.lookup(arena_id)
        if entry is None:
            return None
        return entry.get("name")

    def fetch_and_cache(self, arena_id: int) -> Optional[Dict[str, Any]]:
        """Fetch a single Arena ID from Scryfall API and cache the result.

        Returns the cached entry, or None on network error.

        Resolution order for 404s:
        1. Check ``_KNOWN_TOKENS`` — cache as a token with name/type_line.
        2. If ``is_ability_id()`` — cache as ``{"name": null, "type": "ability"}``.
        3. Otherwise cache as ``{"name": null, "type": "unknown_token"}``.
        """
        key = str(arena_id)
        if key in self._cache:
            return self._cache[key]

        # Short-circuit known ability IDs — no need to hit the network
        if is_ability_id(arena_id):
            entry: Dict[str, Any] = {"name": None, "type": "ability"}
            self._cache[key] = entry
            return entry

        url = f"https://api.scryfall.com/cards/arena/{arena_id}"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "forge2p/1.0"})
            try:
                resp_ctx = urllib.request.urlopen(req, timeout=10)
            except (ssl.SSLError, urllib.error.URLError):
                # Fallback: unverified SSL context (broken certs on some machines)
                ctx = ssl._create_unverified_context()
                resp_ctx = urllib.request.urlopen(req, timeout=10, context=ctx)

            with resp_ctx as resp:
                data = json.loads(resp.read().decode("utf-8"))

            entry = {
                "name": data.get("name"),
                "mana_cost": data.get("mana_cost", ""),
                "cmc": data.get("cmc", 0.0),
                "type_line": data.get("type_line", ""),
                "power": data.get("power"),
                "toughness": data.get("toughness"),
                "colors": data.get("colors", []),
                "keywords": data.get("keywords", []),
                "set": data.get("set", ""),
            }
            self._cache[key] = entry
            return entry

        except urllib.error.HTTPError as e:
            if e.code == 404:
                # Check token map before giving up
                if arena_id in _KNOWN_TOKENS:
                    token = _KNOWN_TOKENS[arena_id]
                    entry = {
                        "name": token["name"],
                        "mana_cost": "",
                        "cmc": 0.0,
                        "type_line": token["type_line"],
                        "power": token.get("power"),
                        "toughness": token.get("toughness"),
                        "colors": [],
                        "keywords": [],
                        "set": "",
                        "type": "token",
                    }
                else:
                    entry = {"name": None, "type": "unknown_token"}
                self._cache[key] = entry
                return entry
            logger.warning("HTTP %d fetching arena_id %d: %s", e.code, arena_id, e)
            return None
        except Exception as e:
            logger.warning("Error fetching arena_id %d: %s", arena_id, e)
            return None

    def bulk_resolve(self, ids: Set[int], delay: Optional[float] = None) -> Dict[str, Dict[str, Any]]:
        """Resolve all unknown IDs via Scryfall API.

        Returns a dict of {arena_id_str: entry} for all resolved IDs.
        Respects Scryfall rate limits with configurable delay.
        """
        if delay is None:
            delay = self.SCRYFALL_DELAY

        unknown = {aid for aid in ids if str(aid) not in self._cache}
        if not unknown:
            logger.info("All %d IDs already cached", len(ids))
            return {str(aid): self._cache[str(aid)] for aid in ids if str(aid) in self._cache}

        logger.info("Resolving %d unknown IDs (out of %d total)...", len(unknown), len(ids))
        resolved = 0
        non_card = 0

        for i, aid in enumerate(sorted(unknown)):
            entry = self.fetch_and_cache(aid)
            if entry is not None:
                if entry.get("name") is not None:
                    resolved += 1
                else:
                    non_card += 1

            if i > 0 and delay > 0:
                time.sleep(delay)

            if (i + 1) % 50 == 0:
                logger.info("  Progress: %d/%d fetched...", i + 1, len(unknown))

        logger.info(
            "Done: %d resolved, %d non-card IDs, %d errors",
            resolved,
            non_card,
            len(unknown) - resolved - non_card,
        )
        return {str(aid): self._cache[str(aid)] for aid in ids if str(aid) in self._cache}

    @property
    def cache_size(self) -> int:
        """Number of cached entries."""
        return len(self._cache)

    def stats(self) -> Dict[str, int]:
        """Return summary statistics about the cache."""
        cards = sum(1 for e in self._cache.values() if e.get("name") is not None)
        non_cards = sum(1 for e in self._cache.values() if e.get("name") is None)
        tokens = sum(1 for e in self._cache.values() if e.get("type") == "token")
        abilities = sum(1 for e in self._cache.values() if e.get("type") == "ability")
        return {
            "total": len(self._cache),
            "cards": cards,
            "non_cards": non_cards,
            "tokens": tokens,
            "abilities": abilities,
        }


def _extract_arena_ids_from_value(value: str) -> Set[int]:
    """Extract Arena IDs from a pipe-separated string (e.g., '93757|95194|93863')."""
    ids: Set[int] = set()
    if not value or value.strip() == "":
        return ids
    for part in value.split("|"):
        part = part.strip()
        if part and re.match(r"^\d+$", part):
            ids.add(int(part))
    return ids


def scan_csv_for_ids(csv_gz_path: str, max_games: Optional[int] = None) -> Set[int]:
    """Scan a gzipped 17Lands replay CSV for all unique Arena IDs.

    Looks at opening_hand and all turn columns containing pipe-separated IDs.
    """
    all_ids: Set[int] = set()
    count = 0

    opener = gzip.open if csv_gz_path.endswith(".gz") else open
    with opener(csv_gz_path, "rt", encoding="utf-8") as f:  # type: ignore[call-overload]
        reader = csv.DictReader(f)
        for row in reader:
            count += 1
            if max_games is not None and count > max_games:
                break

            # Extract IDs from all columns that might contain pipe-separated Arena IDs
            for key, value in row.items():
                if value and "|" in value:
                    all_ids.update(_extract_arena_ids_from_value(value))
                elif value and key in ("opening_hand",) and re.match(r"^\d+$", value.strip()):
                    all_ids.add(int(value.strip()))
                # Also check single-ID columns like lands_played
                elif value and re.match(r"^\d{4,6}$", value.strip()):
                    # Could be a single Arena ID in a turn column
                    col_lower = key.lower()
                    if any(
                        kw in col_lower
                        for kw in [
                            "lands_played",
                            "creatures_cast",
                            "non_creatures_cast",
                            "instants_sorceries",
                            "cards_drawn",
                            "cards_tutored",
                            "cards_discarded",
                            "creatures_attacked",
                            "creatures_block",
                            "creatures_unblocked",
                            "in_play",
                            "in_hand",
                            "creatures_killed",
                            "opening_hand",
                            "candidate_hand",
                            "abilities",
                        ]
                    ):
                        all_ids.add(int(value.strip()))

    logger.info("Scanned %d games, found %d unique Arena IDs", count, len(all_ids))
    return all_ids


def build_cache_from_csv(
    csv_gz_path: str,
    cache_path: str = _DEFAULT_CACHE_PATH,
    max_games: Optional[int] = None,
) -> ArenaIdMapper:
    """Scan a 17Lands CSV for all Arena IDs, fetch from Scryfall, save cache."""
    print(f"Scanning CSV for unique Arena IDs...")
    ids = scan_csv_for_ids(csv_gz_path, max_games=max_games)
    print(f"Found {len(ids)} unique IDs")

    mapper = ArenaIdMapper(cache_path)
    print(f"Fetching from Scryfall (existing cache: {mapper.cache_size} entries)...")
    mapper.bulk_resolve(ids)

    stats = mapper.stats()
    print(
        f"Cache: {stats['cards']} resolved cards, "
        f"{stats.get('tokens', 0)} tokens, "
        f"{stats.get('abilities', 0)} abilities, "
        f"{stats['non_cards']} unresolved IDs"
    )

    mapper.save()
    print(f"Cache saved to {mapper.cache_path}")
    return mapper


def main() -> None:
    """CLI entry point."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    if len(sys.argv) < 2:
        print("Usage:")
        print("  python -m forge2p.data.arena_id_mapper build <csv_gz_path> [--max-games N]")
        print("  python -m forge2p.data.arena_id_mapper stats [cache_path]")
        sys.exit(1)

    cmd = sys.argv[1]

    if cmd == "build":
        if len(sys.argv) < 3:
            print("Error: provide path to CSV.gz file")
            sys.exit(1)
        csv_path = sys.argv[2]
        max_games = None
        if "--max-games" in sys.argv:
            idx = sys.argv.index("--max-games")
            max_games = int(sys.argv[idx + 1])
        build_cache_from_csv(csv_path, max_games=max_games)

    elif cmd == "stats":
        cache_path = sys.argv[2] if len(sys.argv) > 2 else _DEFAULT_CACHE_PATH
        mapper = ArenaIdMapper(cache_path)
        stats = mapper.stats()
        print(f"Cache entries: {stats['total']}")
        print(f"  Cards: {stats['cards']}")
        print(f"  Tokens: {stats.get('tokens', 0)}")
        print(f"  Abilities: {stats.get('abilities', 0)}")
        print(f"  Non-card IDs: {stats['non_cards']}")

        # Print some sample entries
        card_entries = [
            (k, v) for k, v in sorted(mapper._cache.items()) if v.get("name") is not None
        ]
        if card_entries:
            print(f"\nSample cards:")
            for k, v in card_entries[:10]:
                print(f"  {k}: {v['name']} ({v.get('type_line', '')})")
    else:
        print(f"Unknown command: {cmd}")
        sys.exit(1)


if __name__ == "__main__":
    main()
