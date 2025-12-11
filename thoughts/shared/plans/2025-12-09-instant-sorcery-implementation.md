# Instant & Sorcery Implementation Plan

## Overview
This plan outlines the implementation of functional Instant and Sorcery spells. Currently, the engine supports casting them and moving them to the graveyard upon resolution, but they have no effects and lack proper timing restrictions (e.g., Sorceries can be cast anytime priority is held).

## Current State Analysis
-   **Casting**: `cast_spell` exists but doesn't check card type for timing (Sorcery vs Instant).
-   **Resolution**: `resolve_stack` moves Instants/Sorceries to Graveyard but does nothing else.
-   **Effects**: No system exists to define what a spell *does* (e.g., "Deal 3 damage").
-   **Targeting**: No system exists to select targets for spells.

## Desired End State
-   **Timing**: Sorceries can only be cast during the active player's Main Phase when the stack is empty. Instants can be cast anytime the player has priority.
-   **Effects**: Spells execute defined effects upon resolution (e.g., modifying life, power/toughness).
-   **Targeting**: Spells can require targets, and these targets are validated at casting and resolution.

## Implementation Approach

We will tackle this in three phases.

## Phase 1: Timing Restrictions

### Overview
Enforce the rules for when different card types can be cast.

### Changes Required:

#### 1. Timing Logic
**File**: `forge/game/game_action.py`
**Changes**: Update `can_cast` to check:
-   **Sorcery/Creature/Artifact/Enchantment/Land**:
    -   Active Player has priority.
    -   Stack is empty.
    -   Phase is Main Phase (1 or 2).
-   **Instant**:
    -   Player has priority.

### Success Criteria:
-   [x] Unit test: Cannot cast Sorcery during opponent's turn.
-   [x] Unit test: Cannot cast Sorcery when stack is not empty.
-   [x] Unit test: Can cast Instant in response to another spell.

---

## Phase 2: Basic Effect System

### Overview
Create a system to define and execute simple effects. We will start with untargeted effects or simple self-contained effects.

### Changes Required:

#### 1. Effect Definition
**File**: `forge/game/effect.py` (New File)
**Changes**: Create an `Effect` base class and subclasses (e.g., `DrawCardEffect`, `AddManaEffect`).
-   `Effect.resolve(game, source)`

#### 2. Card Integration
**File**: `forge/game/card.py`
**Changes**: Add `effects: List[Effect]` to `Card`.

#### 3. Resolution Update
**File**: `forge/game/game.py`
**Changes**: Update `resolve_stack` to execute `card.effects` when resolving Instants/Sorceries.

### Success Criteria:
-   [x] Unit test: Resolving a "Draw 2 cards" spell actually draws 2 cards.

---

## Phase 3: Targeting System

### Overview
Implement target selection and validation for spells.

### Changes Required:

#### 1. Target Definition
**File**: `forge/game/target.py` (New File)
**Changes**: Define `TargetSpec` (e.g., "Target Creature", "Target Player").

#### 2. Casting Update
**File**: `forge/game/game_action.py`
**Changes**: Update `cast_spell` to accept `targets`.
-   Validate targets against `TargetSpec`.

#### 3. Resolution Update
**File**: `forge/game/game.py`
**Changes**: Update `resolve_stack` to check if targets are still legal. Pass targets to `Effect.resolve`.

### Success Criteria:
-   [x] Unit test: Casting "Giant Growth" (+3/+3) on a creature works.
-   [x] Unit test: Casting "Lightning Bolt" (3 damage) on a player works.
-   [x] Unit test: Spell fizzles if target becomes illegal.

## Verification Plan
-   [x] Create `verify_spells.py` to simulate a game where players cast Instants and Sorceries with targets.
