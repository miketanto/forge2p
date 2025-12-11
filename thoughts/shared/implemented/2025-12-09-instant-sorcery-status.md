# Instant & Sorcery Implementation Status

**Date:** 2025-12-09
**Status:** Implemented

## Overview
We have successfully implemented the core mechanics for Instant and Sorcery spells, including timing restrictions, an effect system, targeting, and stack interactions.

## Implemented Features

### 1. Timing Restrictions
- **Sorcery Speed**: Enforced for Sorceries, Creatures, Artifacts, and Enchantments.
  - Can only be cast during Active Player's Main Phase.
  - Stack must be empty.
  - Player must have priority.
- **Instant Speed**: Enforced for Instants.
  - Can be cast anytime the player has priority.

### 2. Effect System
- Created `Effect` base class in `forge/game/effect.py`.
- Implemented concrete effects:
  - `DrawCardEffect`: Draws N cards.
  - `AddManaEffect`: Adds mana to pool.
  - `DamageEffect`: Deals damage to Player or Creature.
  - `BuffEffect`: Modifies Power/Toughness of a Creature.
- Integrated effects into `Card` class.
- Updated `Game.resolve_stack` to execute effects upon resolution.

### 3. Targeting System
- Created `TargetSpec` base class in `forge/game/target.py`.
- Implemented target specifications:
  - `TargetPlayer`: Validates target is a player.
  - `TargetCreature`: Validates target is a creature on the battlefield.
- Updated `GameAction.cast_spell` to accept and validate targets.
- Updated `Game.resolve_stack` to re-validate targets before resolution (fizzling if illegal).

### 4. Stack Interaction
- Verified complex stack interactions:
  - **Saving a Creature**: Responding to a damage spell with a buff spell.
  - **Killing a Creature**: Responding to a buff spell with a damage spell (causing the buff to fizzle).

## Verification
- **Unit Tests**:
  - `tests/test_timing.py`: Verifies casting restrictions.
  - `tests/test_effects.py`: Verifies basic effect resolution.
  - `tests/test_targeting.py`: Verifies target validation and fizzling.
  - `tests/test_stack_interaction.py`: Verifies complex stack scenarios.
- **Simulation Script**:
  - `scripts/verify_spells.py`: Runs full game scenarios demonstrating the features.

## Next Steps

The following features are planned for the next iteration:

1.  **Counterspell Effects**:
    - Implement `CounterSpellEffect` that can target a spell on the stack.
    - Remove the targeted spell from the stack before it resolves.

2.  **ETB (Enter the Battlefield) Effects**:
    - Trigger effects when a permanent enters the battlefield.
    - Use the stack for these triggered abilities.

3.  **When Cast Effects**:
    - Trigger effects immediately when a spell is cast (e.g., Eldrazi cast triggers).
    - These go on the stack above the original spell.

4.  **Leaves the Battlefield (LTB) / Dies Effects**:
    - Trigger effects when a permanent leaves the battlefield or dies.
    - Handle "dies" specifically (graveyard) vs generic "leaves".
