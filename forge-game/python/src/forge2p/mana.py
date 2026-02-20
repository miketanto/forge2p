"""Mana pool and mana cost helpers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Iterable


COLOR_SYMBOLS = {"W", "U", "B", "R", "G"}


@dataclass
class ManaCost:
    """Represents a parsed mana cost."""

    generic: int
    colored: Dict[str, int]
    x_count: int = 0

    @classmethod
    def parse(cls, cost: str | None) -> "ManaCost":
        if not cost:
            return cls(0, {})
        generic = 0
        colored: Dict[str, int] = {}
        x_count = 0
        buffer = ""
        for char in cost.upper():
            if char.isdigit():
                buffer += char
                continue
            if buffer:
                generic += int(buffer)
                buffer = ""
            if char == "X":
                x_count += 1
            elif char in COLOR_SYMBOLS:
                colored[char] = colored.get(char, 0) + 1
            else:
                generic += 1
        if buffer:
            generic += int(buffer)
        return cls(generic, colored, x_count)

    def __str__(self) -> str:
        parts: list[str] = []
        if self.generic:
            parts.append(str(self.generic))
        for symbol, amount in sorted(self.colored.items()):
            parts.append(symbol * amount)
        return "".join(parts) or "0"


class ManaPool:
    """Tracks floating mana for a player."""

    def __init__(self) -> None:
        self._pool: Dict[str, int] = {}

    def add(self, symbol: str, amount: int = 1) -> None:
        symbol = symbol.upper()
        self._pool[symbol] = self._pool.get(symbol, 0) + amount

    def can_pay(self, cost: ManaCost) -> bool:
        if self.total_mana() < cost.generic + sum(cost.colored.values()):
            return False
        for symbol, amount in cost.colored.items():
            if self._pool.get(symbol, 0) < amount:
                return False
        return True

    def pay(self, cost: ManaCost) -> bool:
        if not self.can_pay(cost):
            return False
        for symbol, amount in cost.colored.items():
            self._pool[symbol] -= amount
            if self._pool[symbol] == 0:
                self._pool.pop(symbol)
        remaining = cost.generic
        if remaining:
            remaining = self._consume_generic(remaining)
        return remaining == 0

    def _consume_generic(self, amount: int) -> int:
        for symbol in list(self._pool):
            if amount == 0:
                break
            take = min(self._pool[symbol], amount)
            self._pool[symbol] -= take
            amount -= take
            if self._pool[symbol] == 0:
                self._pool.pop(symbol)
        return amount

    def clear(self) -> None:
        self._pool.clear()

    def total_mana(self) -> int:
        return sum(self._pool.values())

    def as_dict(self) -> Dict[str, int]:
        return dict(self._pool)
