# Worker 1 (W1) - Sprint 2: Event System + Core Triggers

**Branch:** `w1/sprint-2/event-triggers`
**Worktree:** `~/forge/forge-game-w1/`
**Primary Files:** `events.py`, `trigger.py`, `action.py`, `player.py`, `game.py`
**Test Files:** `tests/test_triggers.py`

## Onboarding

When user says "you are W1":
1. Read this file to know your tasks
2. Read `CLAUDE.md` for project context
3. Read `.forge-scrum/WORKFLOW.md` for git conventions
4. Check your branch: should be on `w1/sprint-2/event-triggers`
5. Start working on the next unchecked task below
6. Use TDD: write test first, then implement, then verify
7. Commit with prefix `[W1]` after each completed task
8. Run `cd python && python -m pytest tests/ -v` before each commit
9. **Run `/compact` after each commit** to clear context before starting next task (see WORKFLOW.md "Context Management")

**IMPORTANT:** You are the FIRST to merge in Sprint 2. W2 and W3 depend on the expanded events you add here. Keep event payloads consistent and well-documented.

---

## Context

The current event system has 6 EventTypes: `CARD_MOVED`, `CARD_CAST`, `PHASE_CHANGED`, `TURN_CHANGED`, `GAME_STARTED`, `GAME_FINISHED`. Events are dispatched through `TriggerHandler.dispatch(event)`. The `Event` dataclass is frozen with `type: EventType` and `payload: dict[str, Any]`.

The trigger system uses `TriggeredAbilityTemplate` with `condition_factory` and `effect_factory` callables. Triggers are registered when a permanent enters the battlefield and unregistered when it leaves.

Your job: expand EventType with fine-grained events (creature enters, creature dies, damage dealt, etc.) and emit them at the correct points in `action.py`, `player.py`, and `game.py`. Then write test cards that exercise each trigger type.

---

## Tasks

### Phase 1: Expand EventType Enum

- [x] **Add new EventTypes to `events.py`**
  - Add the following to the `EventType` enum:
    - `CREATURE_ENTERS` — A creature entered the battlefield
    - `CREATURE_DIES` — A creature moved from battlefield to graveyard
    - `PERMANENT_LEAVES` — Any permanent left the battlefield
    - `DAMAGE_DEALT` — Damage was dealt to a creature or player
    - `LIFE_GAINED` — A player gained life
    - `LIFE_LOST` — A player lost life
    - `LAND_PLAYED` — A land was played (not cast — lands are played, not cast)
    - `NONCREATURE_CAST` — A noncreature spell was cast (for Prowess support)
    - `ATTACK_DECLARED` — An attacker was declared
    - `COMBAT_DAMAGE_DEALT` — Combat damage was dealt to a player
  - Do NOT remove existing EventTypes — these are additive
  - Write a simple test that imports the new EventTypes and verifies they exist
  - Commit: `[W1] Expand EventType enum with 10 new event types`

### Phase 2: Emit Events at Correct Points

- [x] **Emit CREATURE_ENTERS and PERMANENT_LEAVES in `action.py`**
  - In `change_zone()`: when destination is BATTLEFIELD and card is a creature, emit `CREATURE_ENTERS` event
    - Payload: `{"card_id": card.id, "card_name": card.name, "controller_id": controller.id}`
  - In `change_zone()`: when source is BATTLEFIELD (card leaving), emit `PERMANENT_LEAVES` event
    - Payload: `{"card_id": card.id, "card_name": card.name, "controller_id": controller.id, "destination": destination.name}`
  - These fire IN ADDITION to the existing `CARD_MOVED` event (don't replace it)
  - Emit new events AFTER the existing CARD_MOVED event
  - Test: verify CREATURE_ENTERS fires when a creature enters the battlefield
  - Test: verify PERMANENT_LEAVES fires when a permanent leaves the battlefield
  - Test: verify CREATURE_ENTERS does NOT fire for non-creature permanents (e.g., enchantments)
  - Commit: `[W1] Emit CREATURE_ENTERS and PERMANENT_LEAVES events`

- [x] **Emit CREATURE_DIES in `action.py`**
  - In `change_zone()`: when source is BATTLEFIELD, destination is GRAVEYARD, and card is a creature, emit `CREATURE_DIES`
    - Payload: `{"card_id": card.id, "card_name": card.name, "controller_id": controller.id}`
  - This is a more specific event than PERMANENT_LEAVES — both should fire
  - Order: CARD_MOVED → CREATURE_DIES → PERMANENT_LEAVES
  - Test: verify CREATURE_DIES fires when a creature goes from battlefield to graveyard
  - Test: verify CREATURE_DIES does NOT fire when creature is exiled (battlefield → exile)
  - Test: verify CREATURE_DIES does NOT fire when a non-creature goes to graveyard
  - Commit: `[W1] Emit CREATURE_DIES event on creature death`

- [x] **Emit LAND_PLAYED in `action.py`**
  - In `play_land()`: after successfully playing a land, emit `LAND_PLAYED`
    - Payload: `{"card_id": card.id, "card_name": card.name, "controller_id": controller.id}`
  - This is separate from CARD_MOVED — LAND_PLAYED is a game action, not just a zone change
  - Test: verify LAND_PLAYED fires when a land is played
  - Test: verify LAND_PLAYED does NOT fire for creatures or other spells
  - Commit: `[W1] Emit LAND_PLAYED event`

- [x] **Emit NONCREATURE_CAST in `action.py`**
  - In `cast_spell()`: after successfully casting a spell, if the card is NOT a creature, emit `NONCREATURE_CAST`
    - Payload: `{"card_id": card.id, "card_name": card.name, "controller_id": controller.id, "card_types": card.types}`
  - This fires in addition to the existing `CARD_CAST` event
  - Test: verify NONCREATURE_CAST fires for instant/sorcery spells
  - Test: verify NONCREATURE_CAST fires for enchantment and artifact spells
  - Test: verify NONCREATURE_CAST does NOT fire for creature spells
  - Commit: `[W1] Emit NONCREATURE_CAST event`

- [x] **Emit LIFE_GAINED and LIFE_LOST in `player.py`**
  - In `gain_life()`: emit `LIFE_GAINED` event
    - Payload: `{"player_id": player.id, "amount": amount, "new_total": player.life}`
    - Need to pass the game's event system to Player, OR have gain_life return the event for Game to dispatch
    - Preferred approach: add an optional `event_callback` or have Game wrap the calls. Choose the simplest approach that doesn't over-engineer.
  - In `lose_life()`: emit `LIFE_LOST` event
    - Payload: `{"player_id": player.id, "amount": amount, "new_total": player.life}`
  - Test: verify LIFE_GAINED fires when player gains life
  - Test: verify LIFE_LOST fires when player loses life
  - Commit: `[W1] Emit LIFE_GAINED and LIFE_LOST events`

- [x] **Emit DAMAGE_DEALT in `action.py` / combat damage**
  - When damage is dealt to a creature or player (via `deal_damage` helper or combat), emit `DAMAGE_DEALT`
    - Payload: `{"source_id": source_card_id, "target_id": target_id, "target_type": "creature"|"player", "amount": amount, "is_combat": bool}`
  - Find the `deal_damage` function in `game_action_util.py` and the combat damage code in `action.py`
  - Hook into both combat damage and non-combat damage (e.g., Lightning Bolt)
  - Test: verify DAMAGE_DEALT fires for combat damage
  - Test: verify DAMAGE_DEALT fires for spell damage (Lightning Bolt)
  - Commit: `[W1] Emit DAMAGE_DEALT event`

- [x] **Emit ATTACK_DECLARED and COMBAT_DAMAGE_DEALT in `action.py`**
  - In `declare_attackers()`: for each declared attacker, emit `ATTACK_DECLARED`
    - Payload: `{"card_id": attacker.id, "card_name": attacker.name, "controller_id": controller.id, "defending_player_id": defender.id}`
  - In combat damage resolution: when combat damage is dealt to a player, emit `COMBAT_DAMAGE_DEALT`
    - Payload: `{"source_id": attacker.id, "source_name": attacker.name, "player_id": defending_player.id, "amount": amount}`
  - Test: verify ATTACK_DECLARED fires for each attacker
  - Test: verify COMBAT_DAMAGE_DEALT fires when combat damage hits a player
  - Commit: `[W1] Emit ATTACK_DECLARED and COMBAT_DAMAGE_DEALT events`

### Phase 3: Trigger Test Cards

- [x] **Soul Warden — ETB creature trigger**
  - Register triggered ability: "Whenever a creature enters the battlefield, you gain 1 life"
  - Card: Soul Warden ({W}, 1/1 Creature — Human Cleric)
  - Listens to: `CREATURE_ENTERS` event
  - Condition: event is a creature entering (any controller's creature, not just own)
  - Effect: Soul Warden's controller gains 1 life
  - Test: play Soul Warden, then play another creature → gain 1 life
  - Test: opponent plays a creature → Soul Warden's controller gains 1 life
  - Test: Soul Warden entering does NOT trigger itself (it must already be on battlefield)
  - Commit: `[W1] Add Soul Warden (creature ETB → gain life trigger)`

- [x] **Blood Artist — Creature dies trigger**
  - Register triggered ability: "Whenever a creature dies, target opponent loses 1 life and you gain 1 life"
  - Card: Blood Artist ({1B}, 0/1 Creature — Vampire)
  - Listens to: `CREATURE_DIES` event
  - Condition: any creature dies (yours or opponent's)
  - Effect: target opponent loses 1 life, Blood Artist's controller gains 1 life
  - Test: a creature dies → opponent loses 1 life, you gain 1 life
  - Test: Blood Artist itself dies → trigger fires (it sees its own death)
  - Test: multiple creatures die → trigger fires for each
  - Commit: `[W1] Add Blood Artist (creature dies → drain trigger)`

- [x] **Firebrand Archer — Noncreature cast trigger**
  - Register triggered ability: "Whenever you cast a noncreature spell, Firebrand Archer deals 1 damage to each opponent"
  - Card: Firebrand Archer ({1R}, 2/1 Creature — Human Archer)
  - Listens to: `NONCREATURE_CAST` event
  - Condition: controller cast a noncreature spell
  - Effect: deal 1 damage to each opponent
  - Test: cast an instant → each opponent takes 1 damage
  - Test: cast a creature → NO trigger
  - Test: opponent casts a noncreature spell → NO trigger (only controller's spells)
  - Commit: `[W1] Add Firebrand Archer (noncreature cast → ping trigger)`

- [x] **LTB trigger test — Burglar Rat variant**
  - Register triggered ability: "When ~ leaves the battlefield, each opponent discards a card"
  - Use PERMANENT_LEAVES event
  - Condition: the specific permanent left the battlefield
  - Effect: each opponent discards a card (random/first card from hand)
  - Test: creature leaves battlefield → opponent discards
  - Test: creature is exiled → trigger fires
  - Test: creature is bounced → trigger fires
  - Commit: `[W1] Add LTB trigger test card`

- [x] **Combat trigger tests — "Whenever ~ attacks" and "deals combat damage to a player"**
  - Register two triggered abilities on test creatures:
    1. "Whenever ~ attacks, [effect]" — listens to `ATTACK_DECLARED`, condition: source is this creature
    2. "Whenever ~ deals combat damage to a player, draw a card" — listens to `COMBAT_DAMAGE_DEALT`, condition: source is this creature
  - Test: creature attacks → "attacks" trigger fires
  - Test: creature deals combat damage to player → "combat damage" trigger fires
  - Test: creature is blocked and deals no player damage → "combat damage" trigger does NOT fire
  - Commit: `[W1] Add combat trigger test cards (attacks + combat damage)`

### Phase 4: Final Verification

- [x] **Run full test suite and ensure everything passes**
  - `cd python && python -m pytest tests/ -v`
  - Verify all 171+ existing tests still pass
  - Verify all new trigger tests pass
  - Fix any regressions
  - Commit any fixes: `[W1] Fix test regressions`

- [x] **Update this PLAN.md** — check off all completed tasks

- [x] **Notify PM**: Branch is ready for merge

---

## Event Payload Reference

For W2/W3/W4's use — these are the event payloads W1 will emit:

| EventType | Payload Keys |
|-----------|-------------|
| `CREATURE_ENTERS` | `card_id`, `card_name`, `controller_id` |
| `CREATURE_DIES` | `card_id`, `card_name`, `controller_id` |
| `PERMANENT_LEAVES` | `card_id`, `card_name`, `controller_id`, `destination` |
| `DAMAGE_DEALT` | `source_id`, `target_id`, `target_type`, `amount`, `is_combat` |
| `LIFE_GAINED` | `player_id`, `amount`, `new_total` |
| `LIFE_LOST` | `player_id`, `amount`, `new_total` |
| `LAND_PLAYED` | `card_id`, `card_name`, `controller_id` |
| `NONCREATURE_CAST` | `card_id`, `card_name`, `controller_id`, `card_types` |
| `ATTACK_DECLARED` | `card_id`, `card_name`, `controller_id`, `defending_player_id` |
| `COMBAT_DAMAGE_DEALT` | `source_id`, `source_name`, `player_id`, `amount` |

## Notes
- You are the FIRST to merge in Sprint 2. W2 needs NONCREATURE_CAST and LAND_PLAYED for Prowess/Landfall. W3 needs CREATURE_DIES for Morbid.
- You own registering trigger test cards (Soul Warden, Blood Artist, Firebrand Archer, etc.) in `game_action_util.py`. Keep your additions in a clearly marked section (e.g., `# Sprint 2 - W1 Trigger Test Cards`) to minimize merge conflicts with W2/W3/W4.
- Keep event payloads consistent — W2/W3/W4 will code against these payload shapes.
- Emit new events AFTER existing ones (don't change the order of existing CARD_MOVED/CARD_CAST emissions).
- For LIFE_GAINED/LIFE_LOST: choose the simplest integration approach. If Player doesn't have access to the event system, consider having Game wrap `gain_life`/`lose_life` calls with event emission.
- The `deal_damage` helper is in `game_action_util.py` — you may need to pass the game reference through or emit the DAMAGE_DEALT event at the call site in `action.py`.
