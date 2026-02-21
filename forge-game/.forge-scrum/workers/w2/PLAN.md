# Worker 2 (W2) - Sprint 3: Ability Engine (SP$/AB$/DB$ Dispatch)

**Branch:** `w2/sprint-3/ability-engine`
**Worktree:** `~/forge/forge-game-w2/`
**Primary Files:** `forge2p/card_script/ability_engine.py`, `forge2p/card_script/api_types.py`
**Test Files:** `tests/test_ability_engine.py`

## Onboarding

When user says "you are W2":
1. Read this file to know your tasks
2. Read `CLAUDE.md` for project context
3. Read `.forge-scrum/WORKFLOW.md` for git conventions
4. Check your branch: should be on `w2/sprint-3/ability-engine`
5. Start working on the next unchecked task below
6. Use TDD: write test first, then implement, then verify
7. Commit with prefix `[W2]` after each completed task
8. Run `cd python && python -m pytest tests/ -v` before each commit
9. **Run `/compact` after each commit** to clear context before starting next task

**IMPORTANT:** You build the effect execution layer. W1 provides the parser that creates `ParsedAbility` objects; you consume them and execute effects. W3 handles triggers/statics — you handle spell abilities (A: SP$) and activated abilities (A: AB$) and sub-abilities (SVar DB$).

---

## Context

Forge's ability system uses a pipe-delimited DSL:
```
A:SP$ DealDamage | ValidTgts$ Any | NumDmg$ 3 | SpellDescription$ CARDNAME deals 3 damage to any target.
A:AB$ Mana | Cost$ T | Produced$ G | SpellDescription$ Add {G}.
SVar:TrigGainLife:DB$ GainLife | Defined$ You | LifeAmount$ 1
```

Three record types:
- `SP$` — Spell ability (what happens when an instant/sorcery resolves)
- `AB$` — Activated ability (has a cost, player activates it)
- `DB$` — Sub-ability (chained via SubAbility$ or Execute$ from triggers)

Each has an `ApiType` (DealDamage, Pump, GainLife, etc.) and params dict.

Your job: build the `AbilityEngine` that takes parsed abilities and executes them against the game state. Also build individual `ApiType` handlers for the most common effect types.

The existing `game_action_util.py` has helper functions (`deal_damage`, `create_treasure_token`, etc.) — reuse those where possible, but your system should replace the hardcoded registry approach with script-driven dispatch.

---

## Tasks

### Phase 1: ApiType Enum + Dispatch Framework

- [x] **Create `api_types.py` with `ApiType` enum**
  - Start with the ~20 most common types we need for MTG Foundations:
    - `DealDamage`, `DamageAll` — damage effects
    - `Pump`, `PumpAll` — power/toughness modification
    - `GainLife`, `LoseLife` — life manipulation
    - `Draw`, `Mill`, `Discard` — card manipulation
    - `Destroy`, `DestroyAll` — destruction effects
    - `Sacrifice` — sacrifice effects
    - `Counter` — counterspell effects
    - `Mana` — mana production
    - `ChangeZone`, `ChangeZoneAll` — zone movement (bounce, exile, reanimate)
    - `PutCounter`, `RemoveCounter` — counter manipulation
    - `Token` — token creation
  - Each enum value maps to a handler function
  - Write test verifying enum has all needed types

- [x] **Create `ability_engine.py` with `AbilityEngine` class**
  - `AbilityEngine` holds a registry of `ApiType → handler_function`
  - `execute(ability_params: dict, game, controller, card, target=None)` — main entry point
    - Looks up api_type from params, dispatches to handler
  - `register_handler(api_type: ApiType, handler: Callable)` — register a handler
  - `resolve_svar(svar_value: str, game, controller, card, target=None)` — parse and execute a DB$ sub-ability from an SVar string
  - Context object: `AbilityContext` dataclass with game, controller, card, target, params
  - Write test with a dummy handler

> **After Phase 1:** Commit with `[W2]` prefix, run tests, then run `/compact` before continuing.

### Phase 2: Damage Effects

- [x] **Implement `DealDamage` handler**
  - Read `NumDmg$` param for damage amount (can be a number or SVar reference like `X`)
  - Read `ValidTgts$` to determine valid targets (Any, Creature, Player, etc.)
  - Handle `Defined$` for pre-defined targets (Self, You, Opponent, etc.)
  - Use existing `deal_damage()` helper from `game_action_util.py`
  - Write tests:
    - Lightning Bolt: `SP$ DealDamage | NumDmg$ 3 | ValidTgts$ Any` → deal 3 to creature
    - Lightning Bolt: deal 3 to player
    - Damage with `Defined$ Opponent`

- [x] **Implement `DamageAll` handler**
  - Read `ValidCards$` for which cards take damage (e.g., `Creature`, `Creature.OppCtrl`)
  - Read `NumDmg$` for damage amount
  - Write test: deal 2 damage to all creatures

> **After Phase 2:** Commit with `[W2]` prefix, run tests, then run `/compact` before continuing.

### Phase 3: Pump Effects

- [x] **Implement `Pump` handler**
  - Read `NumAtt$` (power boost, e.g., `+3` or `3`) and `NumDef$` (toughness boost)
  - Read `Defined$` for target (Self, TriggeredCard, etc.)
  - Handle `Duration$` — default to `UntilEndOfTurn`, also support `Permanent`
  - Handle `KW$` — keywords to grant (comma-separated)
  - Apply via Card.temporary_effects for EOT, or permanent keyword/counter for Permanent
  - Write tests:
    - Giant Growth: `SP$ Pump | NumAtt$ +3 | NumDef$ +3` → target gets +3/+3 until EOT
    - Pump with keyword grant: `KW$ Haste`
    - Pump self: `Defined$ Self | NumAtt$ +1 | NumDef$ +1`

- [x] **Implement `PumpAll` handler**
  - Read `ValidCards$` for which cards get pumped (e.g., `Creature.YouCtrl`)
  - Read `NumAtt$`, `NumDef$`, `KW$`
  - Apply pump to all matching cards
  - Write test: all your creatures get +1/+0 and haste (Goblin Bushwhacker style)

> **After Phase 3:** Commit with `[W2]` prefix, run tests, then run `/compact` before continuing.

### Phase 4: Life + Draw Effects

- [x] **Implement `GainLife` handler**
  - Read `LifeAmount$` for amount
  - Read `Defined$` for who gains (You, Opponent, etc.)
  - Use existing player.gain_life() which fires LIFE_GAINED event
  - Write test: Soul Warden trigger → DB$ GainLife | Defined$ You | LifeAmount$ 1

- [x] **Implement `LoseLife` handler**
  - Read `LifeAmount$` for amount
  - Read `Defined$` or `ValidTgts$` for who loses
  - Write test: Blood Artist trigger → DB$ LoseLife | LifeAmount$ 1

- [x] **Implement `Draw` handler**
  - Read `NumCards$` for how many to draw
  - Read `Defined$` for who draws (default: controller)
  - Write test: draw 2 cards effect

- [x] **Implement `Mill` handler**
  - Read `NumCards$` for how many to mill
  - Move top N cards from library to graveyard
  - Write test: mill 3 cards

- [x] **Implement `Discard` handler**
  - Read `NumCards$` for how many to discard
  - Read `Mode$` for discard mode (Random, etc.)
  - Write test: discard 1 card

> **After Phase 4:** Commit with `[W2]` prefix, run tests, then run `/compact` before continuing.

### Phase 5: Destruction + Counter Effects

- [x] **Implement `Destroy` handler**
  - Read `ValidTgts$` for valid targets
  - Check `NoRegen$` flag
  - Handle Indestructible check
  - Move card from battlefield to graveyard via game_action.change_zone()
  - Write test: destroy target creature

- [x] **Implement `DestroyAll` handler**
  - Read `ValidCards$` for which cards to destroy (e.g., `Creature`, `Creature.nonToken`)
  - Check `NoRegen$` flag
  - Write tests:
    - Wrath of God: `SP$ DestroyAll | ValidCards$ Creature | NoRegen$ True`
    - Selective destruction: destroy all opponent's creatures

- [x] **Implement `Sacrifice` handler**
  - Read `SacValid$` for what can be sacrificed
  - Read `Amount$` for how many
  - Write test: sacrifice a creature

- [x] **Implement `Counter` handler (counterspell)**
  - Read `TargetType$` (Spell) and `ValidTgts$` for valid targets
  - Remove target spell from stack, move to graveyard
  - Write test: counter target spell

> **After Phase 5:** Commit with `[W2]` prefix, run tests, then run `/compact` before continuing.

### Phase 6: Zone + Mana + Counter Effects

- [x] **Implement `ChangeZone` handler**
  - Read `Origin$` and `Destination$` for zone movement
  - Read `ValidTgts$` or `Defined$` for what moves
  - Support common patterns:
    - Bounce: Origin$ Battlefield | Destination$ Hand
    - Exile: Origin$ Battlefield | Destination$ Exile
    - Reanimate: Origin$ Graveyard | Destination$ Battlefield
  - Write tests for bounce, exile, and reanimate effects

- [x] **Implement `Mana` handler**
  - Read `Produced$` for mana color(s) (W, U, B, R, G, C)
  - Read `Amount$` for how much (default: 1)
  - Add to controller's mana pool
  - Write test: Llanowar Elves `AB$ Mana | Cost$ T | Produced$ G`

- [x] **Implement `PutCounter` handler**
  - Read `CounterType$` (P1P1, M1M1, etc.)
  - Read `CounterNum$` for how many
  - Read `Defined$` or `ValidTgts$` for target
  - Use existing Card.add_counters()
  - Write test: put 2 +1/+1 counters on a creature

- [x] **Implement `Token` handler**
  - Read `TokenScript$` for token definition (e.g., `g_3_3_beast`, `w_1_1_soldier`)
  - Read `TokenOwner$` for who gets the token
  - Parse token script name: `{color}_{power}_{toughness}_{type}`
  - Create token card and put on battlefield
  - Write test: create a 3/3 green Beast token

> **After Phase 6:** Commit with `[W2]` prefix, run tests, then run `/compact` before continuing.

### Phase 7: Sub-ability Chaining + Cost Parsing

- [x] **Implement DB$ sub-ability chaining**
  - When an ability has `SubAbility$` param, look up that SVar and execute it after
  - Recursive: sub-abilities can chain to further sub-abilities
  - Blood Artist example:
    ```
    SVar:TrigLoseLife:DB$ LoseLife | ValidTgts$ Player | LifeAmount$ 1 | SubAbility$ DBGainLife
    SVar:DBGainLife:DB$ GainLife | Defined$ You | LifeAmount$ 1
    ```
  - The Execute$ from triggers is also SVar resolution (handled similarly)
  - Write test: Blood Artist chain (LoseLife → GainLife)

- [x] **Implement `Cost$` parsing**
  - Parse cost strings: `T` (tap), `R` (1 red mana), `2 W` (2 generic + 1 white), etc.
  - Integrate with existing ManaCost parser and auto_pay_cost
  - Cost$ for AB$ abilities: validate player can pay before executing
  - `Sac<1/CARDNAME>` — sacrifice self as cost (parse this format)
  - Write tests:
    - Tap cost: `Cost$ T`
    - Mana cost: `Cost$ 1 R`
    - Tap + mana: `Cost$ 1 R T`
    - Sacrifice: `Cost$ Sac<1/CARDNAME>`

> **After Phase 7:** Commit with `[W2]` prefix, run tests, then run `/compact` before continuing.

### Phase 8: Targeting + Integration with Game Action

- [x] **Implement `ValidTgts$` targeting logic**
  - Parse target restrictions: `Any`, `Creature`, `Player`, `Creature.YouCtrl`, `Creature.OppCtrl`, `Permanent`, `Permanent.nonLand`, etc.
  - `Defined$` handling: `You` (controller), `Opponent`, `Self` (the card), `TriggeredCard`
  - For RL: when a spell has `ValidTgts$`, map valid targets to the 54-slot action space
  - Write tests validating target filtering

- [x] **Connect AbilityEngine to spell resolution in `action.py`**
  - When `resolve_top_of_stack()` resolves a card that has a `card_script`:
    - Look up its SP$ ability from the parsed script
    - Execute via AbilityEngine instead of looking up `_SPELL_EFFECTS[card.name]`
  - When an activated ability is activated on a card with `card_script`:
    - Look up its AB$ ability
    - Execute via AbilityEngine instead of looking up `_ACTIVATED_ABILITIES[card.name]`
  - Fallback: if card has no card_script, use the old registry (backward compatibility)
  - Write integration test: cast Lightning Bolt from script, verify damage dealt

---

## Deliverables

After all tasks are complete:
- `python/src/forge2p/card_script/api_types.py` — ApiType enum
- `python/src/forge2p/card_script/ability_engine.py` — AbilityEngine + all handlers
- `python/tests/test_ability_engine.py` — comprehensive effect tests
- Minor additions to `action.py` (script-based resolution fallback)
- All 312 existing tests still pass + new ability engine tests
