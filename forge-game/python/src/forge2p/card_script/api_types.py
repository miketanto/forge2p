"""ApiType enum — the ~20 most common Forge ability effect types."""

from __future__ import annotations

from enum import Enum


class ApiType(Enum):
    """Effect types used by Forge card scripts (SP$, AB$, DB$ abilities)."""

    # Damage
    DealDamage = "DealDamage"
    DamageAll = "DamageAll"

    # Pump (power/toughness modification)
    Pump = "Pump"
    PumpAll = "PumpAll"

    # Life manipulation
    GainLife = "GainLife"
    LoseLife = "LoseLife"

    # Card manipulation
    Draw = "Draw"
    Mill = "Mill"
    Discard = "Discard"

    # Destruction
    Destroy = "Destroy"
    DestroyAll = "DestroyAll"

    # Sacrifice
    Sacrifice = "Sacrifice"

    # Counterspell
    Counter = "Counter"

    # Mana production
    Mana = "Mana"

    # Zone movement
    ChangeZone = "ChangeZone"
    ChangeZoneAll = "ChangeZoneAll"

    # Counter manipulation
    PutCounter = "PutCounter"
    RemoveCounter = "RemoveCounter"

    # Token creation
    Token = "Token"

    # Library manipulation
    Scry = "Scry"

    # Modal spells
    Charm = "Charm"

    # Choice APIs
    ChooseType = "ChooseType"
    ChooseColor = "ChooseColor"
    ChooseCard = "ChooseCard"
    ChoosePlayer = "ChoosePlayer"

    # Conditional / branching
    Branch = "Branch"
    GenericChoice = "GenericChoice"

    # Library search
    Dig = "Dig"
    DigUntil = "DigUntil"
    Surveil = "Surveil"

    # Play from non-hand zone
    Play = "Play"

    # Peek and reveal
    PeekAndReveal = "PeekAndReveal"
    TwoPiles = "TwoPiles"
