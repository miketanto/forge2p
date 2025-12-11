# Triggers, Counters, and Priority Implementation Plan

## Overview
This plan covers the implementation of advanced spell interactions, triggered abilities, and the priority system required to support them (including holding priority).

## Goals
- Implement explicit Priority management (Holding Priority).
- Implement `StackObject` abstraction for Spells and Abilities.
- Implement Counterspells (interacting with the Stack).
- Implement Triggered Abilities (ETB, Cast, LTB/Dies).

## Phase 1: Priority System & Stack Objects

### Overview
Establish the foundation for complex stack interactions by formalizing Stack Objects and implementing explicit priority passing.

### Changes Required:
1.  **Stack Object Abstraction**:
    -   Create `StackObject` (or `StackItem`) class in `forge/game/stack.py` (or `game.py`).
    -   `StackObject` wraps a `Card` (for spells) or an `Ability` (for triggers).
    -   Update `Game.stack` to hold `StackObject`s instead of `Card`s.
    -   Update `Game.resolve_stack` to handle `StackObject`s.
2.  **Priority Management**:
    -   Update `PhaseHandler` to track `priority_passed_count`.
    -   Implement `pass_priority()` action.
    -   Update `GameAction.cast_spell` to **NOT** automatically pass priority.
    -   Update `Game.next_step` (or equivalent) to only proceed when all players pass priority in succession.

### Success Criteria:
- [x] Unit test: Player can cast a spell and "hold priority" to cast another instant before the first resolves.
- [x] Unit test: Stack resolves one item at a time, giving players priority in between.
- [x] Unit test: Phase only changes when stack is empty and all players pass.

## Phase 2: Counterspells

### Overview
Allow spells to target other spells on the stack and remove them.

### Changes Required:
1.  **Targeting Update**:
    -   Update `TargetSpec` to support targeting `StackObject`s (`TargetSpell`).
2.  **Counter Effect**:
    -   Create `CounterSpellEffect` in `forge/game/effect.py`.
    -   `resolve`: Remove the target `StackObject` from `game.stack`.
3.  **Stack Management**:
    -   Ensure removing an object from the middle of the stack works correctly.

### Success Criteria:
- [x] Unit test: Cast "Counterspell" targeting a "Lightning Bolt". Bolt is removed and does not resolve.
- [x] Unit test: Counterspell fizzles if target is already gone.

## Phase 3: Triggered Abilities Architecture

### Overview
Create the infrastructure for triggered abilities to be placed on the stack.

### Changes Required:
1.  **Ability Class**:
    -   Create `Ability` class (inheriting from or wrapping `Effect` + Source).
    -   Ensure `Ability` can be wrapped in `StackObject`.
2.  **Card Definition**:
    -   Add `etb_effects`, `on_cast_effects`, `ltb_effects`, `dies_effects` to `Card`.
3.  **Trigger Hooks**:
    -   Update `GameAction.change_zone` to detect zone changes and queue triggers.
    -   Update `GameAction.cast_spell` to detect cast triggers.

### Success Criteria:
- [x] Unit test: `Ability` objects can be placed on the stack and resolved.

## Phase 4: Specific Triggers (ETB, Cast, Dies)

### Overview
Implement the specific logic for common trigger types.

### Changes Required:
1.  **ETB Triggers**:
    -   In `change_zone` (to Battlefield), create `StackObject` for `etb_effects` and add to stack.
2.  **Cast Triggers**:
    -   In `cast_spell`, create `StackObject` for `on_cast_effects` and add to stack *above* the spell.
3.  **Dies/LTB Triggers**:
    -   In `change_zone` (from Battlefield), create `StackObject` for effects.

### Success Criteria:
- [x] Unit test: "Flametongue Kavu" (ETB damage).
- [x] Unit test: "Ulamog's Crusher" (Cast trigger).
- [x] Unit test: "Thragtusk" (LTB token).
