# Worker 3 (W3) - Sprint 3: Trigger + Static + Filter Parsing

**Branch:** `w3/sprint-3/trigger-static-parser`
**Worktree:** `~/forge/forge-game-w3/`
**Primary Files:** `forge2p/card_script/trigger_parser.py`, `forge2p/card_script/static_parser.py`, `forge2p/card_script/filters.py`
**Test Files:** `tests/test_trigger_static_parser.py`

## Onboarding

When user says "you are W3":
1. Read this file to know your tasks
2. Read `CLAUDE.md` for project context
3. Read `.forge-scrum/WORKFLOW.md` for git conventions
4. Check your branch: should be on `w3/sprint-3/trigger-static-parser`
5. Start working on the next unchecked task below
6. Use TDD: write test first, then implement, then verify
7. Commit with prefix `[W3]` after each completed task
8. Run `cd python && python -m pytest tests/ -v` before each commit
9. **Run `/compact` after each commit** to clear context before starting next task

**IMPORTANT:** You build the bridge between W1's parsed script data (T:, S:, R: lines) and the existing trigger/static/replacement systems. Your filters.py (ValidCard$ parsing) is used by both W2 (for ValidTgts$) and your own trigger/static parsers.

---

## Context

Forge uses T:, S:, and R: line prefixes to define triggered abilities, static effects, and replacement effects:

```
T:Mode$ ChangesZone | Origin$ Any | Destination$ Battlefield | ValidCard$ Creature.Other | TriggerZones$ Battlefield | Execute$ TrigGainLife | TriggerDescription$ Whenever another creature enters, you gain 1 life.

S:Mode$ Continuous | Affected$ Creature.YouCtrl | AddPower$ 1 | AddToughness$ 1 | Description$ Creatures you control get +1/+1.

R:Event$ Moved | ValidCard$ Card | Destination$ Graveyard | ReplaceWith$ ExileInstead | Description$ If a card would be put into a graveyard, exile it instead.
```

The existing Python engine has:
- `TriggerHandler` — dispatches `Event` objects to matching `Trigger` objects
- `StaticEffects` — maintains a list of `BoundStaticEffect` that re-apply each state update
- `ReplacementHandler` — intercepts events and optionally modifies them
- `EventType` enum with fine-grained events (CREATURE_ENTERS, CREATURE_DIES, DAMAGE_DEALT, etc.)

Your job: parse Forge's T:/S:/R: lines and the `ValidCard$` filter syntax, then convert them into the existing trigger/static/replacement objects that the engine already knows how to handle.

---

## Tasks

### Phase 1: ValidCard$ Filter Parser

- [ ] **Create `filters.py` with `parse_valid_card_filter(filter_str: str) -> Callable[[Card, Game, int], bool]`**
  - Parse Forge's `Type.Qualifier+Qualifier` syntax
  - Returns a predicate function: `(card, game, controller_id) -> bool`
  - **Type filters** (base type):
    - `Creature` — card.is_creature()
    - `Land` — card.is_land()
    - `Instant` — "Instant" in card.types
    - `Sorcery` — "Sorcery" in card.types
    - `Enchantment` — card.is_enchantment()
    - `Artifact` — card.is_artifact()
    - `Permanent` — card.is_permanent()
    - `Card` — matches any card
    - `Any` — matches any target (card or player)
    - `Player` — not a card filter (special case)
  - **Qualifier filters** (after the dot):
    - `.YouCtrl` — card.controller_id == controller_id
    - `.OppCtrl` — card.controller_id != controller_id
    - `.Other` — card is not the source card
    - `.Self` — card IS the source card (Card.Self)
    - `.nonLand` — not card.is_land()
    - `.nonToken` — not card.is_token
    - `.nonCreature` — not card.is_creature()
  - **Additive qualifiers** (+ syntax):
    - `Card.Self+kicked` — card is self AND was kicked
    - `Permanent.nonLand+Other` — permanent, not land, not self
  - **Comma-separated OR** (multiple valid types):
    - `Card.Self,Creature.Other` — matches self OR other creatures
  - Write comprehensive tests for each filter type and combination

- [ ] **Create `parse_valid_tgts_filter(filter_str: str) -> Callable`**
  - Similar to ValidCard but also handles `Player` and `Any` (player or creature)
  - Used by W2's ability engine for `ValidTgts$` param
  - Write tests for `Any`, `Creature`, `Player`, `Creature.OppCtrl`

> **After Phase 1:** Commit with `[W3]` prefix, run tests, then run `/compact` before continuing.

### Phase 2: Trigger Mode Mapping (EventType Resolution)

- [ ] **Create `trigger_parser.py` with `map_trigger_mode(parsed_trigger: ParsedTrigger) -> EventType`**
  - Map Forge's trigger Mode$ to our EventType enum:

  | Forge Mode$ | + Conditions | Python EventType |
  |-------------|-------------|-------------------|
  | `ChangesZone` | Destination$ Battlefield, ValidCard$ Creature | `CREATURE_ENTERS` |
  | `ChangesZone` | Origin$ Battlefield, Destination$ Graveyard | `CREATURE_DIES` |
  | `ChangesZone` | Origin$ Battlefield, Destination$ Any | `PERMANENT_LEAVES` |
  | `ChangesZone` | Destination$ Battlefield, ValidCard$ Land | `LAND_PLAYED` |
  | `SpellCast` | ValidCard$ nonCreature or Instant/Sorcery | `NONCREATURE_CAST` |
  | `SpellCast` | (any spell) | `CARD_CAST` |
  | `DamageDone` | | `DAMAGE_DEALT` |
  | `AttackersDeclared` | | `ATTACK_DECLARED` |
  | `Phase` | Phase$ Upkeep | `PHASE_CHANGED` |
  | `LifeGained` | | `LIFE_GAINED` |
  | `LifeLost` | | `LIFE_LOST` |

  - Some Forge modes may need new EventTypes — create them if needed
  - Write tests for each mapping

> **After Phase 2:** Commit with `[W3]` prefix, run tests, then run `/compact` before continuing.

### Phase 3: Trigger Condition Builder

- [ ] **Implement `build_trigger_condition(parsed_trigger: ParsedTrigger, source_card: Card) -> Callable[[Event], bool]`**
  - Build a condition function from the trigger's parameters
  - `ValidCard$` — use filter parser to check if the triggering card matches
  - `TriggerZones$` — check that the source card is in the specified zone (e.g., `Battlefield`)
  - `Origin$` — check event payload's origin zone matches
  - `Destination$` — check event payload's destination zone matches
  - `ValidCard$ Card.Self+kicked` — check that the card is self AND was kicked
  - `ValidCard$ Creature.Other` — check that the triggering card is a creature and NOT the source
  - The condition receives an `Event` and checks its payload against the trigger params
  - Write tests:
    - Soul Warden: fires when ANY other creature enters (not self)
    - Blood Artist: fires when self OR another creature dies
    - Goblin Bushwhacker: fires when self enters AND was kicked
    - Landfall: fires when a land you control enters

> **After Phase 3:** Commit with `[W3]` prefix, run tests, then run `/compact` before continuing.

### Phase 4: Trigger Effect Builder + Registration

- [ ] **Implement `build_trigger_effect(parsed_trigger: ParsedTrigger, card_script: CardScript, source_card: Card, game) -> Callable[[Event], None]`**
  - `Execute$` references an SVar name in the card_script
  - Look up the SVar value, which is a `DB$` ability string
  - Create a closure that, when called with an Event, executes the DB$ ability via AbilityEngine (W2)
  - Handle SubAbility$ chaining (one SVar → next SVar)
  - Write tests:
    - Soul Warden: Execute$ TrigGainLife → DB$ GainLife | Defined$ You | LifeAmount$ 1

- [ ] **Implement `register_card_triggers(card: Card, card_script: CardScript, game) -> list[Trigger]`**
  - For each T: line in the card_script:
    1. Map trigger mode → EventType
    2. Build condition function
    3. Build effect function
    4. Create `Trigger` object and register with `game.trigger_handler`
  - Return list of registered triggers (for later unregistration when card leaves)
  - Wire into `action.py`'s `_register_permanent_triggers()` — if card has card_script, use script-based triggers instead of `_TRIGGERED_ABILITIES` registry
  - Write integration test:
    - Create Soul Warden from script, another creature enters → controller gains 1 life

> **After Phase 4:** Commit with `[W3]` prefix, run tests, then run `/compact` before continuing.

### Phase 5: Static Effect Parser

- [ ] **Implement `build_static_effect(parsed_static: ParsedStatic, source_card: Card, game) -> BoundStaticEffect`**
  - Parse `Mode$ Continuous` (the main mode we support)
  - `Affected$` — use filter parser to find affected cards
  - Apply modifications:
    - `AddPower$` — add to each affected card's power
    - `AddToughness$` — add to each affected card's toughness
    - `AddKeyword$` — grant keyword to affected cards
    - `RemoveKeyword$` — remove keyword from affected cards
  - Create a `BoundStaticEffect` that, when apply() is called:
    1. Find all cards matching `Affected$` filter
    2. Apply stat modifications
  - Write tests:
    - Glorious Anthem style: all your creatures get +1/+1
    - Equipment style: `Affected$ Creature.EquippedBy | AddPower$ 2`
    - Aura style: `Affected$ Creature.EnchantedBy | AddPower$ 2 | AddKeyword$ Trample`

- [ ] **Implement `register_card_statics(card: Card, card_script: CardScript, game) -> list[BoundStaticEffect]`**
  - For each S: line in the card_script:
    1. Build the static effect
    2. Register with `game.static_effects`
  - Return list of registered statics (for unregistration)
  - Wire into `action.py`'s `_register_permanent_static_effect()` — if card has card_script, use script-based statics
  - Write integration test with a Glorious Anthem-like enchantment from script

> **After Phase 5:** Commit with `[W3]` prefix, run tests, then run `/compact` before continuing.

### Phase 6: Replacement Effect Parser

- [ ] **Implement `build_replacement_effect(parsed_replacement: ParsedReplacement, source_card: Card, game) -> ReplacementEffect`**
  - Parse `Event$` — which event to intercept (Moved, DamageDone, etc.)
  - Parse `ValidCard$` — which cards' events to intercept
  - `ReplaceWith$` — SVar reference for the replacement behavior
  - Create a `ReplacementEffect` with predicate and handler
  - Write test: simple "exile instead of going to graveyard" replacement

- [ ] **Implement `register_card_replacements(card: Card, card_script: CardScript, game) -> list[ReplacementEffect]`**
  - For each R: line in the card_script:
    1. Build replacement effect
    2. Register with `game.replacement_handler`
  - Write test with a simple replacement effect

> **After Phase 6:** Commit with `[W3]` prefix, run tests, then run `/compact` before continuing.

### Phase 7: Integration + Wiring

- [ ] **Update `action.py` to use script-based registration**
  - Modify `_register_permanent_triggers()`:
    - If card has card_script with T: lines → use `register_card_triggers()` from trigger_parser
    - Else → fall back to existing `_TRIGGERED_ABILITIES` registry
  - Modify `_register_permanent_static_effect()`:
    - If card has card_script with S: lines → use `register_card_statics()` from static_parser
    - Else → fall back to existing `_ENCHANTMENT_EFFECTS` registry
  - Ensure unregistration still works correctly when card leaves battlefield
  - Write integration test: full game with script-loaded Soul Warden, verify trigger fires

- [ ] **Write comprehensive integration tests**
  - Soul Warden from script: creature enters → gain life
  - Blood Artist from script: creature dies → opponent loses 1, you gain 1
  - Glorious Anthem from script: all your creatures get +1/+1
  - Monastery Swiftspear from script: Prowess triggers on noncreature cast
  - Goblin Bushwhacker from script: kicked ETB → pump all your creatures

---

## Deliverables

After all tasks are complete:
- `python/src/forge2p/card_script/filters.py` — ValidCard$/ValidTgts$ filter parser
- `python/src/forge2p/card_script/trigger_parser.py` — T: line → Trigger conversion
- `python/src/forge2p/card_script/static_parser.py` — S: line → StaticEffect conversion
- `python/tests/test_trigger_static_parser.py` — comprehensive tests
- Minor additions to `action.py` (script-based trigger/static registration fallback)
- All 312 existing tests still pass + new trigger/static parser tests
