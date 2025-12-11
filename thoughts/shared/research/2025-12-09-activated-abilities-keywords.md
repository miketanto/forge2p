---
date: 2025-12-09T12:00:00Z
researcher: GitHub Copilot
git_commit: master
branch: master
repository: mtg-forge-gym
topic: "Activated Abilities, Keywords, and Mana Leak"
tags: [research, codebase, activated-abilities, keywords, combat, mana-leak]
status: complete
last_updated: 2025-12-09
last_updated_by: GitHub Copilot
---

# Research: Activated Abilities, Keywords, and Mana Leak

**Date**: 2025-12-09
**Researcher**: GitHub Copilot
**Repository**: mtg-forge-gym

## Research Question
Research the codebase to prepare for implementing:
1. Activated Abilities (structure, costs, activation, timing)
2. Creature Keywords & Combat (keywords, combat logic updates)
3. Mana Leak effects

## Summary
The codebase has a solid foundation for these features. `Ability` and `StackObject` classes exist and can be extended. `Combat` and `PhaseHandler` structures are in place but need logic updates to support keywords. Mana payment logic exists in `Player`, but needs to be integrated into ability activation and resolution effects.

## Detailed Findings

### 1. Activated Abilities

**Current State (Python):**
-   **`Ability` Class** (`forge/game/ability.py`): Currently a simple wrapper for `source`, `effects`, and `target_spec`. It is used for triggered abilities (ETB, etc.).
-   **`Stack`** (`forge/game/stack.py`): Supports `AbilityStackObject`.
-   **`GameAction`** (`forge/game/game_action.py`): Has `cast_spell` and `can_cast` which handle timing and costs for spells. No equivalent for abilities yet.
-   **`Player`** (`forge/game/player.py`): Has `pay_mana` and `can_pay_mana` methods.
-   **`Card`** (`forge/game/card.py`): Has `tap()` and `untap()` methods.

**Implementation Requirements:**
-   **Structure**: Create `ActivatedAbility` class (likely inheriting from `Ability`) that adds `mana_cost`, `tap_cost`, `sacrifice_cost`, and `sorcery_speed` fields.
-   **Activation**: Add `activate_ability` to `GameAction`. It needs to:
    -   Check priority (same as `can_cast`).
    -   Check timing (Instant vs Sorcery speed).
    -   Check costs (Mana, Tap, Sacrifice).
    -   Pay costs (Mana, Tap, Sacrifice).
    -   Create `AbilityStackObject` and push to stack.
-   **Storage**: Update `Card` to hold a list of `activated_abilities`.

**Reference (Java):**
-   **`AbilityActivated`** (`forge/game/spellability/AbilityActivated.java`): Extends `SpellAbility`.
-   **`SpellAbility`** (`forge/game/spellability/SpellAbility.java`): Base class for all spells and abilities. Handles costs (`Cost`), targeting (`TargetRestrictions`), and resolution.
-   **Structure**: Java uses a unified `SpellAbility` class for both spells and abilities, with `AbilityActivated` adding specific logic for activation (checking priority, restrictions).

### 2. Creature Keywords & Combat

**Current State (Python):**
-   **`Card`** (`forge/game/card.py`): No `keywords` field.
-   **`Combat`** (`forge/game/combat.py`): Stores attackers, blockers, and damage order. `declare_attacker` and `declare_blocker` methods exist but perform no validation.
-   **`PhaseHandler`** (`forge/game/phase_handler.py`): Manages phases. `resolve_combat_damage` handles damage dealing but assumes simple power/toughness math.
-   **`GameAction`** (`forge/game/game_action.py`): Handles `change_zone` (triggers dies effects).

**Implementation Requirements:**
-   **Keywords**: Add `keywords: Set[str]` to `Card`.
-   **Combat Logic**:
    -   **Vigilance**: Update `GameAction.declare_attackers` (or wherever it ends up) to not tap if Vigilance is present.
    -   **Flying/Reach**: Update `Combat.declare_blocker` to validate evasion.
    -   **Deathtouch**: Update `PhaseHandler.resolve_combat_damage` to treat 1 damage as lethal.
    -   **Indestructible**: Update `GameAction.check_state_effects` (or wherever SBA are) to not destroy indestructible creatures with lethal damage.

**Reference (Java):**
-   **`Keyword`** (`forge/game/keyword/Keyword.java`): Enum defining all keywords and their properties.
-   **`CombatUtil`** (`forge/game/combat/CombatUtil.java`): Contains `canBlock(attacker, blocker)` logic.
-   **`StaticAbilityCantAttackBlock`** (`forge/game/staticability/StaticAbilityCantAttackBlock.java`): Implements evasion keywords like Flying and Reach as static abilities that restrict blocking.
    -   Flying is implemented as a restriction: "CantBlockBy" with `ValidBlocker$ Creature.withoutFlying+withoutReach`.


### 3. Mana Leak Effects

**Current State (Python):**
-   **`Effect`** (`forge/game/effect.py`): Base class for effects.
-   **`CounterSpellEffect`**: Exists (implied by context).

**Implementation Requirements:**
-   **`ManaLeakEffect`**: Create a new effect type.
-   **Resolution Logic**:
    -   The effect needs to ask the controller of the target spell to pay mana.
    -   If they can't or won't, the spell is countered.
    -   This requires a mechanism to query players during resolution, or an "auto-pay" logic for the gym environment.

**Reference (Java):**
-   **`UnlessCost`**: Java handles "Counter unless pay" using a generic `UnlessCost` parameter on the `SpellAbility`.
-   **`AbilityUtils`** (`forge/game/ability/AbilityUtils.java`): `handleUnlessCost` method checks if `UnlessCost` is present. It asks the player to pay. If paid, the main effect (e.g., Counter) is skipped (`sa.resolve()` is not called).
-   **`CounterEffect`** (`forge/game/ability/effects/CounterEffect.java`): The effect itself just counters. The "Unless" part is handled by the framework before/during resolution wrapper.

## Code References
-   `forge/game/ability.py`: Base `Ability` class.
-   `forge/game/card.py`: `Card` class, needs `keywords` and `activated_abilities`.
-   `forge/game/combat.py`: `Combat` class, needs validation logic.
-   `forge/game/game_action.py`: `GameAction` class, needs `activate_ability`.
-   `forge/game/phase_handler.py`: `PhaseHandler`, needs combat damage updates.
-   `forge/game/player.py`: `Player`, has mana payment logic.

## Architecture Documentation
The system uses a `Game` object containing `Players`, `Zones`, `Stack`, `Combat`, and `PhaseHandler`. Actions are routed through `GameAction`. The `Stack` holds `StackObjects` which can be `SpellStackObject` or `AbilityStackObject`.

## Open Questions
-   **Player Interaction during Resolution**: How to handle "Do you want to pay X?" queries in the Gym environment? For now, might need to assume "always pay if able" or "never pay" or add a specific action type for responding to payment requests.
