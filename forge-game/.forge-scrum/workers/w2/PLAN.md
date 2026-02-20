# Worker 2 (W2) - Sprint 2: Landfall + Prowess + Raid

**Branch:** `w2/sprint-2/named-mechanics-1`
**Worktree:** `~/forge/forge-game-w2/`
**Primary Files:** `game_action_util.py`, `game.py`
**Test Files:** `tests/test_named_mechanics_1.py`

## Onboarding

When user says "you are W2":
1. Read this file to know your tasks
2. Read `CLAUDE.md` for project context
3. Read `.forge-scrum/WORKFLOW.md` for git conventions
4. Check your branch: should be on `w2/sprint-2/named-mechanics-1`
5. Start working on the next unchecked task below
6. Use TDD: write test first, then implement, then verify
7. Commit with prefix `[W2]` after each completed task
8. Run `cd python && python -m pytest tests/ -v` before each commit
9. **Run `/compact` after each commit** to clear context before starting next task (see WORKFLOW.md "Context Management")

**IMPORTANT:** W1 is expanding the event system with new EventTypes (LAND_PLAYED, NONCREATURE_CAST, ATTACK_DECLARED, etc.). You can develop in parallel by using the existing `CARD_MOVED` and `CARD_CAST` events with condition predicates. After W1 merges, you can optionally simplify your conditions to use the new fine-grained events, but it's not required — the existing events carry enough payload info.

---

## Context

Sprint 1 gave us:
- `TriggeredAbilityTemplate` with `event_type`, `condition_factory`, `effect_factory` — used for permanent-scoped triggers
- `TemporaryEffect` on Card with `power_mod`, `toughness_mod`, `keywords_granted` — expires at cleanup
- `EventType.CARD_MOVED` fires on zone changes with payload: `card_id`, `from`, `to`, `cause`
- `EventType.CARD_CAST` fires on spell casting with payload: `card_id`, `card_name`, `controller_id`

Your job: implement Landfall, Prowess, and Raid as named mechanics using the triggered ability framework and temporary effects system.

---

## Tasks

### Phase 1: Attacked-This-Turn Flag

- [x] **Add `attacked_this_turn` tracking to Game**
  - Add `attacked_this_turn: Dict[int, bool]` to `Game` (keyed by player_id), initialized to `{p.id: False for p in players}`
  - In `declare_attackers()` (in `action.py`): when a player declares at least one attacker, set `game.attacked_this_turn[active_player.id] = True`
  - At end of turn (in `game.py` `advance_phase()` at CLEANUP or TURN_CHANGED): reset all entries to `False`
  - Expose helper: `game.player_attacked_this_turn(player_id) -> bool`
  - Test: initially False for both players
  - Test: after declaring attackers, True for active player
  - Test: resets to False at end of turn
  - Test: does not affect the other player's flag
  - Commit: `[W2] Add attacked-this-turn tracking to Game`

### Phase 2: Landfall

- [x] **Implement Landfall triggered ability**
  - Landfall = "Whenever a land enters the battlefield under your control, [effect]"
  - Implementation approach:
    - Listen to `CARD_MOVED` event (or `LAND_PLAYED` if W1 has merged)
    - Condition: card moved to BATTLEFIELD AND card is a land AND controller matches the permanent's controller
    - The condition should check: `event.payload.get("to") == "BATTLEFIELD"` and that the moved card is a land belonging to the trigger's controller
  - Create a `register_landfall_ability(card_name, effect_factory)` helper in `game_action_util.py` that wraps the boilerplate
  - Test card: **Scythe Leopard** ({G}, 1/1 Creature — Cat)
    - Landfall: "Whenever a land enters the battlefield under your control, Scythe Leopard gets +1/+1 until end of turn."
    - Effect: add `TemporaryEffect(power_mod=1, toughness_mod=1)` to Scythe Leopard
  - Test: play a land → Scythe Leopard gets +1/+1 (becomes 2/2)
  - Test: play two lands (if allowed) → Scythe Leopard gets +2/+2 (stacks)
  - Test: at end of turn, bonus goes away (back to 1/1)
  - Test: opponent playing a land does NOT trigger your Landfall
  - Commit: `[W2] Implement Landfall mechanic with Scythe Leopard`

- [x] **Second Landfall test card — Territorial Scythecat**
  - Card: Territorial Scythecat ({1G}, 2/2 Creature — Cat)
  - Landfall: "Whenever a land enters the battlefield under your control, Territorial Scythecat gets +1/+1 until end of turn."
  - Same pattern as Scythe Leopard but different base stats
  - Test: play a land → becomes 3/3
  - Test: bonus is temporary
  - Commit: `[W2] Add Territorial Scythecat (Landfall +1/+1)`

### Phase 3: Prowess

- [x] **Implement Prowess triggered ability**
  - Prowess = "Whenever you cast a noncreature spell, this creature gets +1/+1 until end of turn."
  - Implementation approach:
    - Listen to `CARD_CAST` event (or `NONCREATURE_CAST` if W1 has merged)
    - Condition: the cast card is NOT a creature AND the caster is the Prowess creature's controller
    - To check "not a creature": look up the card by `event.payload["card_id"]` and check `not card.is_creature()`
  - Create a `register_prowess_ability(card_name)` helper in `game_action_util.py` that wraps the boilerplate (Prowess always does +1/+1 until EOT)
  - Effect: add `TemporaryEffect(power_mod=1, toughness_mod=1)` to the Prowess creature
  - Test card: **Monastery Swiftspear** ({R}, 1/2 Creature — Human Monk, keywords: HASTE)
    - Has Prowess
  - Test: cast an instant → Monastery Swiftspear gets +1/+1 (becomes 2/3)
  - Test: cast two noncreature spells in one turn → gets +2/+2 (stacks, becomes 3/4)
  - Test: cast a creature spell → NO Prowess trigger
  - Test: opponent casts a noncreature spell → NO Prowess trigger
  - Test: at end of turn, Prowess bonuses go away
  - Commit: `[W2] Implement Prowess mechanic with Monastery Swiftspear`

- [x] **Second Prowess test card — Stormchaser Drake**
  - Card: Stormchaser Drake ({1U}, 1/3 Creature — Drake, keywords: FLYING)
  - Prowess (same implementation pattern)
  - Test: cast a noncreature spell → becomes 2/4
  - Test: bonus is temporary
  - This verifies Prowess works correctly on a second card with different base stats
  - Commit: `[W2] Add Stormchaser Drake (Prowess + Flying)`

### Phase 4: Raid

- [x] **Implement Raid conditional mechanic**
  - Raid = "If you attacked this turn, [enhanced effect]" — an ability word for spells/ETBs
  - Implementation: Raid is NOT a triggered ability. It's a conditional check on spell effects or ETB effects.
  - Pattern: in the spell effect or ETB handler, check `game.player_attacked_this_turn(controller.id)`
  - If True: apply enhanced effect. If False: apply base effect (or no effect).
  - Create a helper: `check_raid(game, controller) -> bool` in `game_action_util.py`
  - Test card: **Mardu Hordechief** ({2W}, 2/3 Creature — Human Warrior)
    - ETB: "Raid — When Mardu Hordechief enters the battlefield, if you attacked this turn, create a 1/1 white Warrior creature token."
    - Register as ETB effect that checks Raid condition
  - Test: play Mardu Hordechief after attacking → creates a 1/1 Warrior token
  - Test: play Mardu Hordechief without attacking → no token created
  - Commit: `[W2] Implement Raid mechanic with Mardu Hordechief`

- [x] **Second Raid test card — Raid spell effect**
  - Card: **Wingmate Roc** ({3WW}, 3/4 Creature — Bird, keywords: FLYING)
    - ETB: "Raid — When Wingmate Roc enters the battlefield, if you attacked this turn, create a 3/4 white Bird creature token with flying."
  - Test: play after attacking → creates 3/4 flying Bird token
  - Test: play without attacking → no token
  - This tests Raid with a different effect (larger token with keyword)
  - Commit: `[W2] Add Wingmate Roc (Raid → create 3/4 flyer token)`

### Phase 5: Final Verification

- [x] **Run full test suite and ensure everything passes**
  - `cd python && python -m pytest tests/ -v`
  - Verify all 171+ existing tests still pass
  - Verify all new named mechanic tests pass
  - Fix any regressions
  - Commit any fixes: `[W2] Fix test regressions`

- [x] **Update this PLAN.md** — check off all completed tasks

- [x] **Notify PM**: Branch is ready for merge

---

## Notes
- You merge SECOND (after W1). Resolve any conflicts with W1's event system changes.
- **Parallel dev strategy**: Use `CARD_MOVED`/`CARD_CAST` events with condition predicates. These carry enough payload (`card_id`, `from`, `to`, `cause`, `controller_id`) to implement Landfall and Prowess conditions. After W1 merges, you can optionally switch to `LAND_PLAYED`/`NONCREATURE_CAST` but it's not required.
- The `TemporaryEffect` system from Sprint 1 already handles cleanup at end of turn — just append effects to `card.temporary_effects`.
- For Raid, you need `attacked_this_turn` on Game. Add it in Phase 1 — this is a small change to `game.py` and `action.py` that shouldn't conflict with W1.
- The `register_landfall_ability` and `register_prowess_ability` helpers reduce boilerplate. W2 owns `game_action_util.py` for this sprint — keep your additions in a clearly marked section.
- For token creation in Raid cards, use the existing `create_token()` from `game_action_util.py` (added in Sprint 1 by W4).
