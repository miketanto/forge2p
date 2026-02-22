"""Card library utilities for loading cards from Forge script files.

Provides a lightweight card-from-script loader that creates Card objects
from Forge .txt card script files. This bridges the gap between downloaded
scripts and the game engine.

When W1's CardDatabase is merged, this module can delegate to it.
For now, it parses basic script properties (Name, ManaCost, Types, PT, K:)
and creates Card objects suitable for gameplay testing.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

from forge2p.card import Card
from forge2p.game_action_util import (
    register_spell_effect,
    register_activated_ability,
    ActivatedAbilityTemplate,
)


def load_card_from_script(
    filepath: Path,
    card_id: int,
    owner_id: int,
) -> Card:
    """Load a Card from a Forge .txt script file.

    Parses basic card properties: Name, ManaCost, Types, PT, Keywords.
    Does NOT register spell effects or abilities — call register_card_effects()
    separately for that.

    Args:
        filepath: Path to the .txt script file
        card_id: Unique card ID
        owner_id: Owner player ID

    Returns:
        A Card instance with basic properties set
    """
    text = filepath.read_text(encoding="utf-8")
    return _parse_card_script(text, card_id, owner_id)


def load_card_by_name(
    name: str,
    cardsfolder: Path,
    card_id: int,
    owner_id: int,
) -> Card:
    """Load a Card by name from the cardsfolder.

    Args:
        name: Card name (e.g., "Lightning Bolt")
        cardsfolder: Path to cardsfolder directory
        card_id: Unique card ID
        owner_id: Owner player ID

    Returns:
        A Card instance
    """
    from tools.download_cards import card_name_to_path
    rel_path = card_name_to_path(name)
    filepath = cardsfolder / rel_path
    if not filepath.exists():
        raise FileNotFoundError(f"Card script not found: {filepath}")
    return load_card_from_script(filepath, card_id, owner_id)


def _parse_card_script(text: str, card_id: int, owner_id: int) -> Card:
    """Parse a Forge card script text into a Card object."""
    lines = text.strip().splitlines()

    name = ""
    mana_cost: Optional[str] = None
    types_list: list[str] = []
    subtypes_list: list[str] = []
    power: Optional[int] = None
    toughness: Optional[int] = None
    keywords: set[str] = set()
    mana_production: Optional[str] = None
    target_types: list[str] = []
    flashback_cost: Optional[str] = None
    kicker_cost: Optional[str] = None
    enters_tapped: bool = False

    for line in lines:
        line = line.strip()

        if line.startswith("Name:"):
            name = line.split(":", 1)[1].strip()

        elif line.startswith("ManaCost:"):
            # Forge uses space-separated format "3 W W", convert to compact "3WW"
            raw_cost = line.split(":", 1)[1].strip()
            mana_cost = raw_cost.replace(" ", "")

        elif line.startswith("Types:"):
            raw_types = line.split(":", 1)[1].strip()
            # Parse types: "Creature Angel" or "Creature Elf Druid" etc.
            # Primary types: Creature, Instant, Sorcery, Enchantment, Artifact, Land, Planeswalker
            primary_types = {"Creature", "Instant", "Sorcery", "Enchantment",
                           "Artifact", "Land", "Planeswalker", "Tribal"}
            for t in raw_types.split():
                if t in primary_types:
                    types_list.append(t)
                else:
                    subtypes_list.append(t)

        elif line.startswith("PT:"):
            pt = line.split(":", 1)[1].strip()
            if "/" in pt:
                p_str, t_str = pt.split("/")
                try:
                    power = int(p_str.strip())
                    toughness = int(t_str.strip())
                except ValueError:
                    pass  # Variable P/T like X/X

        elif line.startswith("K:"):
            kw_raw = line[2:].strip()
            # Handle simple keywords
            kw_upper = kw_raw.upper().replace(" ", "_")
            if kw_upper in {"FLYING", "TRAMPLE", "HASTE", "LIFELINK",
                           "DEATHTOUCH", "VIGILANCE", "REACH", "MENACE",
                           "DEFENDER", "HEXPROOF", "INDESTRUCTIBLE", "FLASH",
                           "PROWESS", "CHANGELING"}:
                keywords.add(kw_upper)
            elif kw_raw.upper() == "FIRST STRIKE":
                keywords.add("FIRST_STRIKE")
            elif kw_raw.upper() == "DOUBLE STRIKE":
                keywords.add("DOUBLE_STRIKE")
            elif kw_raw.startswith("Flashback:"):
                flashback_cost = kw_raw.split(":", 1)[1].strip()
            elif kw_raw.startswith("Kicker:"):
                kicker_cost = kw_raw.split(":", 1)[1].strip()
            elif kw_raw.startswith("Ward:"):
                keywords.add("WARD")
            elif kw_raw.startswith("Equip:"):
                pass  # Equipment cost, handled separately
            elif kw_raw.startswith("Enchant:"):
                pass  # Enchantment targeting, handled separately

        # Detect mana production from AB$ Mana abilities
        elif line.startswith("A:") and "AB$ Mana" in line:
            m = re.search(r"Produced\$\s*(\S+)", line)
            if m:
                produced = m.group(1)
                if produced.startswith("Combo"):
                    # Multi-mana like "Combo R W" - take first
                    parts = produced.split()
                    if len(parts) > 1:
                        mana_production = parts[1]
                else:
                    mana_production = produced

        # Detect target types from SP$ abilities
        elif line.startswith("A:") and "SP$" in line:
            if "ValidTgts$" in line:
                m = re.search(r"ValidTgts\$\s*(\S+)", line)
                if m:
                    tgt = m.group(1)
                    if tgt == "Any":
                        target_types = ["Player", "Creature"]
                    elif "Creature" in tgt:
                        target_types = ["Creature"]
                    elif "Player" in tgt or "Opponent" in tgt:
                        target_types = ["Player"]

        # Detect enters tapped
        elif "ETBTapped" in line or "ETB$ True" in line:
            enters_tapped = True

    return Card(
        card_id=card_id,
        name=name,
        owner_id=owner_id,
        mana_cost=mana_cost,
        types=tuple(types_list),
        subtypes=tuple(subtypes_list),
        power=power,
        toughness=toughness,
        keywords=keywords,
        mana_production=mana_production,
        target_types=tuple(target_types),
        flashback_cost=flashback_cost,
        kicker_cost=kicker_cost,
        enters_tapped=enters_tapped,
        controller_id=owner_id,
    )


def register_card_effects_from_script(filepath: Path) -> None:
    """Register spell effects and abilities from a Forge script file.

    Parses A: lines for SP$ abilities and registers them with the game engine's
    effect registry. Currently supports:
    - SP$ DealDamage → register_spell_effect
    - SP$ Pump → register_spell_effect
    - SP$ DestroyAll → register_spell_effect
    - SP$ Destroy → register_spell_effect
    - AB$ Mana → register_activated_ability (mana ability)
    """
    text = filepath.read_text(encoding="utf-8")
    lines = text.strip().splitlines()

    name = ""
    for line in lines:
        if line.startswith("Name:"):
            name = line.split(":", 1)[1].strip()
            break

    if not name:
        return

    for line in lines:
        line = line.strip()

        if line.startswith("A:") and "SP$ DealDamage" in line:
            m = re.search(r"NumDmg\$\s*(\d+)", line)
            if m:
                dmg = int(m.group(1))
                register_spell_effect(
                    name,
                    lambda ctx, target, _dmg=dmg: _deal_damage_effect(ctx, target, _dmg),
                )

        elif line.startswith("A:") and "SP$ Pump" in line and "SP$ PumpAll" not in line:
            att_m = re.search(r"NumAtt\$\s*([+-]?\d+)", line)
            def_m = re.search(r"NumDef\$\s*([+-]?\d+)", line)
            att = int(att_m.group(1)) if att_m else 0
            def_ = int(def_m.group(1)) if def_m else 0
            register_spell_effect(
                name,
                lambda ctx, target, _a=att, _d=def_: _pump_effect(ctx, target, _a, _d),
            )

        elif line.startswith("A:") and "SP$ DestroyAll" in line:
            register_spell_effect(
                name,
                lambda ctx, target: _destroy_all_effect(ctx),
            )

        elif line.startswith("A:") and "SP$ Charm" in line:
            # Parse SVars from the script
            svars = _parse_svars(lines)
            # Parse Choices$ to get mode names
            choices_m = re.search(r"Choices\$\s*(\S+)", line)
            if choices_m:
                register_spell_effect(
                    name,
                    lambda ctx, target, _svars=svars, _line=line: _charm_effect(ctx, target, _svars, _line),
                )

        elif line.startswith("A:") and "SP$ Destroy" in line and "DestroyAll" not in line:
            register_spell_effect(
                name,
                lambda ctx, target: _destroy_effect(ctx, target),
            )

        elif line.startswith("A:") and "AB$ Mana" in line:
            m = re.search(r"Produced\$\s*(\S+)", line)
            if m:
                produced = m.group(1)
                if produced.startswith("Combo"):
                    parts = produced.split()
                    if len(parts) > 1:
                        produced = parts[1]
                register_activated_ability(
                    name,
                    ActivatedAbilityTemplate(
                        key="mana",
                        effect=lambda ctx, _p=produced: _mana_effect(ctx, _p),
                        cost_tap=True,
                        is_mana_ability=True,
                    ),
                )


def _deal_damage_effect(ctx, target, amount: int):
    """Apply DealDamage effect. ctx is a SpellContext dataclass."""
    if hasattr(target, "mark_damage"):
        # Target is a creature Card
        target.mark_damage(amount)
    elif hasattr(target, "life"):
        # Target is a Player
        target.life -= amount


def _pump_effect(ctx, target, att: int, def_: int):
    """Apply Pump effect (temporary +X/+Y). ctx is a SpellContext."""
    from forge2p.card import TemporaryEffect
    if hasattr(target, "temporary_effects"):
        target.temporary_effects.append(
            TemporaryEffect(power_mod=att, toughness_mod=def_)
        )


def _destroy_all_effect(ctx, _target=None):
    """Apply DestroyAll effect (destroy all creatures). ctx is a SpellContext."""
    from forge2p.zone import ZoneType
    game = ctx.game
    for player in game.players:
        bf = player.zone(ZoneType.BATTLEFIELD)
        creatures = [c for c in bf.cards if c.is_creature()]
        for c in creatures:
            gy = player.zone(ZoneType.GRAVEYARD)
            c.move_to(gy)


def _destroy_effect(ctx, target):
    """Apply Destroy effect on a single target. ctx is a SpellContext."""
    from forge2p.zone import ZoneType
    if hasattr(target, "owner_id"):
        game = ctx.game
        owner = game.players[target.owner_id]
        gy = owner.zone(ZoneType.GRAVEYARD)
        target.move_to(gy)


def _mana_effect(ctx, produced: str):
    """Add mana to player's pool. ctx is an ActivatedAbilityContext."""
    controller = ctx.controller
    controller.mana_pool.add(produced)


def _parse_svars(lines: list[str]) -> dict[str, str]:
    """Extract SVar definitions from script lines.

    ``SVar:Mode1:DB$ GainLife | ...`` → ``{"Mode1": "DB$ GainLife | ..."}``
    """
    svars: dict[str, str] = {}
    for line in lines:
        line = line.strip()
        if line.startswith("SVar:"):
            parts = line.split(":", 2)
            if len(parts) >= 3:
                svars[parts[1]] = parts[2]
    return svars


def _charm_effect(ctx, target, svars: dict[str, str], ability_line: str):
    """Execute a Charm spell effect by auto-picking mode 1.

    ctx is a SpellContext from game_action_util.
    """
    from .ability_engine import build_default_engine, _parse_svar_string

    engine = build_default_engine()

    # Parse the ability line to extract params
    params = {"api_type": "Charm"}
    # Extract Choices$
    choices_m = re.search(r"Choices\$\s*(\S+)", ability_line)
    if choices_m:
        params["Choices$"] = choices_m.group(1)

    engine.execute_charm(params, ctx.game, ctx.controller, ctx.source, target=target, svars=svars)
