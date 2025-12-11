# Activated Abilities, Keywords, and Mana Leak Implementation Plan

## Overview

This plan outlines the implementation of Activated Abilities, Creature Keywords (Flying, Vigilance, Deathtouch, Indestructible), and Mana Leak-style effects. These features are essential for supporting a wider range of Magic: The Gathering mechanics and card interactions.

## Current State Analysis

-   **Abilities**: The `Ability` class exists but is primarily used for triggered abilities. There is no structure for activated abilities with costs and timing restrictions.
-   **Keywords**: The `Card` class lacks a `keywords` field. Combat logic (`Combat`, `PhaseHandler`) does not account for keywords like Flying or Vigilance.
-   **Mana Leak**: There is no mechanism for "unless cost" effects during resolution.
-   **Java Reference**: The Java codebase uses `AbilityActivated` (extending `SpellAbility`), `Keyword` enums, and `UnlessCost` parameters. We will adapt these patterns to Python.

## Desired End State

-   **Activated Abilities**: Players can activate abilities of permanents by paying costs (Mana, Tap, Sacrifice).
-   **Keywords**: Cards can have keywords that affect combat (Flying, Reach, Vigilance, Deathtouch) and state-based actions (Indestructible).
-   **Mana Leak**: Spells/Abilities can have an "UnlessCost" parameter that allows the opponent to pay mana to prevent the effect.

### Key Discoveries:
-   **Java Pattern**: Java uses `SpellAbility` as a base for both. We might stick to `Ability` and `ActivatedAbility` for now to avoid a massive refactor, but keep them compatible.
-   **UnlessCost**: Java handles this in `AbilityUtils` before resolution. We should implement a similar check in our `Ability.resolve` or a wrapper.

## What We're NOT Doing

-   Implementing ALL keywords. Only the specified ones (Flying, Reach, Vigilance, Deathtouch, Indestructible).
-   Implementing complex cost payments (e.g., convoke, delve) beyond Mana, Tap, and Sacrifice.
-   Implementing a full UI for asking players to pay costs (we will assume "pay if able" or simple logic for now, or add a basic hook).

## Implementation Approach

1.  **Activated Abilities**: Create `ActivatedAbility` class and update `GameAction` to handle activation.
2.  **Keywords**: Add `keywords` to `Card` and update `Combat`/`PhaseHandler` to respect them.
3.  **Mana Leak**: Add `unless_cost` support to `Ability` resolution.

## Phase 1: Activated Abilities

### Overview
Implement the structure for activated abilities and the logic to activate them.

### Changes Required:

#### 1. `forge/game/ability.py`
**File**: `forge/game/ability.py`
**Changes**: Create `ActivatedAbility` class.

```python
class ActivatedAbility(Ability):
    def __init__(self, source, effects, cost: str, tap_cost: bool = False, sacrifice_cost: bool = False, sorcery_speed: bool = False):
        super().__init__(source, effects)
        self.mana_cost = cost
        self.tap_cost = tap_cost
        self.sacrifice_cost = sacrifice_cost
        self.sorcery_speed = sorcery_speed
```

#### 2. `forge/game/card.py`
**File**: `forge/game/card.py`
**Changes**: Add `activated_abilities` list to `Card`.

#### 3. `forge/game/game_action.py`
**File**: `forge/game/game_action.py`
**Changes**: Add `activate_ability` method.
-   Check priority.
-   Check timing (sorcery vs instant).
-   Check costs (mana, tap, sacrifice).
-   Pay costs.
-   Push to stack.

### Success Criteria:

#### Automated Verification:
-   [x] Unit tests pass for activating an ability (mana payment, tapping, stacking).
-   [x] Unit tests pass for timing restrictions (sorcery speed).
-   [x] Unit tests pass for insufficient costs.

#### Manual Verification:
-   [x] Verify via script that a creature can activate an ability.

---

## Phase 2: Creature Keywords & Combat

### Overview
Add keyword support and update combat logic.

### Changes Required:

#### 1. `forge/game/card.py`
**File**: `forge/game/card.py`
**Changes**: Add `keywords: Set[str]` to `Card`.

#### 2. `forge/game/combat.py`
**File**: `forge/game/combat.py`
**Changes**: Update `declare_blocker` to check for Flying/Reach.
-   `can_block(attacker, blocker)` helper.

#### 3. `forge/game/game_action.py`
**File**: `forge/game/game_action.py`
**Changes**: Update `declare_attackers` (if it exists, or where attacking happens) to check Vigilance (don't tap).

#### 4. `forge/game/phase_handler.py`
**File**: `forge/game/phase_handler.py`
**Changes**:
-   Update `resolve_combat_damage` for Deathtouch (1 damage is lethal).
-   Update SBA checks (if any) for Indestructible.

### Success Criteria:

#### Automated Verification:
-   [x] Test Flying: Flyer cannot be blocked by non-flyer/non-reach.
-   [x] Test Reach: Reach can block Flyer.
-   [x] Test Vigilance: Attacker does not tap.
-   [x] Test Deathtouch: 1 damage kills high toughness creature.
-   [x] Test Indestructible: Lethal damage does not destroy.

---

## Phase 3: Mana Leak (Unless Cost)

### Overview
Implement "Counter unless pay X" logic.

### Changes Required:

#### 1. `forge/game/ability.py`
**File**: `forge/game/ability.py`
**Changes**: Add `unless_cost` parameter to `Ability`. Update `resolve` to handle it.

```python
    def resolve(self, game):
        if self.unless_cost:
             # Logic to ask player to pay
             pass
        # ... existing resolution
```

#### 2. `forge/game/player.py`
**File**: `forge/game/player.py`
**Changes**: Ensure `pay_mana` can be called during resolution.

### Success Criteria:

#### Automated Verification:
-   [x] Test Mana Leak: Spell is countered if cost not paid.
-   [x] Test Mana Leak: Spell resolves if cost is paid.

---

## Testing Strategy

### Unit Tests:
-   Create `tests/test_activated_abilities.py`
-   Create `tests/test_keywords.py`
-   Create `tests/test_mana_leak.py`

### Manual Testing Steps:
1.  Run `scripts/verify_activated_abilities.py` (to be created).
2.  Run `scripts/verify_keywords.py` (to be created).

## References
-   `thoughts/shared/research/2025-12-09-activated-abilities-keywords.md`
