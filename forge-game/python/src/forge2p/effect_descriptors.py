"""Property-level descriptors of what a spell *does*, for the observation encoder.

Each card template currently gets its own learnable embedding keyed by ``name``
(``CardTemplateVocab``), so all knowledge of "how to use this spell" is locked to
the card's identity — Lightning Bolt and Shock ("deal damage to target") share
nothing, and timing skill learned on one cannot transfer to the other.

This module adds an **effect signature** (deals_damage, damage_amount, destroys,
buff_power, buff_toughness, bounces, exiles) that is appended to every card's
descriptor. Two differently-named cards with the same effect now share these
features, so the policy can learn off the *effect* rather than the name, and the
name embedding stops being load-bearing. This is what makes a train-on-Bolt /
eval-on-"Volt Strike" transfer test meaningful.

The table mirrors the spell effects registered in
``game_action_util._register_default_content`` — keep the two in sync. It is a
static lookup (not introspected from the effect callables, which are opaque),
keyed by lowercased card name to match the registry convention.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List

# Damage / buff magnitudes are normalized by this so features sit in ~[-1, 1].
_MAG_NORM = 10.0


@dataclass(frozen=True)
class EffectDescriptor:
    """Normalized, property-level summary of a spell's effect."""

    deals_damage: float = 0.0       # 1.0 if the spell deals damage
    damage_amount: float = 0.0      # normalized damage (raw / 10)
    destroys: float = 0.0           # 1.0 if it destroys a permanent
    buff_power: float = 0.0         # normalized power modifier (signed)
    buff_toughness: float = 0.0     # normalized toughness modifier (signed)
    bounces: float = 0.0            # 1.0 if it returns a permanent to hand
    exiles: float = 0.0             # 1.0 if it exiles a permanent

    def as_vector(self) -> List[float]:
        return [
            self.deals_damage,
            self.damage_amount,
            self.destroys,
            self.buff_power,
            self.buff_toughness,
            self.bounces,
            self.exiles,
        ]


EFFECT_DESCRIPTOR_SIZE = len(EffectDescriptor().as_vector())  # 7
_ZERO = EffectDescriptor()
_REGISTRY: Dict[str, EffectDescriptor] = {}


def register_effect_descriptor(name: str, descriptor: EffectDescriptor) -> None:
    """Register (or override) the effect signature for a card name (case-insensitive)."""
    _REGISTRY[name.lower()] = descriptor


def effect_descriptor_for(card) -> EffectDescriptor:
    name = getattr(card, "name", "") or ""
    return _REGISTRY.get(name.lower(), _ZERO)


def effect_descriptor_for_name(name: str) -> EffectDescriptor:
    return _REGISTRY.get((name or "").lower(), _ZERO)


def effect_vector_for(card) -> List[float]:
    """Effect feature vector for a card (zeros for cards with no registered effect)."""
    return effect_descriptor_for(card).as_vector()


def _dmg(amount: int) -> EffectDescriptor:
    return EffectDescriptor(deals_damage=1.0, damage_amount=amount / _MAG_NORM)


def _buff(power: int, toughness: int) -> EffectDescriptor:
    return EffectDescriptor(buff_power=power / _MAG_NORM, buff_toughness=toughness / _MAG_NORM)


# Mirrors game_action_util._register_default_content (+ the RL self-play decks).
_DEFAULTS: Dict[str, EffectDescriptor] = {
    # Direct damage
    "lightning bolt": _dmg(3),
    "volt strike": _dmg(3),       # transfer-eval twin of Lightning Bolt (same effect, new name)
    "drill shot": _dmg(3),
    "thornblast": _dmg(3),        # green-flavored 3-damage burn (L4a transfer twin)
    "frost jolt": _dmg(3),        # blue 3-damage burn (multi-flavor training)
    "sun lance": _dmg(3),         # white 3-damage burn (held-out transfer flavor)
    "searing blast": _dmg(5),     # L5 novel damage card (interpolated magnitude)
    "wild surge": _buff(2, 2),    # L5 novel buff card (interpolated magnitude)
    "shock": _dmg(2),
    "firebolt": _dmg(2),
    "burst lightning": _dmg(2),
    "fireball": _dmg(1),          # X spell; nominal base, true X is in the dynamic descriptor's cmc
    # Removal
    "murder": EffectDescriptor(destroys=1.0),
    "doom blade": EffectDescriptor(destroys=1.0),
    "swords to plowshares": EffectDescriptor(exiles=1.0),
    "unsummon": EffectDescriptor(bounces=1.0),
    # Combat pumps
    "combat trick": _buff(3, 3),
    "giant growth": _buff(3, 3),
}

for _name, _desc in _DEFAULTS.items():
    register_effect_descriptor(_name, _desc)
