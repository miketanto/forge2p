"""Parser for Forge .txt card script format.

Reads Forge's key-value card script files and produces structured
Python dataclasses representing card templates.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

# Known card types and supertypes for parsing the Types: line
CARD_TYPES = frozenset({
    "Creature", "Instant", "Sorcery", "Enchantment",
    "Artifact", "Land", "Planeswalker", "Tribal",
})
SUPERTYPES = frozenset({"Basic", "Legendary", "Snow", "World"})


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


# ── Parsing helpers ──────────────────────────────────────────────────────────


def parse_type_line(type_line: str) -> Tuple[Tuple[str, ...], Tuple[str, ...]]:
    """Parse a Forge Types: line into (types, subtypes).

    Known card types: Creature, Instant, Sorcery, Enchantment, Artifact, Land, Planeswalker, Tribal
    Known supertypes (stripped): Basic, Legendary, Snow, World
    Everything else after card types = subtypes.
    """
    words = type_line.strip().split()
    types: List[str] = []
    subtypes: List[str] = []
    found_card_type = False
    for word in words:
        if word in SUPERTYPES:
            continue  # skip supertypes
        if word in CARD_TYPES:
            types.append(word)
            found_card_type = True
        else:
            # Once we've seen at least one card type, remaining words are subtypes
            if found_card_type:
                subtypes.append(word)
            else:
                # Unknown word before any card type — treat as subtype
                subtypes.append(word)
    return tuple(types), tuple(subtypes)


def _parse_pt(pt_str: str) -> Optional[Tuple[int, int]]:
    """Parse a P/T string like '4/4' into (power, toughness)."""
    pt_str = pt_str.strip()
    if "/" not in pt_str:
        return None
    parts = pt_str.split("/")
    if len(parts) != 2:
        return None
    try:
        return (int(parts[0]), int(parts[1]))
    except ValueError:
        return None


def _parse_ability_line(line_content: str) -> ParsedAbility:
    """Parse an ability line content (after 'A:') into a ParsedAbility.

    Format: SP$ DealDamage | ValidTgts$ Any | NumDmg$ 3 | SpellDescription$ ...
    First token is record_type$ api_type, rest are key$ value pairs.
    """
    parts = [p.strip() for p in line_content.split("|")]
    record_type = ""
    api_type = ""
    params: Dict[str, str] = {}

    for i, part in enumerate(parts):
        if "$" in part:
            key, value = part.split("$", 1)
            key = key.strip()
            value = value.strip()
            if i == 0:
                # First part: record_type$ api_type
                record_type = key
                api_type = value
            else:
                params[key] = value
        elif i == 0 and part:
            # First part without $, just treat as api_type
            record_type = "SP"
            api_type = part

    return ParsedAbility(record_type=record_type, api_type=api_type, params=params)


def _parse_pipe_params(content: str) -> Dict[str, str]:
    """Parse pipe-delimited key$ value pairs into a dict."""
    params: Dict[str, str] = {}
    for part in content.split("|"):
        part = part.strip()
        if "$" in part:
            key, value = part.split("$", 1)
            params[key.strip()] = value.strip()
    return params


def _parse_trigger_line(content: str) -> ParsedTrigger:
    """Parse a T: line content into a ParsedTrigger."""
    all_params = _parse_pipe_params(content)
    mode = all_params.pop("Mode", "")
    execute = all_params.pop("Execute", "")
    description = all_params.pop("TriggerDescription", "")
    return ParsedTrigger(
        mode=mode, execute=execute, description=description, params=all_params
    )


def _parse_static_line(content: str) -> ParsedStatic:
    """Parse an S: line content into a ParsedStatic."""
    all_params = _parse_pipe_params(content)
    mode = all_params.pop("Mode", "")
    description = all_params.pop("Description", "")
    return ParsedStatic(mode=mode, description=description, params=all_params)


def _parse_replacement_line(content: str) -> ParsedReplacement:
    """Parse an R: line content into a ParsedReplacement."""
    all_params = _parse_pipe_params(content)
    event = all_params.pop("Event", "")
    description = all_params.pop("Description", "")
    return ParsedReplacement(event=event, description=description, params=all_params)


def _parse_svar_line(content: str) -> Tuple[str, str]:
    """Parse an SVar: line content into (name, value).

    Format: SVar:VarName:value content
    """
    # content is everything after "SVar:"
    colon_idx = content.find(":")
    if colon_idx == -1:
        return (content.strip(), "")
    name = content[:colon_idx].strip()
    value = content[colon_idx + 1:].strip()
    return (name, value)


def parse_card_script(text: str) -> CardScript:
    """Parse a Forge .txt card script into a CardScript dataclass.

    Handles all standard line types: Name, ManaCost, Types, PT, Oracle,
    Loyalty, DeckHas, DeckHints, Text, K:, A:, T:, S:, R:, SVar:.
    ALTERNATE sections (double-faced cards) are skipped.
    Unknown lines are ignored gracefully.
    """
    name: Optional[str] = None
    mana_cost: Optional[str] = None
    types: Tuple[str, ...] = ()
    subtypes: Tuple[str, ...] = ()
    pt: Optional[Tuple[int, int]] = None
    oracle: str = ""
    text_field: Optional[str] = None
    loyalty: Optional[int] = None
    deck_has: Optional[str] = None
    deck_hints: Optional[str] = None
    keywords: List[str] = []
    keyword_params: Dict[str, str] = {}
    abilities: List[ParsedAbility] = []
    triggers: List[ParsedTrigger] = []
    statics: List[ParsedStatic] = []
    replacements: List[ParsedReplacement] = []
    svars: Dict[str, str] = {}
    in_alternate = False

    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue

        # Skip ALTERNATE sections (double-faced / split cards)
        if line == "ALTERNATE":
            in_alternate = True
            continue
        if in_alternate:
            continue

        if line.startswith("Name:"):
            name = line[len("Name:"):].strip()
        elif line.startswith("ManaCost:"):
            val = line[len("ManaCost:"):].strip()
            mana_cost = val if val.lower() != "no cost" else None
        elif line.startswith("Types:"):
            types, subtypes = parse_type_line(line[len("Types:"):])
        elif line.startswith("PT:"):
            pt = _parse_pt(line[len("PT:"):])
        elif line.startswith("Oracle:"):
            oracle = line[len("Oracle:"):].strip()
        elif line.startswith("Text:"):
            text_field = line[len("Text:"):].strip()
        elif line.startswith("Loyalty:"):
            try:
                loyalty = int(line[len("Loyalty:"):].strip())
            except ValueError:
                pass
        elif line.startswith("DeckHas:"):
            deck_has = line[len("DeckHas:"):].strip()
        elif line.startswith("DeckHints:"):
            deck_hints = line[len("DeckHints:"):].strip()
        elif line.startswith("K:"):
            kw_val = line[len("K:"):].strip()
            if ":" in kw_val:
                # Parameterized keyword: K:Kicker:R or K:Flashback:3 R R
                kw_name, kw_param = kw_val.split(":", 1)
                kw_name = kw_name.strip()
                kw_param = kw_param.strip()
                keywords.append(kw_name)
                keyword_params[kw_name] = kw_param
            else:
                keywords.append(kw_val)
        elif line.startswith("A:"):
            ab_content = line[len("A:"):].strip()
            abilities.append(_parse_ability_line(ab_content))
        elif line.startswith("T:"):
            trig_content = line[len("T:"):].strip()
            triggers.append(_parse_trigger_line(trig_content))
        elif line.startswith("S:"):
            static_content = line[len("S:"):].strip()
            statics.append(_parse_static_line(static_content))
        elif line.startswith("R:"):
            repl_content = line[len("R:"):].strip()
            replacements.append(_parse_replacement_line(repl_content))
        elif line.startswith("SVar:"):
            svar_content = line[len("SVar:"):].strip()
            svar_name, svar_value = _parse_svar_line(svar_content)
            svars[svar_name] = svar_value
        else:
            # Unknown line — skip gracefully
            pass

    if name is None:
        raise ValueError("Card script missing required 'Name:' field")

    return CardScript(
        name=name,
        mana_cost=mana_cost,
        types=types,
        subtypes=subtypes,
        pt=pt,
        keywords=frozenset(keywords),
        keyword_params=keyword_params,
        abilities=tuple(abilities),
        triggers=tuple(triggers),
        statics=tuple(statics),
        replacements=tuple(replacements),
        svars=svars,
        oracle=oracle,
        text=text_field,
        loyalty=loyalty,
        deck_has=deck_has,
        deck_hints=deck_hints,
    )
