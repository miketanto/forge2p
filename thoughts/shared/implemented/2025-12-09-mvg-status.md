# MVG Implementation Status - December 9, 2025

## Overview
This document summarizes the implementation of the Minimum Viable Game (MVG) engine for `mtg-forge-gym`. The initial goal was to establish the core game loop, turn structure, and basic physical rules of Magic: The Gathering.

## Implemented Features

### 1. Turn Structure & Phase Handler
-   **PhaseHandler**: Manages the state machine of MTG phases and steps.
-   **Cycle**: Correctly cycles through `Untap`, `Upkeep`, `Draw`, `Main1`, `Combat` (Begin, Attackers, Blockers, Damage, End), `Main2`, `End`, `Cleanup`.
-   **Turn Rollover**: Handles turn count increment and active player switching.
-   **Turn-Based Actions**:
    -   **Draw Step**: Active player automatically draws a card.
    -   **Cleanup Step**: Damage is removed from all permanents.

### 2. Card Model & Factory
-   **Card Class**: Enhanced with MTG attributes:
    -   `mana_cost`, `types` (Set[str]), `power`, `toughness`, `damage`, `oracle_text`, `owner`.
-   **CardFactory**: A static factory to create `Card` instances from defined templates.
    -   Currently supports: "Grizzly Bears" and "Forest".
    -   Ensures unique IDs for every card instance.

### 3. Game Actions & State-Based Actions (SBAs)
-   **GameAction**: Handles physical changes in the game state.
    -   `change_zone(card, source, dest)`: Moves cards between zones (e.g., Hand -> Battlefield).
-   **State-Based Actions (SBAs)**:
    -   `check_state_effects()`: Checks for and resolves game state issues.
    -   **Lethal Damage**: Creatures with `toughness <= 0` or `damage >= toughness` are automatically moved to the Graveyard.

### 4. Basic Combat
-   **Combat Class**: Manages the state of the combat phase.
    -   `declare_attacker(creature)`: Registers an attacking creature.
    -   `declare_blocker(blocker, attacker)`: Registers a blocking creature for a specific attacker.
-   **Damage Calculation**:
    -   **Unblocked**: Damage dealt to defending player's life.
    -   **Blocked**: Damage dealt between attacker and blocker (simultaneous).
-   **Integration**: Combat damage is resolved automatically during the `COMBAT_DAMAGE` phase, followed by SBA checks.

## Verification
A "Goldfish" simulation script (`forge-python/scripts/goldfish_game.py`) was created to verify the integration of all components. It successfully simulates a 5-turn game where:
1.  Players draw cards and play lands.
2.  Players cast creatures (direct Hand -> Battlefield).
3.  Combat occurs with attacking and blocking.
4.  Creatures die from lethal damage.

## Next Steps

The current implementation provides a solid foundation but lacks the "Stack" and complex combat scenarios. The following are the prioritized next steps:

### 1. The Stack & Spell Casting
-   **Goal**: Implement the `STACK` zone and the process of casting spells.
-   **Requirements**:
    -   `cast_spell` action: Move card from Hand to Stack.
    -   `resolve_stack`: Pop top item of stack and apply effects (move to Battlefield for permanents, apply effect for instants/sorceries).
    -   **Priority System**: Allow players to respond before the stack resolves.

### 2. Advanced Combat (Multiple Blockers/Attackers)
-   **Goal**: Support complex combat scenarios.
-   **Requirements**:
    -   **Multiple Attackers**: Ensure UI/Agent can declare multiple attackers at once.
    -   **Multiple Blockers**: Allow multiple creatures to block a single attacker.
    -   **Damage Assignment Order**: When multiple blockers are involved, the attacker must order them for damage assignment.
    -   **Examples**: Create test cases/scripts demonstrating 2 vs 1 blocking and wide board attacks.

### 3. Mana System
-   **Goal**: Enforce mana costs.
-   **Requirements**:
    -   Mana Pool for players.
    -   Tapping lands for mana.
    -   Paying mana to cast spells.
