---
date: 2025-12-09T00:00:00+00:00
researcher: GitHub Copilot
git_commit: 31bd11ef34c02cb29f9144e60fc6148a7e50b3be
branch: master
repository: forge
topic: "Basic Game State (Life, Library, Graveyard, Zones)"
tags: [research, codebase, game-state, player, zone]
status: complete
last_updated: 2025-12-09
last_updated_by: GitHub Copilot
---

# Research: Basic Game State (Life, Library, Graveyard, Zones)

**Date**: 2025-12-09
**Researcher**: GitHub Copilot
**Git Commit**: 31bd11ef34c02cb29f9144e60fc6148a7e50b3be
**Branch**: master
**Repository**: forge

## Research Question
I want to port the current magic the gathering engine in forge-game into a python version in forge-python. The goal is to make a gym environment for self play reinforcement learning.
The goal right now is to make the basics first. So I want you to locate how forge handles just the basic game state things like life, library, graveyard, and the different zones.

## Summary
The core game state in Forge is managed primarily by the `Game`, `Player`, and `Zone` classes.
- **Game**: The central container for the game state, holding players, the stack, and the phase handler.
- **Player**: Represents a player in the game. It manages the player's life total, mana pool, and a collection of zones (Library, Hand, Graveyard, etc.).
- **Zone**: A container for cards. `PlayerZone` is a subclass associated with a specific player.
- **ZoneType**: An enumeration defining the different types of zones (Battlefield, Library, Graveyard, Hand, Stack, etc.).

## Detailed Findings

### Game State Container
- **File**: `forge-game/src/main/java/forge/game/Game.java`
- **Description**: The `Game` class initializes and holds the global state of a single game.
- **Key Fields**:
    - `PlayerCollection allPlayers`: Holds all players in the game.
    - `MagicStack stack`: The spell/ability stack (which is a `Zone`).
    - `PhaseHandler phaseHandler`: Manages the turn structure (phases and steps).
    - `Zone stackZone`: The actual zone object for the stack.
    - `GameRules rules`: Defines the rules for the game variant.

### Player State (Life & Zones)
- **File**: `forge-game/src/main/java/forge/game/player/Player.java`
- **Description**: The `Player` class maintains the state for a single participant.
- **Key Fields**:
    - `int life`: The player's current life total (default 20).
    - `Map<ZoneType, PlayerZone> zones`: A map storing the player's zones. Keys are `ZoneType` (e.g., `ZoneType.Library`), and values are `PlayerZone` objects.
    - `ManaPool manaPool`: Manages the player's mana.
    - `CardCollection commanders`: Tracks commander cards.

### Zones
- **Files**:
    - `forge-game/src/main/java/forge/game/zone/Zone.java`
    - `forge-game/src/main/java/forge/game/zone/PlayerZone.java`
    - `forge-game/src/main/java/forge/game/zone/ZoneType.java`
- **Description**:
    - `Zone`: The base class for any area containing cards. It wraps a `CardCollection`.
    - `PlayerZone`: Extends `Zone` and adds a reference to the `Player` who owns/controls the zone.
    - `ZoneType`: An enum listing all possible zones: `Battlefield`, `Library`, `Graveyard`, `Hand`, `Stack`, `Exile`, `Command`, `Ante`, `Sideboard`, etc.

## Follow-up Research: Mechanics & Instantiation

### Card Instantiation
- **File**: `forge-game/src/main/java/forge/game/card/CardFactory.java`
- **Method**: `getCard(IPaperCard cp, Player owner, Game game)`
- **Description**:
    - Creates a new `Card` game entity from an `IPaperCard` (static data).
    - Sets up the card's rules, owner, and image key.
    - Builds abilities based on the card's text/rules.
    - Handles different card states (Original, Flipped, Transformed, etc.).

### PhaseHandler Interaction
- **File**: `forge-game/src/main/java/forge/game/phase/PhaseHandler.java`
- **Description**:
    - Manages the turn structure (phases and steps).
    - Does not directly "push" actions to players. Instead, it likely manages priority and the game loop checks this state.
    - Calls `game.getAction().checkStateEffects()` at the end of steps/phases and before players get priority.

### State-Based Actions (SBAs)
- **File**: `forge-game/src/main/java/forge/game/GameAction.java`
- **Method**: `checkStateEffects(boolean runEvents)`
- **Description**:
    - Implements the loop (checking 704.5 rules) to enforce game state integrity.
    - Checks for:
        - Legend rule & Planeswalker rule.
        - Creatures with lethal damage or 0 toughness.
        - Tokens in wrong zones.
        - Sagas, Battles, Roles.
        - Unattaching auras/equipment.
        - +1/+1 and -1/-1 counter annihilation.
        - Game loss conditions (life <= 0, poison >= 10, empty library draw).

### Casting Spells
- **Concept**: `SpellAbility` represents a spell or ability on the stack.
- **Process**:
    - Involves moving the card to the stack zone.
    - Creating a `SpellAbility` instance.
    - Paying costs (managed by `GameActionUtil` and `CostPayment`).

### Drawing Cards
- **File**: `forge-game/src/main/java/forge/game/player/Player.java`
- **Method**: `doDraw(...)`
- **Process**:
    - Checks for replacement effects (e.g., "Skip draw").
    - Moves the top card from Library to Hand using `game.getAction().moveTo`.
    - Fires `TriggerType.Drawn` triggers.
    - Sets `triedToDrawFromEmptyLibrary` flag if the library is empty (leading to game loss in SBA check).

## Code References
- `forge-game/src/main/java/forge/game/Game.java:100` - `Game` class definition.
- `forge-game/src/main/java/forge/game/player/Player.java:85` - `Player` class definition.
- `forge-game/src/main/java/forge/game/player/Player.java:91` - `ALL_ZONES` list.
- `forge-game/src/main/java/forge/game/player/Player.java:96` - `int life = 20;`
- `forge-game/src/main/java/forge/game/player/Player.java:148` - `Map<ZoneType, PlayerZone> zones`.
- `forge-game/src/main/java/forge/game/zone/Zone.java:45` - `Zone` class definition.
- `forge-game/src/main/java/forge/game/zone/PlayerZone.java:38` - `PlayerZone` class definition.
- `forge-game/src/main/java/forge/game/card/CardFactory.java:168` - `getCard` method.
- `forge-game/src/main/java/forge/game/GameAction.java:1367` - `checkStateEffects` method.
- `forge-game/src/main/java/forge/game/player/Player.java:1205` - `doDraw` method.

## Architecture Documentation
The architecture follows a hierarchical object-oriented design:
1.  `Game` is the root object.
2.  `Game` contains `Player` objects.
3.  `Player` contains `PlayerZone` objects.
4.  `Zone` (and `PlayerZone`) contains `Card` objects.
5.  `Game` also contains global zones like the `Stack` (via `MagicStack` wrapper around a `Zone`).

This separation allows for clear ownership of game entities. `Player` is responsible for their own zones and life, while `Game` orchestrates the interaction between players and global phases.

## Historical Context (from thoughts/)
No historical context in `thoughts/` as this is a fresh research.

## Related Research
None.

## Open Questions
- How are `Card` objects instantiated and linked to the database? (Answered: `CardFactory` uses `IPaperCard`)
- How does the `PhaseHandler` interact with `Player` actions? (Answered: Priority management, not direct calls)
- How are state-based actions (SBAs) checked and enforced? (Answered: `GameAction.checkStateEffects` loop)
