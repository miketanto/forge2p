---
date: 2025-12-09T12:00:00Z
researcher: GitHub Copilot
git_commit: master
branch: master
repository: mtg-forge-gym
topic: "Instant and Sorcery Implementation Research"
tags: [research, codebase, instant, sorcery, stack, phase-handler]
status: complete
last_updated: 2025-12-09
last_updated_by: GitHub Copilot
---

# Research: Instant and Sorcery Implementation

**Date**: 2025-12-09
**Researcher**: GitHub Copilot
**Repository**: mtg-forge-gym

## Research Question
What is needed to implement the Instant and Sorcery plan defined in `forge-python/thoughts/shared/plans/2025-12-09-instant-sorcery-implementation.md`?

## Summary
The implementation plan for Instants and Sorceries is well-aligned with the current state of the `forge-python` codebase and the reference architecture in `forge-game` (Java). The Python codebase currently has the basic structures (`Game`, `Zone` for Stack, `PhaseHandler`) but lacks the logic for timing restrictions, effect execution, and targeting. The Java codebase uses a more complex `SpellAbility` system on the stack, which suggests that the Python implementation might eventually need a wrapper class for stack items to handle targets and modes, rather than just placing raw `Card` objects on the stack.

## Detailed Findings

### Python Codebase (Target)

#### `forge/game/game_action.py`
-   **Current State**: `can_cast` checks for presence in hand, priority, and mana cost. It has a TODO for timing restrictions. `cast_spell` moves the card directly to `self.game.stack`.
-   **Needs**:
    -   Logic to check `PhaseHandler.current_phase` and `Game.stack` emptiness for Sorcery timing.
    -   Logic to allow Instant timing (anytime priority is held).

#### `forge/game/game.py`
-   **Current State**: Has `self.stack` initialized as a `Zone`. `resolve_stack` pops the top card and moves it to the graveyard (for Instants/Sorceries) or Battlefield (for Permanents).
-   **Needs**:
    -   Integration with an `Effect` system to actually "do something" when an Instant/Sorcery resolves.
    -   `resolve_stack` needs to execute these effects before moving the card to the graveyard.

#### `forge/game/card.py`
-   **Current State**: Basic data class.
-   **Needs**:
    -   A list of `Effect` objects to define what the card does.
    -   Metadata for targeting (e.g., `TargetSpec`).

#### `forge/game/phase_handler.py`
-   **Current State**: Manages phase transitions and priority. `pass_priority` is simplified (just switches player).
-   **Needs**:
    -   More robust priority handling to support the "stack is empty and all players pass" condition for phase changes vs "stack is not empty and all players pass" for resolution.

### Holding Priority

**Concept**:
In Magic: The Gathering (Rule 601.2i), after a player casts a spell or activates an ability, they receive priority back. This allows them to "hold priority" and cast another spell (e.g., copying the first one) before any opponent can respond.

**Java Implementation (`forge-game`)**:
-   `PhaseHandler` tracks the player with priority (`pPlayerPriority`).
-   `PlayerController` determines whether to pass priority automatically or hold it (via `FullControlFlag` or UI input).
-   The game loop waits for player input. If the player casts a spell, the loop continues with the same player having priority unless they explicitly pass.

**Python Implementation Strategy**:
-   **Default Behavior**: `GameAction.cast_spell` should **not** automatically call `pass_priority`.
-   **Agent Responsibility**: The Agent (AI or script) must explicitly call `pass_priority()` when they are finished adding objects to the stack.
-   **Implementation**:
    -   Ensure `cast_spell` only moves the card to the stack and pays costs.
    -   The `step()` function in the environment should allow multiple actions from the same agent if they retain priority.
    -   To "hold priority", the agent simply issues multiple `Cast` actions in sequence.

### Java Codebase (Reference)

#### `forge/game/zone/MagicStack.java`
-   **Description**: Manages the stack. Uses `Deque<SpellAbilityStackInstance>`.
-   **Key Insight**: The stack doesn't hold `Card` objects directly; it holds `SpellAbilityStackInstance`. This allows the stack item to track:
    -   The source card.
    -   The specific ability being used (e.g., Casting the spell vs Cycling).
    -   Targets chosen.
    -   Modes chosen.
    -   Mana paid (for X spells).

#### `forge/game/spellability/SpellAbility.java`
-   **Description**: Represents a spell or ability. Contains the logic for `resolve()`.
-   **Key Insight**: This is the equivalent of the proposed `Effect` class but much more comprehensive. It handles targeting, costs, and resolution logic.

## Architecture Documentation

### Proposed Python Architecture vs. Java Reference

| Feature | Python Plan | Java Implementation | Recommendation |
| :--- | :--- | :--- | :--- |
| **Stack Item** | `Card` | `SpellAbilityStackInstance` | Start with `Card` for simplicity, but plan to migrate to a `StackItem` wrapper to hold targets and modes. |
| **Effect Logic** | `Effect` class list on `Card` | `SpellAbility` subclasses | The `Effect` pattern is a good simplified version of `SpellAbility`. |
| **Timing** | `GameAction.can_cast` | `SpellAbility.canPlay()` | Implement timing checks in `GameAction` as planned. |
| **Targeting** | `TargetSpec` | `TargetChoices` / `TargetRestrictions` | `TargetSpec` is a good equivalent. |

## Code References

-   **Python**:
    -   `forge/game/game_action.py`: Casting logic.
    -   `forge/game/game.py`: Stack resolution loop.
    -   `forge/game/phase_handler.py`: Phase and priority management.
-   **Java**:
    -   `forge/game/zone/MagicStack.java`: Stack implementation.
    -   `forge/game/phase/PhaseHandler.java`: Phase management.

## Historical Context
The Java codebase has evolved to handle complex interactions (Split Second, multiple targets, modes). The Python codebase is in early stages. The plan to implement "Basic Effect System" (Phase 2) is a crucial step to bridge the gap between "moving cards around" and "playing the game".

## Open Questions
-   **Stack Item Wrapper**: Should we introduce a `StackItem` class now to avoid refactoring later when we add targeting?
    -   *Research Suggestion*: Yes, if we implement targeting (Phase 3), we need to store the chosen targets *somewhere* while the spell is on the stack. Storing them on the `Card` object itself is risky if the card changes zones or is cast again. A `StackItem` or `SpellInstance` wrapper is cleaner.

