# Worker 1 (W1) - Sprint 1: Keywords System + Combat Keywords

**Branch:** `w1/sprint-1/combat-keywords`
**Worktree:** `~/forge/forge-game-w1/`
**Primary Files:** `card.py`, `combat.py`, `state_based.py`
**Test Files:** `tests/test_keywords_combat.py`

## Onboarding

When user says "you are W1":
1. Read this file to know your tasks
2. Read `CLAUDE.md` for project context
3. Read `.forge-scrum/WORKFLOW.md` for git conventions
4. Check your branch: should be on `w1/sprint-1/combat-keywords`
5. Start working on the next unchecked task below
6. Use TDD: write test first, then implement, then verify
7. Commit with prefix `[W1]` after each completed task
8. Run `cd python && python -m pytest tests/ -v` before each commit

---

## Tasks

### Phase 0: Keywords Infrastructure (DO THIS FIRST - others depend on it)

- [x] **Add `keywords` field to Card dataclass in `card.py`**
  - Add `keywords: Set[str] = field(default_factory=set)` to the Card dataclass
  - Add helper methods: `has_keyword(kw: str) -> bool`, `add_keyword(kw: str)`, `remove_keyword(kw: str)`
  - Keywords are stored as uppercase strings: "FLYING", "FIRST_STRIKE", "TRAMPLE", etc.
  - Write basic test: create card with keywords, check has_keyword works
  - Commit: `[W1] Add keywords field and helpers to Card dataclass`

### Phase 1: Evasion Keywords

- [x] **Flying / Reach**
  - In `combat.py`, modify blocker legality check: a creature with FLYING can only be blocked by creatures with FLYING or REACH
  - Test: creature with Flying attacks, creature without Flying/Reach cannot block it
  - Test: creature with Flying attacks, creature with Reach CAN block it
  - Test: creature with Flying attacks, creature with Flying CAN block it
  - Test: creature WITHOUT Flying can be blocked normally
  - Commit: `[W1] Implement Flying/Reach evasion in combat`

- [x] **Menace**
  - A creature with MENACE can only be blocked by 2 or more creatures
  - Modify blocker validation in `combat.py`: if attacker has MENACE, require >= 2 blockers assigned
  - Test: creature with Menace attacks, single blocker is rejected
  - Test: creature with Menace attacks, two blockers are accepted
  - Test: creature without Menace can be blocked by one creature
  - Commit: `[W1] Implement Menace (requires 2+ blockers)`

- [x] **Defender**
  - A creature with DEFENDER cannot be declared as an attacker
  - Modify attacker declaration in `combat.py` or `action.py`: reject creatures with DEFENDER
  - Test: creature with Defender cannot attack
  - Test: creature with Defender CAN block
  - Commit: `[W1] Implement Defender (cannot attack)`

### Phase 2: Damage Keywords

- [x] **First Strike / Double Strike**
  - Combat damage now has TWO steps: first-strike damage, then regular damage
  - In `combat.py`, split `resolve_combat_damage()` into two passes:
    1. First-strike damage step: only creatures with FIRST_STRIKE or DOUBLE_STRIKE deal damage
    2. Regular damage step: creatures without FIRST_STRIKE deal damage (plus DOUBLE_STRIKE creatures deal damage again)
  - After first-strike damage, run SBAs (creatures with lethal damage die before regular damage)
  - Test: first strike creature kills blocker before it deals damage back
  - Test: double strike creature deals damage in both steps
  - Test: creatures without first strike deal damage in regular step only
  - Test: first strike creature blocked by regular creature - blocker dies before dealing damage
  - Commit: `[W1] Implement First Strike / Double Strike combat damage`

- [x] **Trample**
  - When a creature with TRAMPLE is blocked, after assigning lethal damage to all blockers, excess damage is dealt to the defending player
  - Modify damage assignment in `combat.py`: if attacker has TRAMPLE, calculate excess
  - Test: 5/5 trampler blocked by 2/2, defending player takes 3
  - Test: 5/5 trampler blocked by two 2/2s, defending player takes 1
  - Test: 5/5 trampler blocked by 5/5, defending player takes 0
  - Test: non-trampler blocked by 2/2 does NOT deal excess to player
  - Commit: `[W1] Implement Trample (excess damage to player)`

- [x] **Deathtouch**
  - Any amount of damage (>= 1) from a creature with DEATHTOUCH is considered lethal for SBAs
  - Modify `state_based.py`: when checking lethal damage, if damage source has DEATHTOUCH, 1 damage = lethal
  - For trample interaction: only 1 damage needs to be assigned to each blocker if attacker has deathtouch
  - Test: 1/1 deathtouch creature kills 5/5 creature
  - Test: deathtouch creature's 1 damage is lethal
  - Test: deathtouch + trample: assign 1 to each blocker, rest to player
  - Commit: `[W1] Implement Deathtouch (any damage = lethal)`

### Phase 3: Attack Keywords

- [x] **Vigilance**
  - Creatures with VIGILANCE do not tap when declared as attackers
  - Modify attacker declaration in `combat.py`: skip tapping if creature has VIGILANCE
  - Test: creature with Vigilance attacks and remains untapped
  - Test: creature without Vigilance attacks and becomes tapped
  - Commit: `[W1] Implement Vigilance (don't tap on attack)`

### Phase 4: Final Verification

- [x] **Run full test suite and ensure everything passes**
  - `cd python && python -m pytest tests/ -v`
  - Fix any regressions
  - Commit any fixes: `[W1] Fix test regressions`

- [x] **Update this PLAN.md** - check off all completed tasks

- [x] **Notify PM**: Branch is ready for merge

---

## Notes
- You are the FIRST to merge. Your keywords infrastructure is needed by W2, W3, W4.
- Keep the keywords field generic - just a `Set[str]`. Other workers will add their own keyword checks.
- Do NOT modify `game_action_util.py` or `trigger.py` - those belong to W4.
- If you need to modify `state_based.py` (for deathtouch), keep changes minimal and additive.
