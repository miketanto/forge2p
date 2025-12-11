# Next Steps Implementation Plan: Mana, Stack, and Advanced Combat

## Overview

This plan outlines the implementation of the core Magic: The Gathering mechanics that are currently missing or incomplete: the Mana System, the Stack (including spell casting), and Advanced Combat rules. These are essential for a functional game engine.

## Current State Analysis

-   **Mana**: `Card` has a `mana_cost` string, but there is no `ManaPool`, no concept of "tapped" cards, and no way to generate or spend mana.
-   **Stack**: `ZoneType.STACK` exists, but there is no logic for casting spells, responding to them, or resolving them.
-   **Combat**: Basic attacker/blocker declaration exists, but damage assignment for multiple blockers is simplified (first blocker only), and there is no damage assignment order.

## Desired End State

-   **Mana**: Players have a mana pool. Lands can be tapped for mana. Spells require mana payment.
-   **Stack**: Spells go to the stack when cast. They resolve LIFO.
-   **Combat**: Attackers can be blocked by multiple creatures. Damage is assigned according to an order chosen by the attacker.

### Key Discoveries:
-   `forge/game/card.py` lacks `tapped` state.
-   `forge/game/player.py` lacks `mana_pool`.
-   `forge/game/phase_handler.py` has a simplified `resolve_combat_damage`.

## What We're NOT Doing

-   **Complex Card Types**: We are focusing on basic implementation (Creatures, Lands, maybe Sorceries/Instants). Planeswalkers, Battles, etc., are out of scope.
-   **Full Priority System**: We will implement a simplified priority system sufficient for the stack to function, but not a full UI-driven priority hold system yet.
-   **Continuous Effects**: Static abilities and continuous effects (layers) are out of scope for this plan.

## Implementation Approach

We will tackle this in three phases, building from the bottom up (Mana -> Stack -> Combat).

## Phase 1: Mana System & Card State

### Overview
Implement the foundational state for cards (tapped/untapped) and the player's mana pool.

### Changes Required:

#### 1. Card State
**File**: `forge/game/card.py`
**Changes**: Add `tapped` boolean and methods to manipulate it.

```python
class Card:
    def __init__(self, ...):
        # ... existing init ...
        self.is_tapped = False

    def tap(self):
        self.is_tapped = True

    def untap(self):
        self.is_tapped = False
```

#### 2. Mana Pool
**File**: `forge/game/player.py`
**Changes**: Add `mana_pool` dictionary and methods to add/spend mana.

```python
class Player:
    def __init__(self, ...):
        # ... existing init ...
        self.mana_pool = {"W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0}

    def add_mana(self, color: str, amount: int):
        # ... implementation ...

    def can_pay_mana(self, cost: str) -> bool:
        # ... implementation to check if cost can be paid ...

    def pay_mana(self, cost: str) -> bool:
        # ... implementation to parse cost and deduct from pool ...
```

#### 3. Game Actions
**File**: `forge/game/game_action.py`
**Changes**: Add `tap_card` and `play_land` actions.

### Success Criteria:

#### Automated Verification:
-   [x] Unit tests for `Card.tap()` and `Card.untap()`.
-   [x] Unit tests for `Player.add_mana()` and `Player.pay_mana()`.
-   [x] `pay_mana` correctly handles generic costs.

#### Manual Verification:
-   [x] Verify a player can tap a land (via script) and see mana increase.

---

## Phase 2: The Stack & Spell Casting

### Overview
Implement the logic for casting spells, putting them on the stack, and resolving them.

### Changes Required:

#### 1. Casting Logic
**File**: `forge/game/game_action.py`
**Changes**: Add `can_cast` and `cast_spell` methods.
-   `can_cast(card)`:
    -   Check if card is in Hand.
    -   Check if player has priority.
    -   Check `player.can_pay_mana(card.mana_cost)`.
-   `cast_spell(card)`:
    -   Verify `can_cast`.
    -   Pay mana.
    -   Move card from Hand to Stack.

#### 2. Stack Resolution
**File**: `forge/game/game.py` or `forge/game/phase_handler.py`
**Changes**: Add logic to resolve the top object of the stack.
-   If it's a permanent spell, move to Battlefield.
-   If it's an instant/sorcery, perform effect (placeholder) and move to Graveyard.

#### 3. Priority System
**File**: `forge/game/phase_handler.py`
**Changes**: Add `priority_player` tracking.
-   Initialize `priority_player` to active player at start of phase.
-   Implement `pass_priority()`: passes to next player.
-   Ensure `can_cast` checks `game.phase_handler.priority_player == player`.

### Success Criteria:

#### Automated Verification:
-   [x] Unit test: Casting a spell reduces mana pool and moves card to Stack.
-   [x] Unit test: Resolving a permanent spell moves it to Battlefield.
-   [x] Unit test: Player cannot cast spell if they don't have priority.
-   [x] Unit test: Priority passes correctly between players.

#### Manual Verification:
-   [x] Script simulation of casting a creature.

---

## Phase 3: Advanced Combat

### Overview
Enhance combat to support multiple blockers and damage assignment order.

### Changes Required:

#### 1. Damage Assignment Order
**File**: `forge/game/combat.py`
**Changes**: Add `damage_assignment_order` to track the order of blockers for each attacker.

```python
class Combat:
    def __init__(self):
        # ... existing ...
        self.damage_assignment_order: Dict[Card, List[Card]] = {} # Attacker -> Ordered Blockers

    def order_blockers(self, attacker: Card, blockers: List[Card]):
        # ... implementation ...
```

#### 2. Complex Damage Resolution
**File**: `forge/game/phase_handler.py`
**Changes**: Update `resolve_combat_damage` to distribute damage.
-   Iterate through ordered blockers.
-   Assign lethal damage to first, then remainder to next, etc.

### Success Criteria:

#### Automated Verification:
-   [x] Unit test: Attacker blocked by two creatures kills the first and damages the second (if power sufficient).
-   [x] Unit test: Attacker blocked by two creatures fails to kill second if power insufficient.

#### Manual Verification:
-   [x] Verify combat scenario with double block.

---

## Testing Strategy

### Unit Tests:
-   `test_mana.py`: Test mana pool operations and cost parsing.
-   `test_stack.py`: Test casting and resolution flow.
-   `test_combat_complex.py`: Test multi-blocker scenarios.

### Integration Tests:
-   Simulate a turn: Untap -> Draw -> Play Land -> Tap for Mana -> Cast Creature -> Resolve -> Combat.
-   Verify turn passing: Ensure Player 2 becomes active and draws a card at the start of their turn.

## References

-   Research: `forge-python/thoughts/shared/research/2025-12-09-next-steps-implementation.md`
