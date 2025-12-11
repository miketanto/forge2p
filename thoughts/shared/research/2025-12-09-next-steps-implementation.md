---
date: 2025-12-09T12:00:00Z
researcher: GitHub Copilot
git_commit: unknown
branch: master
repository: mtg-forge-gym
topic: "Next Steps Implementation Research"
tags: [research, codebase, stack, combat, mana]
status: complete
last_updated: 2025-12-09
last_updated_by: GitHub Copilot
---

# Research: Next Steps Implementation

**Date**: 2025-12-09
**Researcher**: GitHub Copilot
**Repository**: mtg-forge-gym

## Research Question
Research the appropriate files and current implementation state to start developing the "Next Steps" defined in `2025-12-09-mvg-status.md`: The Stack & Spell Casting, Advanced Combat, and Mana System.

## Summary
The codebase has the foundational structures (Zones, Phases, basic Combat) but lacks the specific logic for the Stack, complex combat damage assignment, and a Mana system. The `ZoneType.STACK` exists, and `Combat` supports multiple blockers structurally, but the logic to utilize them is missing.

## Detailed Findings

### 1. The Stack & Spell Casting
-   **Current State**:
    -   `ZoneType.STACK` is defined in `forge/game/enums.py`.
    -   `Player` initializes a `STACK` zone in `forge/game/player.py`.
    -   `GameAction` (`forge/game/game_action.py`) has generic `change_zone` but no specific casting logic.
-   **Missing Components**:
    -   **Stack Management**: No class or logic to manage the stack (push/pop/resolve).
    -   **Casting Logic**: No `cast_spell` method to handle costs, targets, and moving to stack.
    -   **Priority**: No priority system in `PhaseHandler` to allow responses.

### 2. Advanced Combat
-   **Current State**:
    -   `Combat` (`forge/game/combat.py`) stores blockers as `Dict[Card, List[Card]]`, which *structurally* supports multiple blockers per attacker.
    -   `declare_blocker` appends to this list.
-   **Missing Components**:
    -   **Damage Assignment Order**: No mechanism for the attacker to order the blockers.
    -   **Complex Damage Resolution**: `Game` or `Combat` likely lacks the logic to distribute damage among multiple blockers based on this order.

### 3. Mana System
-   **Current State**:
    -   `Card` (`forge/game/card.py`) has a `mana_cost` string attribute.
-   **Missing Components**:
    -   **Mana Pool**: `Player` (`forge/game/player.py`) has no mana pool.
    -   **Tapping**: `Card` has no `tapped` state or `is_tapped` attribute.
    -   **Mana Generation**: No logic to tap lands for mana.
    -   **Mana Payment**: No logic to verify and pay mana costs during casting.

## Code References
-   `forge/game/enums.py`: `ZoneType.STACK` definition.
-   `forge/game/player.py`: `Player` class, `zones` initialization.
-   `forge/game/combat.py`: `Combat` class, `blockers` dictionary structure.
-   `forge/game/card.py`: `Card` class, `mana_cost` attribute.

## Architecture Documentation
The system uses a centralized `Game` object that holds `Players`, `PhaseHandler`, `GameAction`, and `Combat`. State changes are driven by `GameAction`. The `PhaseHandler` drives the turn sequence.

## Open Questions
-   Should the Stack be a global zone or managed per game instance explicitly? (Likely global/game-level).
-   How should "tapped" state be implemented? A boolean on `Card` or a separate `CardState` object to handle timestamps and other volatile state?
