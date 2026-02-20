# Worker 2 (W2) - Sprint 1: Non-Combat Keywords + Game Rules

**Branch:** `w2/sprint-1/noncombat-keywords`
**Worktree:** `~/forge/forge-game-w2/`
**Primary Files:** `game.py`, `action.py`, `state_based.py`
**Test Files:** `tests/test_keywords_noncombat.py`

## Onboarding

When user says "you are W2":
1. Read this file to know your tasks
2. Read `CLAUDE.md` for project context
3. Read `.forge-scrum/WORKFLOW.md` for git conventions
4. Check your branch: should be on `w2/sprint-1/noncombat-keywords`
5. Start working on the next unchecked task below
6. Use TDD: write test first, then implement, then verify
7. Commit with prefix `[W2]` after each completed task
8. Run `cd python && python -m pytest tests/ -v` before each commit

**IMPORTANT:** W1 is adding a `keywords: Set[str]` field to Card. You should use the same pattern:
- `card.has_keyword("HASTE")`, `card.has_keyword("FLASH")`, etc.
- If W1 hasn't merged yet, add the keywords field yourself (it will merge cleanly since it's the same addition)
- Or create your own temporary helper until merge

---

## Tasks

### Phase 1: Casting Timing Keywords

- [x] **Haste (full implementation)**
  - Currently haste is partially hacked in spell resolution. Refactor to use the keywords system.
  - A creature with HASTE keyword is not affected by summoning sickness
  - Modify summoning sickness check: if `card.has_keyword("HASTE")`, can attack/activate immediately
  - Remove any existing haste hacks in spell resolution
  - Test: creature with Haste can attack the turn it enters
  - Test: creature without Haste cannot attack the turn it enters
  - Test: creature with Haste can use tap abilities the turn it enters
  - Commit: `[W2] Implement Haste keyword properly`

- [x] **Flash**
  - A permanent with FLASH can be cast any time you could cast an instant
  - Modify casting validation in `game.py` or `action.py`: if card has FLASH keyword, it bypasses sorcery-speed restriction
  - This applies to creatures, enchantments, artifacts - any permanent type
  - Test: creature with Flash can be cast during opponent's turn
  - Test: creature with Flash can be cast during combat
  - Test: creature without Flash can only be cast at sorcery speed
  - Commit: `[W2] Implement Flash (cast permanents at instant speed)`

### Phase 2: Protection Keywords

- [x] **Hexproof**
  - A permanent with HEXPROOF cannot be the target of spells or abilities controlled by opponents
  - Modify targeting validation in `action.py` or `game.py`: when generating valid targets, exclude opponent's permanents with HEXPROOF
  - The controller CAN still target their own hexproof permanent
  - Test: opponent cannot target creature with Hexproof
  - Test: controller CAN target their own creature with Hexproof
  - Test: hexproof does NOT prevent non-targeted effects (board wipes)
  - Commit: `[W2] Implement Hexproof (can't be targeted by opponents)`

- [x] **Ward N**
  - When a permanent with WARD is targeted by a spell or ability an opponent controls, counter that spell unless they pay N additional mana
  - This is a triggered ability on being targeted
  - For now, implement as: when opponent targets a ward creature, the spell is automatically countered (simplified - no mana payment option in current UI)
  - OR implement with a choice if the action system supports it
  - Test: opponent targets creature with Ward, spell is countered (if they can't pay)
  - Test: own spells targeting own Ward creature are NOT affected
  - Commit: `[W2] Implement Ward (counter opponent's targeting unless pay)`

- [x] **Indestructible**
  - A permanent with INDESTRUCTIBLE cannot be destroyed by "destroy" effects or by lethal damage
  - Modify `state_based.py`: when checking lethal damage, skip creatures with INDESTRUCTIBLE
  - Modify destroy effects: skip permanents with INDESTRUCTIBLE
  - Indestructible creatures CAN still be exiled, bounced, sacrificed, or get -X/-X to 0 toughness
  - Test: indestructible creature survives lethal damage
  - Test: indestructible creature survives "destroy" effects
  - Test: indestructible creature dies to -X/-X reducing toughness to 0
  - Test: indestructible creature can still be exiled
  - Commit: `[W2] Implement Indestructible`

### Phase 3: Damage Keywords

- [x] **Lifelink**
  - When a creature with LIFELINK deals damage, its controller gains that much life
  - Modify combat damage resolution: after damage is dealt, if source has LIFELINK, gain life
  - This applies to ALL damage (combat and non-combat, e.g., activated abilities)
  - Test: lifelink creature deals 3 combat damage, controller gains 3 life
  - Test: lifelink creature blocked and deals damage, controller gains life
  - Test: multiple lifelink creatures attacking, controller gains correct total
  - Commit: `[W2] Implement Lifelink (gain life equal to damage dealt)`

### Phase 4: Enter-Tapped Mechanic

- [x] **Enters-tapped**
  - Some permanents enter the battlefield tapped (e.g., Gruul Guildgate)
  - Add `enters_tapped: bool = False` to Card or handle via ETB effect
  - When a card with this flag enters the battlefield, it's immediately tapped
  - Test: land with enters_tapped enters battlefield tapped
  - Test: creature with enters_tapped enters battlefield tapped (and has summoning sickness)
  - Test: normal card enters battlefield untapped
  - Commit: `[W2] Implement enters-tapped mechanic`

### Phase 5: Temporary Effects Cleanup

- [x] **End-of-turn effect removal**
  - Many effects last "until end of turn" (e.g., +3/+3 from Giant Growth should be temporary)
  - Add a system for tracking temporary effects with expiry
  - Add `temporary_effects: List[TemporaryEffect]` to Card or Game
  - At CLEANUP phase, remove all "until end of turn" effects
  - Implement `TemporaryEffect` dataclass: `power_mod`, `toughness_mod`, `keywords_granted`, `expires_at_cleanup`
  - Test: temporary +3/+3 goes away at end of turn
  - Test: temporary keyword grant (e.g., flying) goes away at end of turn
  - Test: permanent effects (counters) do NOT go away
  - Commit: `[W2] Implement temporary effects with end-of-turn cleanup`

### Phase 6: Final Verification

- [x] **Run full test suite and ensure everything passes**
  - `cd python && python -m pytest tests/ -v`
  - Fix any regressions
  - Commit any fixes: `[W2] Fix test regressions`

- [x] **Update this PLAN.md** - check off all completed tasks

- [x] **Notify PM**: Branch is ready for merge

---

## Notes
- You merge SECOND (after W1). Resolve any conflicts with W1's keywords changes.
- Your targeting restriction work (Hexproof, Ward) sets the foundation for W3's Aura targeting.
- Do NOT modify `combat.py` unless absolutely necessary for Lifelink - coordinate with W1.
- The temporary effects system is critical for Sprint 2 (Prowess gives +1/+1 until EOT).
- Giant Growth is currently a PERMANENT +3/+3 in the codebase - your temp effects system should fix this.
