# Worker 4 (W4) - Sprint 2: Kicker + X Costs + Counter Types

**Branch:** `w4/sprint-2/kicker-x-costs`
**Worktree:** `~/forge/forge-game-w4/`
**Primary Files:** `card.py`, `mana.py`, `action.py`, `game.py`, `state_based.py`
**Test Files:** `tests/test_kicker_x_costs.py`

## Onboarding

When user says "you are W4":
1. Read this file to know your tasks
2. Read `CLAUDE.md` for project context
3. Read `.forge-scrum/WORKFLOW.md` for git conventions
4. Check your branch: should be on `w4/sprint-2/kicker-x-costs`
5. Start working on the next unchecked task below
6. Use TDD: write test first, then implement, then verify
7. Commit with prefix `[W4]` after each completed task
8. Run `cd python && python -m pytest tests/ -v` before each commit
9. **Run `/compact` after each commit** to clear context before starting next task (see WORKFLOW.md "Context Management")

**IMPORTANT:** You merge LAST. Your changes to `card.py`, `mana.py`, and `state_based.py` should be additive and not conflict with W1/W2/W3.

---

## Context

Sprint 1 gave us:
- `ManaCost.parse(cost_str)` parses strings like "3WUB" into `ManaCost(generic=3, colored={W:1, U:1, B:1})`
- `Card.counters: Dict[str, int]` stores counters (currently "P1P1" for +1/+1 counters)
- `effective_power` and `effective_toughness` on Card include P1P1 counter bonuses + temporary effects
- `StateBasedActions.check()` handles lethal damage, player life ≤ 0, token cleanup
- `cast_spell()` in `action.py` pays mana cost and moves card to stack
- `_can_cast_card()` in `game.py` checks if a card is castable

Your job: implement Kicker (optional additional cost), X costs (variable mana), stun counters, and -1/-1 counters.

---

## Tasks

### Phase 1: Kicker

- [x] **Add `kicker_cost` field to Card**
  - Add `kicker_cost: Optional[str] = None` to Card dataclass in `card.py`
  - Add `was_kicked: bool = False` to Card (reset when card changes zones or is cast)
  - The `kicker_cost` is a mana cost string like "2" or "1R" that can optionally be paid during casting
  - No test needed for just the field — test with casting in next task
  - Commit: `[W4] Add kicker_cost and was_kicked fields to Card`

- [x] **Implement kicker cost payment during casting**
  - Modify `cast_spell()` in `action.py`:
    - After regular cost is determined, check if card has `kicker_cost`
    - If kicker is available and player has enough mana for base + kicker: pay both and set `card.was_kicked = True`
    - If not enough mana for kicker: just pay base cost, `was_kicked = False`
    - **Decision logic for RL**: automatically kick if player can afford it (simplification for the RL agent). The env can learn to not cast if it doesn't want to kick.
    - Alternative: expose kicker as a separate action (more complex, defer to Sprint 3 if needed)
  - Modify `_can_cast_card()` in `game.py`: card is castable if player can pay base cost (kicker is optional)
  - Test: card with kicker, player has enough for base only → cast without kicker, `was_kicked = False`
  - Test: card with kicker, player has enough for base + kicker → cast with kicker, `was_kicked = True`
  - Test: card without kicker → `was_kicked` stays False
  - Commit: `[W4] Implement kicker cost payment during casting`

- [x] **Kicker test card — Goblin Bushwhacker**
  - Card: Goblin Bushwhacker ({R}, 1/1 Creature — Goblin Warrior, kicker_cost="R")
  - Has HASTE keyword
  - ETB effect: "When Goblin Bushwhacker enters the battlefield, if it was kicked, creatures you control get +1/+0 and gain haste until end of turn."
  - Register as ETB effect: check `card.was_kicked`, if True: apply TemporaryEffect(power_mod=1, keywords_granted={"HASTE"}) to all your creatures
  - Test: cast without kicker → no pump
  - Test: cast with kicker → all your creatures get +1/+0 and haste until EOT
  - Test: pump wears off at end of turn
  - Commit: `[W4] Add Goblin Bushwhacker (kicker → pump team)`

- [x] **Second Kicker test card — Burst Lightning**
  - Card: Burst Lightning ({R}, Instant, kicker_cost="4")
  - Effect: "Burst Lightning deals 2 damage to any target. If this spell was kicked, it deals 4 damage instead."
  - Register spell effect: check `source.was_kicked`, deal 2 or 4 damage
  - Test: cast without kicker → 2 damage
  - Test: cast with kicker → 4 damage
  - Commit: `[W4] Add Burst Lightning (kicker → 4 damage instead of 2)`

### Phase 2: X Costs

- [x] **Modify ManaCost.parse to handle X**
  - Update `ManaCost.parse(cost_str)` in `mana.py` to recognize "X" in cost strings
  - Add `x_count: int = 0` to `ManaCost` dataclass (number of X's in the cost — usually 1, sometimes 2 for "XX")
  - Parsing rules:
    - "XR" → `ManaCost(generic=0, colored={R:1}, x_count=1)` — X + R
    - "XXR" → `ManaCost(generic=0, colored={R:1}, x_count=2)` — XX + R
    - "X" → `ManaCost(generic=0, colored={}, x_count=1)` — just X
    - "2XG" → `ManaCost(generic=2, colored={G:1}, x_count=1)` — 2 + X + G
  - X value is NOT determined at parse time — it's chosen during casting
  - Test: parse "XR" → x_count=1, colored R=1
  - Test: parse "XXR" → x_count=2, colored R=1
  - Test: parse "3WU" → x_count=0 (no X, existing behavior unchanged)
  - Commit: `[W4] Add X cost parsing to ManaCost`

- [x] **Implement X value selection during casting**
  - Add `x_value: int = 0` to Card (or to a casting context on Game)
  - Modify `cast_spell()` in `action.py`:
    - If card's mana cost has `x_count > 0`:
      - Calculate max X: `(total_available_mana - non_x_cost) / x_count`
      - For RL: auto-select maximum X the player can afford
      - Store `card.x_value = chosen_x`
      - Total cost = base colored/generic + (X × x_count) added to generic
    - Pay the total cost
  - Modify `_can_cast_card()` in `game.py`: card with X cost is castable if player can pay at least the non-X portion (X=0 is technically legal for most X spells)
  - Test: card with "XR" cost, player has 5 mana (4 generic + 1R) → X=4, total cost = 4+R
  - Test: card with "XR" cost, player has only R → X=0
  - Test: card with "XXR" cost, player has 5 mana → X=2 (4 generic split as 2+2, plus R)
  - Commit: `[W4] Implement X value selection during casting`

- [x] **X cost test card — Fireball**
  - Card: Fireball ({XR}, Sorcery)
  - Effect: "Fireball deals X damage to any target."
  - Register spell effect: deal `source.x_value` damage to target
  - Test: cast with X=3 → deal 3 damage
  - Test: cast with X=0 → deal 0 damage (legal but does nothing)
  - Test: cast with X=5, target is a player → player loses 5 life
  - Commit: `[W4] Add Fireball (X damage spell)`

- [x] **Second X cost test card — Hydra**
  - Card: Apocalypse Hydra ({XRG}, Creature — Hydra Beast, base 0/0)
  - Effect: "Apocalypse Hydra enters the battlefield with X +1/+1 counters on it."
  - Register as ETB effect: add X P1P1 counters
  - Test: cast with X=3 → enters as 3/3 (0/0 + 3 P1P1 counters)
  - Test: cast with X=5 → enters as 5/5
  - Commit: `[W4] Add Apocalypse Hydra (X enters with counters)`

### Phase 3: Stun Counters

- [x] **Implement stun counters in untap step**
  - Stun counter mechanic: if a permanent has a stun counter, when it would untap, instead remove a stun counter (it stays tapped)
  - Modify `untap_step()` in `player.py`:
    - For each tapped permanent on battlefield:
      - If it has stun counters (`card.counters.get("STUN", 0) > 0`): remove one stun counter, do NOT untap
      - Otherwise: untap as normal
  - Use existing `card.counters` dict with key "STUN"
  - Helper: `add_stun_counter(card)` → `card.counters["STUN"] = card.counters.get("STUN", 0) + 1`
  - Test: creature with stun counter does not untap, stun counter removed
  - Test: creature with 2 stun counters: first untap removes 1 (stays tapped), second untap removes 1 (stays tapped), third untap actually untaps
  - Test: creature without stun counters untaps normally
  - Test: stun counter on a tapped land prevents untap
  - Commit: `[W4] Implement stun counters (prevent untap, remove instead)`

- [x] **Stun counter test card — Frost Breath effect**
  - Register a spell effect that taps a creature and puts a stun counter on it:
  - Card: Frost Breath ({2U}, Instant)
  - Effect: "Tap up to two target creatures. Those creatures don't untap during their controller's next untap step."
  - Simplified: "Tap target creature and put a stun counter on it."
  - Test: cast on creature → creature becomes tapped with stun counter
  - Test: on next untap step, creature stays tapped (stun counter removed)
  - Test: on the untap step after that, creature untaps normally
  - Commit: `[W4] Add Frost Breath (tap + stun counter)`

### Phase 4: -1/-1 Counters

- [x] **Add -1/-1 counter support to Card**
  - Use existing `card.counters` dict with key "M1M1" (minus-one/minus-one)
  - Modify `effective_power` property on Card: subtract M1M1 counters
    - `return base_power + counters.get("P1P1", 0) - counters.get("M1M1", 0) + temp_power_mod`
  - Modify `effective_toughness` property: subtract M1M1 counters
    - `return base_toughness + counters.get("P1P1", 0) - counters.get("M1M1", 0) + temp_toughness_mod`
  - Helper: `add_m1m1_counter(card, count=1)` → `card.counters["M1M1"] = card.counters.get("M1M1", 0) + count`
  - Test: creature with 1 M1M1 counter has reduced P/T
  - Test: creature with P1P1 and M1M1 counters: they offset each other
  - Test: 2/2 creature with 2 M1M1 counters → 0/0 effective toughness
  - Commit: `[W4] Add -1/-1 counter support to effective P/T calculation`

- [x] **-1/-1 counters and state-based actions**
  - Modify `StateBasedActions._handle_lethal_creatures()` in `state_based.py`:
    - Creature with `effective_toughness <= 0` already handled (toughness ≤ 0 → graveyard)
    - Verify this works for M1M1 counters: a 2/2 with 2 M1M1 counters should die to SBAs
    - Note: this should already work since `effective_toughness` includes M1M1, but write the test to confirm
  - Also: add P1P1 / M1M1 counter annihilation — if a creature has both, remove pairs (SBA rule 704.5r):
    - If creature has N P1P1 and M M1M1 counters: remove min(N, M) of each
  - Test: 2/2 with 2 M1M1 counters → dies to SBA (toughness 0)
  - Test: 2/2 with 3 M1M1 counters → dies to SBA (toughness -1)
  - Test: creature with 3 P1P1 and 2 M1M1 → annihilate 2 of each, left with 1 P1P1
  - Commit: `[W4] Handle -1/-1 counters in SBAs with counter annihilation`

- [x] **-1/-1 counter test card — Grim Affliction**
  - Card: Grim Affliction ({2B}, Instant)
  - Effect: "Put a -1/-1 counter on target creature."
  - Register spell effect: add 1 M1M1 counter to target creature
  - Test: cast on 2/2 → becomes 1/1
  - Test: cast on 1/1 → becomes 0/0, dies to SBA
  - Test: cast on creature with P1P1 counter → counters annihilate
  - Commit: `[W4] Add Grim Affliction (put -1/-1 counter on creature)`

### Phase 5: Final Verification

- [x] **Run full test suite and ensure everything passes**
  - `cd python && python -m pytest tests/ -v`
  - Verify all 171+ existing tests still pass
  - Verify all new kicker/X/counter tests pass
  - Fix any regressions
  - Commit any fixes: `[W4] Fix test regressions`

- [x] **Update this PLAN.md** — check off all completed tasks

- [x] **Notify PM**: Branch is ready for merge

---

## Notes
- You merge LAST (after W1, W2, W3). Resolve conflicts with all previous merges.
- **Kicker auto-kick for RL**: the simplest approach is to auto-kick when affordable. This keeps the action space at 54 slots. If separate kick/no-kick actions are needed, that's a Sprint 3 enhancement.
- **X costs auto-maximize for RL**: same rationale — choose maximum X automatically. The RL agent learns when to cast (or not) based on board state.
- **Counter keys**: use "P1P1" for +1/+1, "M1M1" for -1/-1, "STUN" for stun counters. These are string keys in `card.counters: Dict[str, int]`.
- Your `mana.py` changes (X parsing) should be backward-compatible — existing cost strings without X should parse identically.
- Your `card.py` changes (kicker_cost, was_kicked, x_value) are new fields with defaults — should not conflict with W3's `flashback_cost` addition.
- Your `state_based.py` changes (counter annihilation) are additive to the existing `_handle_lethal_creatures` check.
- For stun counters in `player.py` `untap_step()`: W1 may also touch `player.py` for life event emission. Your changes are in `untap_step()`, not `gain_life`/`lose_life`, so conflicts should be minimal.
