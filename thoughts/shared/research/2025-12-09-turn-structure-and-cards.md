---
date: 2025-12-09T00:00:00+00:00
researcher: GitHub Copilot
git_commit: 43a1dc9beefe3fd2a6a06dad8b5024469d4ab324
branch: master
repository: mtg-forge-gym
topic: "Turn Structure (PhaseHandler) and Card Instantiation"
tags: [research, codebase, phase-handler, card-factory, turn-structure]
status: complete
last_updated: 2025-12-09
last_updated_by: GitHub Copilot
---

# Research: Turn Structure (PhaseHandler) and Card Instantiation

**Date**: 2025-12-09
**Researcher**: GitHub Copilot
**Git Commit**: 43a1dc9beefe3fd2a6a06dad8b5024469d4ab324
**Branch**: master
**Repository**: mtg-forge-gym

## Research Question
Following up on the basic game state research, we need to understand how the turn structure is managed and how cards are instantiated in the Java codebase to replicate this behavior in Python. Specifically:
1.  How does `PhaseHandler` manage the turn phases and steps?
2.  How does `CardFactory` create `Card` objects from static data?

## Summary
-   **PhaseHandler**: Manages the state machine of the game turn. It defines a sequence of `PhaseType`s (Untap, Upkeep, Draw, Main1, Combat phases, Main2, End, Cleanup). It handles phase transitions (`advanceToNextPhase`) and executes turn-based actions (`onPhaseBegin`) like untapping permanents and drawing cards. It also manages priority passing.
-   **CardFactory**: The central factory for creating `Card` objects. It takes `IPaperCard` (static card data) and creates a `Card` game entity. It populates the card's properties (name, mana cost, types, power/toughness) and parses its abilities and keywords using `AbilityFactory` and `TriggerHandler`.

## Detailed Findings

### Turn Structure (PhaseHandler)
-   **File**: `forge-game/src/main/java/forge/game/phase/PhaseHandler.java`
-   **Phases**: Defined in `PhaseType` enum:
    -   `UNTAP`, `UPKEEP`, `DRAW`
    -   `MAIN1`
    -   `COMBAT_BEGIN`, `COMBAT_DECLARE_ATTACKERS`, `COMBAT_DECLARE_BLOCKERS`, `COMBAT_FIRST_STRIKE_DAMAGE`, `COMBAT_DAMAGE`, `COMBAT_END`
    -   `MAIN2`
    -   `END_OF_TURN`, `CLEANUP`
-   **State Management**:
    -   `phase`: Current `PhaseType`.
    -   `turn`: Current turn number.
    -   `playerTurn`: The `Player` whose turn it is.
    -   `pPlayerPriority`: The `Player` who currently has priority.
-   **Transitions**:
    -   `advanceToNextPhase()`: Moves to the next phase in the sequence. It handles "Extra Phases" (pushed onto a stack) and "Extra Turns".
    -   It fires `GameEventTurnPhase` events.
-   **Turn-Based Actions (`onPhaseBegin`)**:
    -   **UNTAP**: Untaps all permanents controlled by the active player (`game.getUntap().executeUntil(playerTurn)`).
    -   **UPKEEP**: Triggers "At the beginning of your upkeep" effects.
    -   **DRAW**: Active player draws a card (`playerTurn.drawCard()`).
    -   **MAIN1/MAIN2**: Adds Lore counters to Sagas.
    -   **COMBAT_BEGIN**: Initializes `Combat` object.
    -   **CLEANUP**: Discards down to hand size, removes damage, ends "until end of turn" effects.

### Card Instantiation (CardFactory)
-   **File**: `forge-game/src/main/java/forge/game/card/CardFactory.java`
-   **Creation Process**:
    1.  `getCard(IPaperCard cp, Player owner, Game game)` is called.
    2.  It calls `readCard` to instantiate the `Card` object and populate it from `CardRules` (derived from `IPaperCard`).
    3.  `readCard` sets:
        -   Name, Mana Cost, Color, Type.
        -   Power/Toughness (if creature).
        -   Loyalty/Defense (if planeswalker/battle).
        -   Oracle Text.
    4.  `buildAbilities(card)` is called to parse and add abilities:
        -   Parses replacement effects, static abilities, and triggers from the card text/rules.
        -   Adds intrinsic keywords.
        -   Handles "Split" cards and "Double-Faced" cards by creating multiple `CardState`s (e.g., `Original`, `Flipped`, `Backside`).

### Card Data Structure
-   **Card**: The game entity.
-   **IPaperCard**: The static data source (likely loaded from files/database).
-   **CardRules**: The rules text and characteristics extracted from `IPaperCard`.
-   **CardState**: Represents the state of a card (face up, face down, flipped). A `Card` can have multiple states, but only one is "current".

## Code References
-   `forge-game/src/main/java/forge/game/phase/PhaseHandler.java:147` - `advanceToNextPhase()` logic.
-   `forge-game/src/main/java/forge/game/phase/PhaseHandler.java:239` - `onPhaseBegin()` switch statement for turn-based actions.
-   `forge-game/src/main/java/forge/game/phase/PhaseType.java:15` - `PhaseType` enum definition.
-   `forge-game/src/main/java/forge/game/card/CardFactory.java:168` - `getCard()` method.
-   `forge-game/src/main/java/forge/game/card/CardFactory.java:304` - `readCard()` method (populates fields).
-   `forge-game/src/main/java/forge/game/card/CardFactory.java:243` - `buildAbilities()` method.

## Architecture Documentation
The turn structure is a state machine managed by `PhaseHandler`. It is tightly coupled with `Game` and `Player`.
Card creation is a factory pattern that separates the static data (`IPaperCard`) from the dynamic game entity (`Card`). This allows the game to have multiple instances of the "same" card with different states (tapped, counters, etc.).

## Historical Context (from thoughts/)
-   `thoughts/shared/research/2025-12-09-basic-game-state.md`: Established the basic game state (Game, Player, Zone). This research builds upon it by adding the temporal dimension (Turn/Phase) and the entity creation detail (CardFactory).

## Related Research
-   `thoughts/shared/research/2025-12-09-basic-game-state.md`

## Open Questions
-   How are `IPaperCard`s loaded in the Python version? We need a database or a parser for the card data files.
-   How to implement the `AbilityFactory` in Python? Parsing the card text into executable code is a huge task. We might need a simplified version or a way to map card names to implemented classes/functions for the Gym environment.
-   How does `GameAction.checkStateEffects` (SBAs) integrate with the phase loop? (Likely checked before priority is passed).

