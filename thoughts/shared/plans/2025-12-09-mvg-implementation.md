# Minimum Viable Game (MVG) Implementation Plan

## Overview

We are building a Python-based Magic: The Gathering game engine for Reinforcement Learning (`mtg-forge-gym`). This plan focuses on establishing the core game loop, turn structure, and basic card mechanics, referencing the recent research on `PhaseHandler`, `GameAction`, and `Combat`.

## Current State Analysis

-   **Existing**: Basic `Game`, `Player`, `Zone`, and `Card` classes exist.
-   **Missing**:
    -   Turn structure (Phases/Steps).
    -   Game loop (Priority passing).
    -   Rich card attributes (Power/Toughness, Mana Cost, Types).
    -   Rules enforcement (State-Based Actions).
    -   Combat logic.

## Desired End State

A playable "Goldfish" game where:
1.  The game cycles through standard MTG phases (Untap, Upkeep, Draw, Main, Combat, End).
2.  Turn-based actions occur (Untap step untaps, Draw step draws).
3.  Cards have basic stats (P/T, Cost) and can be cast (moved to stack/battlefield).
4.  Basic State-Based Actions are checked (e.g., 0 toughness dies).

### Key Discoveries (from Research)
-   **PhaseHandler**: The Java `PhaseHandler` manages the state machine of phases and executes `onPhaseBegin` actions.
-   **GameAction**: Handles `checkStateEffects` (SBAs) and `changeZone`.
-   **CardFactory**: Separates static card data (`IPaperCard`) from game entities (`Card`).

## Implementation Approach

We will implement this in phases, starting with the temporal structure (Time), then the physical rules (Physics), and finally the specific mechanics (Combat/Spells).

---

## Phase 1: Turn Structure & Phase Handler

### Overview
Implement the `PhaseHandler` to manage the sequence of phases and steps. This will drive the game loop.

### Changes Required:

#### 1. Define Phase Enums
**File**: `forge-python/src/forge/game/enums.py`
**Changes**: Add `PhaseType` enum.

```python
class PhaseType(str, Enum):
    UNTAP = "Untap"
    UPKEEP = "Upkeep"
    DRAW = "Draw"
    MAIN1 = "Main1"
    COMBAT_BEGIN = "Combat_Begin"
    COMBAT_DECLARE_ATTACKERS = "Combat_Declare_Attackers"
    COMBAT_DECLARE_BLOCKERS = "Combat_Declare_Blockers"
    COMBAT_DAMAGE = "Combat_Damage"
    COMBAT_END = "Combat_End"
    MAIN2 = "Main2"
    END_OF_TURN = "End_Of_Turn"
    CLEANUP = "Cleanup"
```

#### 2. Create PhaseHandler
**File**: `forge-python/src/forge/game/phase_handler.py`
**Changes**: Create class to manage current phase, active player, and transitions.

```python
class PhaseHandler:
    def __init__(self, game):
        self.game = game
        self.current_phase = PhaseType.UNTAP
        self.turn_count = 1
        self.active_player_index = 0

    def next_phase(self):
        # Logic to advance to next phase
        # Logic to handle turn rollover (Cleanup -> Untap of next player)
        pass
        
    def perform_turn_based_actions(self):
        # Untap step: Untap all
        # Draw step: Active player draws
        pass
```

#### 3. Integrate with Game
**File**: `forge-python/src/forge/game/game.py`
**Changes**: Add `PhaseHandler` to `Game`. Add `run_turn()` or `next_step()` method.

### Success Criteria:
-   [x] `PhaseHandler` correctly cycles through all phases.
-   [x] Turn count increments after Cleanup.
-   [x] Active player switches after Cleanup.
-   [x] Turn-based actions (Draw card) happen automatically at the start of the Draw step.

---

## Phase 2: Enhanced Card Model & Factory

### Overview
Upgrade `Card` to support MTG attributes and create a simple factory to instantiate them.

### Changes Required:

#### 1. Update Card Class
**File**: `forge-python/src/forge/game/card.py`
**Changes**: Add fields for `mana_cost`, `types` (Creature, Land, etc.), `power`, `toughness`, `oracle_text`.

#### 2. Create CardFactory
**File**: `forge-python/src/forge/game/card_factory.py`
**Changes**: Create a simple factory that can load card definitions (maybe from a simple dict or JSON for now) and return `Card` objects.

```python
class CardFactory:
    @staticmethod
    def create_card(name: str, owner: Player) -> Card:
        # Look up card data by name
        # Create Card instance
        # Assign owner
        return card
```

### Success Criteria:
-   [x] Can create a "Grizzly Bears" card with 2/2 stats and "2G" cost.
-   [x] Can create a "Forest" card with "Land" type.

---

## Phase 3: Game Action & State-Based Actions (SBAs)

### Overview
Implement the "Physics Engine" of the game to handle zone changes and rule enforcement.

### Changes Required:

#### 1. Create GameAction
**File**: `forge-python/src/forge/game/game_action.py`
**Changes**:
-   `change_zone(card, source_zone, dest_zone)`: Handles moving cards.
-   `check_state_effects()`: Checks for 0 toughness, lethal damage, etc.

#### 2. Integrate SBA Check
**File**: `forge-python/src/forge/game/game.py`
**Changes**: Call `check_state_effects()` before priority passes (or at end of phases for now).

### Success Criteria:
-   [x] A creature with 0 toughness is moved to Graveyard automatically.
-   [x] `change_zone` correctly updates both source and destination zones.

---

## Phase 4: Basic Combat

### Overview
Implement the Combat Phase logic.

### Changes Required:

#### 1. Create Combat Class
**File**: `forge-python/src/forge/game/combat.py`
**Changes**: Track attackers and blockers.

#### 2. Update PhaseHandler for Combat
**File**: `forge-python/src/forge/game/phase_handler.py`
**Changes**:
-   In `COMBAT_DECLARE_ATTACKERS`: Allow active player to choose attackers.
-   In `COMBAT_DECLARE_BLOCKERS`: Allow defending player to choose blockers.
-   In `COMBAT_DAMAGE`: Calculate and apply damage.

### Success Criteria:
-   [x] Can declare an attack.
-   [x] Can declare a block.
-   [x] Damage is dealt to player life or creature toughness.

---

## Testing Strategy

### Unit Tests
-   Test `PhaseHandler` transitions (Untap -> Upkeep -> ...).
-   Test `Card` attribute initialization.
-   Test `GameAction` SBA checks (e.g., create 0/0 creature, assert it goes to graveyard).

### Integration Tests
-   **Goldfish Game**: Run a game with 1 player, passing through turns, drawing cards, playing lands (scripted), and verifying game state updates.

