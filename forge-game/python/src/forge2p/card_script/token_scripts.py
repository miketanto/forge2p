"""Token creation from Forge token script names.

Forge's Token ability references tokens by script name conventions:
    {color}_{power}_{toughness}_{subtype}[_{keyword}]
    {color}_a_{subtype}_sac   (artifact tokens like Treasure/Food)

Color codes: w=White, u=Blue, b=Black, r=Red, g=Green, c=Colorless
Multi-color uses concatenated codes: bg = Black+Green

Examples:
    g_3_3_beast       -> Green 3/3 Beast creature token
    w_1_1_soldier     -> White 1/1 Soldier creature token
    r_1_1_goblin      -> Red 1/1 Goblin creature token
    w_1_1_spirit_flying -> White 1/1 Spirit with Flying
    c_a_treasure_sac  -> Colorless Treasure artifact token
    c_a_food_sac      -> Colorless Food artifact token
    bg_1_1_insect_flying -> Black/Green 1/1 Insect with Flying
    g_1_1_elf_warrior -> Green 1/1 Elf Warrior (two subtypes)
"""

from __future__ import annotations

from typing import Any

from forge2p.card import Card

COLOR_MAP = {
    "w": "White",
    "u": "Blue",
    "b": "Black",
    "r": "Red",
    "g": "Green",
    "c": None,  # Colorless
}

KNOWN_KEYWORDS = {
    "flying", "trample", "haste", "lifelink", "deathtouch",
    "vigilance", "first_strike", "double_strike", "reach",
    "menace", "defender", "hexproof", "indestructible", "flash",
    "noblock",  # Can't block (used by rat tokens)
}


def _parse_colors(color_str: str) -> list[str]:
    """Parse color code string into list of color names.

    Single char: 'g' -> ['Green']
    Multi char: 'bg' -> ['Black', 'Green']
    Colorless: 'c' -> []
    """
    if color_str == "c":
        return []
    colors = []
    for ch in color_str:
        color = COLOR_MAP.get(ch)
        if color is not None:
            colors.append(color)
    return colors


def parse_token_script_name(script_name: str) -> dict[str, Any]:
    """Parse a Forge token script name into token properties.

    Returns a dict with keys:
        colors: list[str]     - Color names (e.g., ['Green'])
        power: int | None     - Power (None for non-creature artifacts)
        toughness: int | None - Toughness (None for non-creature artifacts)
        subtypes: list[str]   - Creature subtypes (e.g., ['Beast'])
        keywords: list[str]   - Keywords (e.g., ['Flying'])
        is_artifact: bool     - True for artifact tokens (Treasure, Food, etc.)
    """
    parts = script_name.split("_")

    # Determine color prefix: find where colors end and stats begin
    # Colors are sequences of single lowercase chars from COLOR_MAP
    color_str = parts[0]
    colors = _parse_colors(color_str)
    rest = parts[1:]

    # Check for artifact token pattern: {color}_a_{subtype}_sac
    if len(rest) >= 2 and rest[0] == "a":
        # Artifact token
        subtype_parts = rest[1:]
        # Remove trailing "sac" if present
        if subtype_parts and subtype_parts[-1] == "sac":
            subtype_parts = subtype_parts[:-1]
        subtypes = [p.capitalize() for p in subtype_parts]
        return {
            "colors": colors,
            "power": None,
            "toughness": None,
            "subtypes": subtypes,
            "keywords": [],
            "is_artifact": True,
        }

    # Creature token pattern: {color}_{power}_{toughness}_{subtype}[_{keyword_or_subtype}]*
    power = int(rest[0])
    toughness = int(rest[1])
    remaining = rest[2:]

    subtypes: list[str] = []
    keywords: list[str] = []

    for part in remaining:
        part_lower = part.lower()
        if part_lower in KNOWN_KEYWORDS:
            # Map underscored keywords to proper names
            kw = part.capitalize()
            if part_lower == "first_strike":
                kw = "First Strike"
            elif part_lower == "double_strike":
                kw = "Double Strike"
            keywords.append(kw)
        else:
            subtypes.append(part.capitalize())

    return {
        "colors": colors,
        "power": power,
        "toughness": toughness,
        "subtypes": subtypes,
        "keywords": keywords,
        "is_artifact": False,
    }


def create_token_from_script(
    script_name: str,
    owner_id: int,
    card_id: int,
) -> Card:
    """Create a token Card from a Forge token script name.

    Args:
        script_name: The token script name (e.g., "g_3_3_beast")
        owner_id: The player ID who owns the token
        card_id: Unique card ID for the token

    Returns:
        A Card instance configured as a token
    """
    info = parse_token_script_name(script_name)

    # Build the token name from subtypes
    name = " ".join(info["subtypes"]) if info["subtypes"] else "Token"

    # Build types tuple
    types: list[str] = []
    if info["is_artifact"]:
        types.append("Artifact")
    if info["power"] is not None:
        types.append("Creature")

    # Build subtypes tuple
    subtypes = tuple(info["subtypes"])

    # Build keywords set
    kw_set = set()
    for kw in info["keywords"]:
        kw_set.add(kw.upper())

    return Card(
        card_id=card_id,
        name=name,
        owner_id=owner_id,
        types=tuple(types),
        subtypes=subtypes,
        power=info["power"],
        toughness=info["toughness"],
        keywords=kw_set,
        is_token=True,
        controller_id=owner_id,
    )
