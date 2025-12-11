# Basic Game State & Gym Environment Implementation Plan

## Overview

We are porting the core Magic: The Gathering game engine from the Java-based `forge-game` to a Python-based `forge-python` project. The primary goal is to create a Gymnasium environment (`ForgeEnv`) suitable for Reinforcement Learning. This plan focuses on establishing the fundamental game state structures (Game, Player, Zone, Card) and the basic Gym interface.

## Current State Analysis

- **Java Codebase**: Contains a mature, complex engine (`Game`, `Player`, `Zone`, `Card`).
- **Python Codebase**: Currently empty (`forge-python/`).
- **Requirement**: We need to replicate the hierarchical state management of the Java engine in Python to support future feature parity.

## Desired End State

A Python package `forge` containing:
1.  **Domain Models**: Classes representing `Game`, `Player`, `Zone`, and `Card` that can hold state.
2.  **Gym Environment**: A `ForgeEnv` class adhering to the Gymnasium API.
3.  **Functionality**: The environment can be initialized (`reset()`), creating a game with 2 players, default life totals, and empty zones.

### Key Discoveries (from Research)
- **Hierarchy**: `Game` -> `Player` -> `Zone` -> `Card`.
- **Zones**: Players have specific zones (Hand, Library, Graveyard, etc.) defined by `ZoneType`.
- **State**: Life is an integer on `Player`. Cards move between `Zone` objects.

## What We're NOT Doing
- Implementing the Rules Engine (Phases, Stack, Priority) yet.
- Implementing Card parsing or complex abilities.
- Implementing the UI or Network code.
- Implementing the full Magic rulebook (704.5 SBAs, etc.).

## Implementation Approach

We will build the domain models bottom-up (Card -> Zone -> Player -> Game) and then wrap them in the Gym Environment.

---

## Phase 1: Core Domain Model

### Overview
Create the fundamental Python classes to store the game state, mirroring the Java architecture.

### Changes Required:

#### 1. Project Structure
**File**: `forge-python/pyproject.toml`
**Changes**: Define project dependencies (`gymnasium`, `numpy`).

#### 2. Enums
**File**: `forge-python/src/forge/game/enums.py`
**Changes**: Define `ZoneType` enum.

```python
from enum import Enum, auto

class ZoneType(Enum):
    LIBRARY = auto()
    HAND = auto()
    GRAVEYARD = auto()
    BATTLEFIELD = auto()
    STACK = auto()
    EXILE = auto()
    COMMAND = auto()
```

#### 3. Card & Zone
**File**: `forge-python/src/forge/game/card.py`
**Changes**: Basic `Card` class with ID and Name.

**File**: `forge-python/src/forge/game/zone.py`
**Changes**: `Zone` class holding a list of Cards.

#### 4. Player
**File**: `forge-python/src/forge/game/player.py`
**Changes**: `Player` class with `life` (int) and `zones` (Dict[ZoneType, Zone]).

#### 5. Game
**File**: `forge-python/src/forge/game/game.py`
**Changes**: `Game` class holding a list of `Player`s.

### Success Criteria:

#### Automated Verification:
- [x] `pytest` passes for basic object creation and linking.
- [x] Can instantiate a `Game` with 2 `Player`s, each having correct `Zone`s.

---

## Phase 2: Gym Environment Setup

### Overview
Create the Gymnasium environment wrapper that initializes the game state.

### Changes Required:

#### 1. Environment Class
**File**: `forge-python/src/forge/gym/env.py`
**Changes**: Create `ForgeEnv` inheriting from `gymnasium.Env`.

```python
import gymnasium as gym
from forge.game.game import Game

class ForgeEnv(gym.Env):
    def __init__(self):
        self.game = None
        # Define spaces (placeholders for now)
        self.observation_space = gym.spaces.Dict({})
        self.action_space = gym.spaces.Discrete(1)

    def reset(self, seed=None, options=None):
        super().reset(seed=seed)
        self.game = Game()
        # Initialize 2 players
        # ...
        return self._get_obs(), {}

    def _get_obs(self):
        # Return simple dict of life totals
        return {}
```

### Success Criteria:

#### Automated Verification:
- [x] `gym.make('Forge-v0')` (or direct instantiation) works.
- [x] `env.reset()` returns a valid observation.

---

## Phase 3: Basic Interactions

### Overview
Implement basic state mutations to prove the system works.

### Changes Required:

#### 1. Player Actions
**File**: `forge-python/src/forge/game/player.py`
**Changes**: Add `draw_card()` and `set_life(amount)` methods.

#### 2. Environment Step
**File**: `forge-python/src/forge/gym/env.py`
**Changes**: Implement `step()` to allow a dummy action (e.g., "Pass") that triggers a state check or simple update.

### Success Criteria:

#### Automated Verification:
- [x] Test script runs a loop: Reset -> Step -> Verify Observation changes.
- [x] Player life and Hand size are observable.

---

## Testing Strategy

### Unit Tests:
- Test `Player` initialization creates all required Zones.
- Test `Zone` add/remove card operations.
- Test `Game` holds correct references to players.

### Manual Verification:
- Run a script that prints the Game State to console to verify structure matches expectations.

## References
- Research: `thoughts/shared/research/2025-12-09-basic-game-state.md`
