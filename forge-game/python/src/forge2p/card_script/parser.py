"""Parser for Forge .txt card script format.

Reads Forge's key-value card script files and produces structured
Python dataclasses representing card templates.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Optional, Tuple


@dataclass(frozen=True)
class ParsedAbility:
    """A parsed A: line from a Forge card script.

    Example: A:SP$ DealDamage | ValidTgts$ Any | NumDmg$ 3
    """

    record_type: str  # "SP" (spell), "AB" (activated), "DB" (sub-ability)
    api_type: str  # "DealDamage", "Pump", "GainLife", etc.
    params: Dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class ParsedTrigger:
    """A parsed T: line from a Forge card script.

    Example: T:Mode$ ChangesZone | Origin$ Any | Destination$ Battlefield | Execute$ TrigGainLife
    """

    mode: str  # "ChangesZone", "SpellCast", "Attacks", etc.
    execute: str  # SVar name to execute when triggered
    description: str = ""
    params: Dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class ParsedStatic:
    """A parsed S: line from a Forge card script.

    Example: S:Mode$ Continuous | Affected$ Creature.YouCtrl | AddPower$ 1
    """

    mode: str  # "Continuous", "Prevention", etc.
    description: str = ""
    params: Dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class ParsedReplacement:
    """A parsed R: line from a Forge card script.

    Example: R:Event$ Moved | ValidCard$ Card | Destination$ Graveyard
    """

    event: str  # "Moved", "DamageDone", etc.
    description: str = ""
    params: Dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class CardScript:
    """Top-level parsed card script — an immutable card template.

    Represents all data from a single Forge .txt card script file.
    """

    name: str
    mana_cost: Optional[str] = None
    types: Tuple[str, ...] = ()
    subtypes: Tuple[str, ...] = ()
    pt: Optional[Tuple[int, int]] = None
    keywords: frozenset[str] = field(default_factory=frozenset)
    keyword_params: Dict[str, str] = field(default_factory=dict)
    abilities: Tuple[ParsedAbility, ...] = ()
    triggers: Tuple[ParsedTrigger, ...] = ()
    statics: Tuple[ParsedStatic, ...] = ()
    replacements: Tuple[ParsedReplacement, ...] = ()
    svars: Dict[str, str] = field(default_factory=dict)
    oracle: str = ""
    text: Optional[str] = None
    loyalty: Optional[int] = None
    deck_has: Optional[str] = None
    deck_hints: Optional[str] = None
