---
date: 2025-12-09T12:00:00Z
researcher: GitHub Copilot
git_commit: master
branch: master
repository: mtg-forge-gym
topic: "Triggers and Counterspells Implementation"
tags: [research, codebase, triggers, counterspells, stack]
status: complete
last_updated: 2025-12-09
last_updated_by: GitHub Copilot
---

# Research: Triggers and Counterspells Implementation

**Date**: 2025-12-09
**Researcher**: GitHub Copilot
**Repository**: mtg-forge-gym

## Research Question
How to implement Counterspells, ETB Effects, Cast Triggers, and LTB/Dies Effects in `forge-python`, referencing the existing `forge-game` (Java) implementation.

## Summary
The research identifies the necessary components to implement advanced stack interactions and triggered abilities. The Java implementation uses `SpellAbility` as a common base for stack objects and a `TriggerHandler` to manage triggers. In Python, we need to introduce a `StackObject` concept (or similar) to allow Abilities to exist on the stack alongside Cards, and implement a `TriggerHandler` or integrate trigger logic into `GameAction`.

## Detailed Findings

### 1. Counterspells & Stack Interaction

**Java Implementation (`forge-game`)**:
-   **Stack**: `MagicStack` (in `forge/game/zone/MagicStack.java`) manages the stack.
-   **Objects**: The stack contains `SpellAbility` objects (which can be Spells or Abilities).
-   **Targeting**: `SpellAbility` can target other `SpellAbility` objects on the stack.
-   **Resolution**: `SpellAbility.resolve()` is called.
-   **Countering**: A spell can remove another spell from the stack, preventing its resolution.

**Python Current State (`forge-python`)**:
-   **Stack**: `Game.stack` is a `Zone` containing `Card` objects.
-   **Resolution**: `Game.resolve_stack` checks card types (Instant/Sorcery vs Permanent) and executes effects.
-   **Missing**:
    -   Ability to target objects on the stack.
    -   `CounterSpellEffect` implementation.
    -   Handling of non-Card objects (Abilities) on the stack.

**Implementation Plan**:
-   **Targeting**: Update `TargetSpec` in `forge/game/target.py` to include `TargetSpell` (checking `game.stack`).
-   **Effect**: Create `CounterSpellEffect` in `forge/game/effect.py` that removes the target from `game.stack`.
-   **Stack**: Ensure `Game.resolve_stack` handles gaps if a card is removed from the middle (it currently pops from top, so random removal needs care).

### 2. Holding Priority

**Concept**:
After casting a spell or activating an ability, the active player retains priority (Rule 601.2i). They can choose to "hold priority" to place another object on the stack before passing.

**Java Implementation (`forge-game`)**:
-   Priority is tracked in `PhaseHandler`.
-   The game loop allows the active player to perform multiple actions.
-   `PlayerController` manages the decision to pass or hold (often via "Full Control" mode).

**Python Implementation**:
-   **No Auto-Pass**: `GameAction.cast_spell` must NOT automatically pass priority.
-   **Explicit Pass**: The `Game` or `PhaseHandler` must wait for an explicit `pass_priority` action from the player.
-   **Agent Logic**: Agents wishing to hold priority will simply send multiple `Cast` commands in a row. The `Game` will only proceed to the next player or resolution when `Pass` is received.

### 3. Triggered Abilities (ETB, Cast, LTB/Dies)

**Java Implementation (`forge-game`)**:
-   **TriggerHandler**: `forge/game/trigger/TriggerHandler.java` manages all triggers.
-   **Registration**: Triggers are registered from Cards (parsed from scripts).
-   **Execution**:
    -   `runTrigger` checks conditions.
    -   `runSingleTriggerInternal` creates a `SpellAbility` (often a `WrappedAbility`) and adds it to the stack.
    -   `WrappedAbility` wraps the trigger definition and the effect.

**Python Current State (`forge-python`)**:
-   **Triggers**: None. `GameAction.change_zone` moves cards but doesn't fire events.
-   **Card**: `Card` class has `effects` list but no distinction for *when* they happen (currently assumed to be "on resolution" for spells).

**Implementation Plan**:
-   **Card Definition**: Add fields to `Card` for `etb_effects`, `on_cast_effects`, `ltb_effects`, `dies_effects`.
-   **Trigger Logic**:
    -   Modify `GameAction.change_zone` to check for ETB/LTB/Dies conditions and fire triggers.
    -   Modify `GameAction.cast_spell` to check for Cast triggers.
-   **Stack Objects**:
    -   Need a way to put these effects on the stack.
    -   **Option A**: Create `Ability` class (inheriting from `StackObject`?).
    -   **Option B**: Use a "Token" Card to represent the ability on the stack (simpler for now).
    -   **Recommendation**: Create a lightweight `StackAbility` class that holds the `Effect` and `Source`. Update `Game.resolve_stack` to handle `StackAbility`.

## Code References

### Java (`forge-game`)
-   `forge/game/spellability/SpellAbility.java`: Base class for Spells and Abilities.
-   `forge/game/trigger/TriggerHandler.java`: Manages trigger registration and execution.
-   `forge/game/zone/MagicStack.java`: Manages the stack.

### Python (`forge-python`)
-   `forge/game/game.py`: `resolve_stack` needs update for Abilities.
-   `forge/game/game_action.py`: `change_zone` and `cast_spell` need hooks for triggers.
-   `forge/game/card.py`: Needs new fields for trigger effects.
-   `forge/game/target.py`: Needs `TargetSpell`.

## Architecture Documentation
-   **Stack Polymorphism**: The stack must support heterogeneous objects (Cards and Abilities).
-   **Trigger System**: A centralized or distributed system to intercept game events (Zone Changes, Casting) and queue effects.

## Historical Context
-   `forge-python/thoughts/shared/plans/2025-12-09-triggers-and-counters.md`: Existing plan aligns with these findings.

## Open Questions
-   Should we implement a full `TriggerHandler` now or just hardcode hooks in `GameAction`?
    -   *Answer*: Start with hooks in `GameAction` for simplicity, refactor to `TriggerHandler` if complexity grows.
