"""CardDatabase: load and manage parsed Forge card scripts.

Provides lookup by card name and factory method to create Card instances
from parsed CardScript templates.
"""

from __future__ import annotations

import logging
import os
from typing import Dict, List, Optional

from ..card import Card
from .parser import CardScript, parse_card_script

logger = logging.getLogger(__name__)


class CardDatabase:
    """Collection of parsed card scripts with lookup and Card factory."""

    def __init__(self) -> None:
        self._scripts: Dict[str, CardScript] = {}

    def load_folder(self, path: str) -> int:
        """Recursively find all .txt files in *path*, parse each, store by name.

        Returns the number of successfully loaded cards.
        Logs warnings for files that fail to parse.
        """
        loaded = 0
        for root, _dirs, files in os.walk(path):
            for fname in files:
                if not fname.endswith(".txt"):
                    continue
                filepath = os.path.join(root, fname)
                try:
                    with open(filepath, "r", encoding="utf-8") as f:
                        text = f.read()
                    script = parse_card_script(text)
                    self._scripts[script.name] = script
                    loaded += 1
                except Exception as exc:
                    logger.warning("Failed to parse %s: %s", filepath, exc)
        return loaded

    def load_script(self, script: CardScript) -> None:
        """Register a pre-parsed CardScript directly."""
        self._scripts[script.name] = script

    def get_script(self, name: str) -> Optional[CardScript]:
        """Look up a card script by exact name."""
        return self._scripts.get(name)

    def create_card(self, name: str, card_id: int, owner_id: int) -> Card:
        """Create a Card instance from a CardScript.

        Sets name, mana_cost, types, subtypes, power, toughness, keywords,
        flashback_cost, kicker_cost, and the card_script reference.

        Raises KeyError if the card name is not in the database.
        """
        script = self._scripts.get(name)
        if script is None:
            raise KeyError(f"Card '{name}' not found in database")

        # Build keywords set (uppercased to match engine convention)
        kw_set = {kw.upper() for kw in script.keywords}

        # Extract special keyword params
        flashback_cost = script.keyword_params.get("Flashback")
        kicker_cost = script.keyword_params.get("Kicker")

        return Card(
            card_id=card_id,
            name=script.name,
            owner_id=owner_id,
            mana_cost=script.mana_cost,
            types=script.types,
            subtypes=script.subtypes,
            power=script.pt[0] if script.pt else None,
            toughness=script.pt[1] if script.pt else None,
            keywords=kw_set,
            flashback_cost=flashback_cost,
            kicker_cost=kicker_cost,
            card_script=script,
        )

    def list_cards(self) -> List[str]:
        """List all loaded card names (sorted)."""
        return sorted(self._scripts.keys())

    def card_count(self) -> int:
        """Number of loaded card scripts."""
        return len(self._scripts)
