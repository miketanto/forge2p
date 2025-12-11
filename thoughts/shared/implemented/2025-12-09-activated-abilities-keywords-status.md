---
date: 2025-12-09T13:00:00Z
author: GitHub Copilot
plan: thoughts/shared/plans/2025-12-09-activated-abilities-keywords.md
status: complete
---

# Implementation Status: Activated Abilities, Keywords, and Mana Leak

## Completed Features

### 1. Activated Abilities
-   **`ActivatedAbility` Class**: Created in `forge/game/ability.py`. Supports mana cost, tap cost, sacrifice cost, and sorcery speed timing.
-   **`Card` Update**: Added `activated_abilities` list to `Card` in `forge/game/card.py`.
-   **`GameAction` Update**: Added `activate_ability` method in `forge/game/game_action.py` handling priority, timing, costs, and stacking.
-   **Verification**:
    -   Unit tests: `tests/test_activated_abilities.py` (All passed).
    -   Manual script: `scripts/verify_activated_abilities.py` (Passed).

### 2. Creature Keywords & Combat
-   **Keywords**: Added `keywords` set to `Card`.
-   **Combat Logic**:
    -   **Flying/Reach**: Implemented in `Combat.can_block` (`forge/game/combat.py`).
    -   **Vigilance**: Implemented in `GameAction.declare_attacker` (`forge/game/game_action.py`).
    -   **Deathtouch**: Implemented in `PhaseHandler.resolve_combat_damage` (`forge/game/phase_handler.py`).
    -   **Indestructible**: Implemented in `GameAction.check_state_effects` (`forge/game/game_action.py`).
-   **Verification**:
    -   Unit tests: `tests/test_keywords.py` (All passed).
    -   Manual script: `scripts/verify_keywords.py` (Passed).

### 3. Mana Leak (Unless Cost)
-   **`Ability` Update**: Added `unless_cost` to `Ability` and `ActivatedAbility`.
-   **Resolution Logic**: Updated `Ability.resolve` in `forge/game/ability.py` (and `StackObject` logic in `forge/game/stack.py` where resolution is triggered/checked) to handle "unless cost".
    -   Currently implements a simple "pay if able" logic for the opponent (gym environment assumption).
-   **Verification**:
    -   Unit tests: `tests/test_mana_leak.py` (All passed).

## Next Steps
-   Expand keyword support as needed (Trample, First Strike, etc.).
-   Improve "Unless Cost" interaction model for Gym (allow agent decision).
-   Integrate these features into the main Gym environment observation/action space.
