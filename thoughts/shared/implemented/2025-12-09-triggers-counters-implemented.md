# Triggers, Counters, and Priority Implementation Status

**Date**: 2025-12-09
**Status**: Implemented

## Implemented Features

### 1. Priority System & Stack Objects
-   **Stack Objects**: Introduced `StackObject` base class and `SpellStackObject` / `AbilityStackObject` subclasses. The stack now holds these objects instead of raw `Card`s.
-   **Priority Management**: `PhaseHandler` now tracks `priority_passed_count`. Priority must be passed by all players in succession for the top object to resolve or for the phase to change.
-   **Holding Priority**: Players can cast multiple spells in response to each other (holding priority) before passing.

### 2. Counterspells
-   **Targeting Stack Objects**: `TargetSpell` spec allows targeting objects on the stack.
-   **Counter Effect**: `CounterSpellEffect` removes a target spell from the stack and places it in the graveyard, preventing its resolution.
-   **Fizzling**: If a target is removed from the stack before the counterspell resolves, the counterspell fizzles (handled by target validation).

### 3. Triggered Abilities
-   **Infrastructure**: `Ability` class created to wrap effects and source for stack placement.
-   **ETB Triggers**: `GameAction.change_zone` detects movement to Battlefield and queues `etb_effects`.
-   **Cast Triggers**: `GameAction.cast_spell` queues `on_cast_effects` on top of the spell.
-   **Dies/LTB Triggers**: `GameAction.change_zone` detects movement from Battlefield and queues `ltb_effects` / `dies_effects`.
-   **Verification**: `verify_triggers_counters.py` script demonstrates all these scenarios.

## Next Steps

### 1. Activated Abilities
-   **Structure**: Create `ActivatedAbility` class (distinct from `TriggeredAbility` logic).
-   **Costs**: Implement a cost system supporting:
    -   Mana costs (already partially in `Player`).
    -   Tap costs (check `is_tapped`, set `is_tapped`).
    -   Sacrifice costs.
-   **Activation**: Allow players to activate abilities from the battlefield (or other zones).
-   **Timing**: Support "Sorcery speed" vs "Instant speed" activation restrictions.

### 2. Creature Keywords & Combat
-   **Keywords**: Add support for standard keywords in `Card` definition:
    -   `Flying`: Can only be blocked by Flying or Reach.
    -   `Deathtouch`: Any amount of damage is lethal.
    -   `Indestructible`: Lethal damage or "destroy" effects do not remove from battlefield.
    -   `Vigilance`: Attacking does not cause tapping.
-   **Combat Logic**: Update `Combat` and `PhaseHandler` to respect these keywords:
    -   **Declare Attackers**: Check Vigilance (don't tap).
    -   **Declare Blockers**: Check Evasion (Flying/Reach).
    -   **Damage Assignment**: Check Deathtouch (1 damage is lethal).
    -   **State-Based Actions**: Check Indestructible (ignore lethal damage).
