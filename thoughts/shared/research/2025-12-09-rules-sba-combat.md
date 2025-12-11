---
date: 2025-12-09T00:00:00+00:00
researcher: GitHub Copilot
git_commit: 43a1dc9beefe3fd2a6a06dad8b5024469d4ab324
branch: master
repository: mtg-forge-gym
topic: "Game Rules, State-Based Actions, and Combat"
tags: [research, codebase, game-rules, sba, combat]
status: complete
last_updated: 2025-12-09
last_updated_by: GitHub Copilot
---

# Research: Game Rules, State-Based Actions, and Combat

**Date**: 2025-12-09
**Researcher**: GitHub Copilot
**Git Commit**: 43a1dc9beefe3fd2a6a06dad8b5024469d4ab324
**Branch**: master
**Repository**: mtg-forge-gym

## Research Question
To build a minimum viable game engine in Python, we need to understand:
1.  **State-Based Actions (SBAs)**: How are they checked and enforced?
2.  **Game Rules**: How are general rules (like mana burn, poison counters) configured?
3.  **Combat**: How is the combat phase structured, including attacking, blocking, and damage assignment?

## Summary
-   **GameAction**: This class is the workhorse for game mechanics. It handles zone changes (`changeZone`) and, crucially, the State-Based Actions loop (`checkStateEffects`).
-   **GameRules**: A configuration class that defines the ruleset for the match (e.g., mana burn, poison counters, games per match).
-   **Combat**: A complex class that manages the state of the combat phase. It tracks attackers, defenders (players/planeswalkers/battles), blocking bands, and damage assignment orders.

## Detailed Findings

### State-Based Actions (SBAs)
-   **File**: `forge-game/src/main/java/forge/game/GameAction.java`
-   **Method**: `checkStateEffects(boolean runEvents)` (Found in previous research, but context here reinforces its importance).
-   **Mechanism**:
    -   The game loop calls `checkStateEffects` frequently (before priority, after steps).
    -   It checks for standard SBAs (704.5):
        -   0 or less toughness -> Graveyard.
        -   Lethal damage -> Destroyed.
        -   Legend Rule.
        -   Tokens in non-battlefield zones -> Cease to exist.
        -   Unattached Auras -> Graveyard.
        -   +1/+1 and -1/-1 counters -> Cancel out.
    -   It repeats the check until no more actions are performed.

### Game Rules Configuration
-   **File**: `forge-game/src/main/java/forge/game/GameRules.java`
-   **Description**: Holds configuration flags and values.
-   **Key Fields**:
    -   `gameType`: The format (Constructed, Draft, Commander, etc.).
    -   `manaBurn`: Boolean flag.
    -   `poisonCountersToLose`: Default 10.
    -   `gamesPerMatch`: Default 3.
    -   `playForAnte`: Boolean.

### Combat Engine
-   **File**: `forge-game/src/main/java/forge/game/combat/Combat.java`
-   **Structure**:
    -   **Attackers**: Tracked as `AttackingBand`s (to support "banding" but mostly just single creatures).
    -   **Defenders**: `GameEntity` (Player, Planeswalker, Battle).
    -   **Blockers**: Mapped to `AttackingBand`s.
    -   **Damage Assignment**: `attackersOrderedForDamageAssignment` and `blockersOrderedForDamageAssignment` maps determine the order in which damage is dealt.
-   **Flow**:
    1.  **Initialization**: `Combat(Player attacker)` creates a new combat object.
    2.  **Declare Attackers**: Players choose creatures to attack specific defenders.
    3.  **Declare Blockers**: Defending players choose creatures to block attacking bands.
    4.  **Damage Assignment**: Players order blockers/attackers.
    5.  **Damage Dealing**: Damage is calculated and applied (via `GameAction` or `CombatUtil`).
    6.  **End Combat**: Cleanup (`endCombat()`).

### Zone Changes (`GameAction.changeZone`)
-   **Logic**:
    -   Handles moving cards between zones.
    -   Manages **Tokens**: Tokens leaving the battlefield cease to exist (cannot move to other zones usually).
    -   **LKI (Last Known Information)**: When a card leaves the battlefield, the game often needs to know its state *before* it left (for triggers like "When this creature dies..."). `GameAction` captures this LKI.
    -   **Copying**: When moving to the stack (casting), a copy is often made.

## Code References
-   `forge-game/src/main/java/forge/game/GameAction.java:85` - `changeZone` method.
-   `forge-game/src/main/java/forge/game/GameRules.java:6` - `GameRules` class.
-   `forge-game/src/main/java/forge/game/combat/Combat.java:58` - `Combat` class.

## Architecture Documentation
-   **GameAction** acts as the "Physics Engine" of the game, enforcing rules and handling physical movements of cards.
-   **Combat** is a transient state object that exists only during the Combat Phase. It is complex because of the many-to-many relationships (multiple attackers, multiple blockers, banding).
-   **GameRules** is a simple configuration object.

## Historical Context (from thoughts/)
-   Previous research established the `Game`, `Player`, `Zone`, and `PhaseHandler` structures. This adds the "Action" layer and the specific "Combat" subsystem.

## Related Research
-   `thoughts/shared/research/2025-12-09-basic-game-state.md`
-   `thoughts/shared/research/2025-12-09-turn-structure-and-cards.md`

## Open Questions
-   How is **Damage** actually calculated and applied? We see `CardDamageMap` in `Combat`, but the actual application logic (dealing damage to life/toughness) is likely in `CombatUtil` or `GameAction`.
-   How are **Spells** cast? We know `SpellAbility` exists, but the sequence of steps (announce, choose targets, pay costs) needs to be mapped out for the Python implementation.

