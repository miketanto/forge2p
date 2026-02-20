# Worker 4 (W4) - Sprint 1: Effects Library + Token System

**Branch:** `w4/sprint-1/effects-tokens`
**Worktree:** `~/forge/forge-game-w4/`
**Primary Files:** `game_action_util.py`, `game.py`, `events.py`, `trigger.py`
**Test Files:** `tests/test_effects.py`, `tests/test_tokens.py`

## Onboarding

When user says "you are W4":
1. Read this file to know your tasks
2. Read `CLAUDE.md` for project context
3. Read `.forge-scrum/WORKFLOW.md` for git conventions
4. Check your branch: should be on `w4/sprint-1/effects-tokens`
5. Start working on the next unchecked task below
6. Use TDD: write test first, then implement, then verify
7. Commit with prefix `[W4]` after each completed task
8. Run `cd python && python -m pytest tests/ -v` before each commit

---

## Tasks

### Phase 1: Token Creation Framework

- [x] **Token infrastructure**
  - Add `is_token: bool = False` to Card dataclass
  - Create a token factory function: `create_token(name, types, power, toughness, keywords=None, controller=player) -> Card`
  - Tokens are cards that enter the battlefield directly (not cast from hand)
  - Tokens that leave the battlefield cease to exist (don't go to graveyard/hand - or go briefly then vanish)
  - Add token cleanup to state-based actions: tokens in non-battlefield zones are removed from game
  - Test: create a token, it appears on the battlefield
  - Test: token that dies is removed from game (not in graveyard permanently)
  - Commit: `[W4] Add token creation framework and token cleanup SBA`

- [x] **Creature token templates**
  - Create helper functions for common tokens:
    - `create_goblin_token(controller)` → 1/1 red Goblin creature token
    - `create_soldier_token(controller)` → 1/1 white Soldier creature token
    - `create_cat_token(controller)` → 1/1 white Cat creature token with lifelink
    - `create_beast_token(controller)` → 3/3 green Beast creature token
    - `create_spirit_token(controller)` → 1/1 white Spirit creature token with flying
  - Tokens have summoning sickness (can't attack the turn they're created)
  - Test: create Goblin token, verify it's a 1/1 creature
  - Test: token has summoning sickness
  - Commit: `[W4] Add common creature token templates`

### Phase 2: Removal Effects

- [x] **Destroy target creature**
  - Register effect: target creature is destroyed (moved to graveyard)
  - Respect Indestructible (if W2 has implemented it - otherwise add a TODO)
  - Register cards: Murder ({1BB} destroy target creature), Doom Blade ({1B} destroy target nonblack creature)
  - Test: destroy effect moves creature to graveyard
  - Test: destroy effect does nothing to indestructible creature (if available)
  - Commit: `[W4] Implement destroy target creature effect`

- [x] **Destroy target artifact/enchantment** (destroy_permanent function created; Disenchant/Broken Wings cards deferred to after W3 merge)
  - Register effect: destroy target artifact, destroy target enchantment, or "destroy target artifact or enchantment"
  - Register cards: Disenchant ({1W} destroy target artifact or enchantment), Broken Wings ({2G} destroy artifact, enchantment, or creature with flying)
  - Test: destroy artifact removes it from battlefield
  - Test: destroy enchantment removes it from battlefield
  - Commit: `[W4] Implement destroy artifact/enchantment effects`

- [x] **Exile target**
  - Move target permanent to exile zone
  - Register cards: Swords to Plowshares ({W} exile target creature, controller gains life equal to its power)
  - Exile bypasses indestructible
  - Test: exile moves creature to exile zone
  - Test: exile works on indestructible creatures
  - Commit: `[W4] Implement exile target effect`

- [x] **Bounce (return to hand)**
  - Return target permanent to its owner's hand
  - Register cards: Unsummon ({U} return target creature to owner's hand), Into the Roil ({1U} return target nonland permanent)
  - Test: bounce moves creature from battlefield to hand
  - Test: bounce removes any auras/equipment attachments
  - Commit: `[W4] Implement bounce (return to hand) effect`

- [x] **Sacrifice**
  - Owner of a permanent puts it into their graveyard (not "destroy" - bypasses indestructible)
  - Can be a cost ("Sacrifice a creature: ...") or an effect ("Each player sacrifices a creature")
  - Sacrifice as cost: player chooses which permanent to sacrifice
  - Test: sacrifice moves permanent to graveyard
  - Test: sacrifice bypasses indestructible
  - Commit: `[W4] Implement sacrifice mechanic`

- [x] **Fight / Bite**
  - Fight: two creatures deal damage to each other equal to their power
  - Bite (one-sided): your creature deals damage equal to its power to target creature
  - Register cards: Bite Down ({1G} your creature deals damage equal to its power to target creature)
  - Test: fight - both creatures deal damage to each other
  - Test: fight - creature with 4 power kills creature with 3 toughness
  - Test: bite - only your creature deals damage
  - Commit: `[W4] Implement fight and bite mechanics`

### Phase 3: Card Advantage Effects

- [x] **Draw cards (expand)**
  - Already have Divination (draw 2). Add more patterns:
  - Draw N cards effect
  - "Target player draws N cards"
  - Register cards: Opt ({U} scry 1, draw 1), Think Twice ({1U} draw 1, flashback {2U} - just the draw part for now)
  - Test: draw effect adds cards from library to hand
  - Test: drawing from empty library doesn't crash (should be a loss condition)
  - Commit: `[W4] Expand draw card effects`

- [x] **Scry N**
  - Look at top N cards of library, put any number on top in any order and rest on bottom in any order
  - Simplified version for RL: Scry 1 = look at top card, choose to keep on top or put on bottom
  - For Scry N > 1: simplified as look at N, auto-sort (keep best on top) since RL can't easily handle complex reordering
  - Test: scry 1 allows keeping card on top
  - Test: scry 1 allows putting card on bottom
  - Commit: `[W4] Implement Scry mechanic`

- [x] **Discard effects**
  - "Target player discards a card" - opponent reveals hand, you choose OR they choose randomly
  - "Each opponent discards a card" - each opponent discards
  - Targeted discard (Duress): reveal hand, choose noncreature/nonland card
  - Register cards: Duress ({B} target opponent reveals hand, you choose noncreature/nonland, they discard)
  - Test: discard removes card from hand to graveyard
  - Test: Duress-style targeted discard
  - Commit: `[W4] Implement discard effects`

- [x] **Mill**
  - "Mill N" = put top N cards from library into graveyard
  - Test: mill puts cards from library to graveyard
  - Test: milling entire library sets up for loss condition
  - Commit: `[W4] Implement mill mechanic`

### Phase 4: Pump and Utility Effects

- [x] **Temporary pump (+X/+X until end of turn)** (pump_creature implemented; EOT cleanup deferred to W2's temp effects system)
  - Modify creature's power and toughness temporarily
  - If W2's temporary effects system exists, use it. Otherwise, implement a basic version.
  - Fix Giant Growth to be temporary instead of permanent
  - Register cards: Giant Growth ({G} +3/+3 until EOT), Sure Strike ({1R} +3/+0 and first strike until EOT)
  - Test: pump effect increases P/T
  - Test: pump effect wears off at end of turn
  - Commit: `[W4] Implement temporary pump effects (+X/+X until EOT)`

- [ ] **Give keyword until end of turn** (deferred - needs W1/W2 keyword system)
  - Temporarily grant a keyword to a creature
  - Register cards: Crash Through ({R} creatures you control gain trample until EOT, draw a card)
  - Uses temporary effects system
  - Test: creature gains keyword until end of turn
  - Test: keyword goes away at cleanup
  - Commit: `[W4] Implement temporary keyword granting`

- [x] **Direct life gain / life loss**
  - "You gain N life" / "Target player loses N life"
  - Drain: "Target opponent loses N life, you gain N life"
  - Register cards: Vampire Spawn ETB ({2B} 2/3, ETB: each opponent loses 2 life, you gain 2 life)
  - Test: life gain increases player life total
  - Test: life loss decreases player life total
  - Test: drain does both
  - Commit: `[W4] Implement direct life gain/loss effects`

### Phase 5: Counterspells

- [x] **Counter target spell**
  - When cast, target a spell on the stack. That spell is removed from the stack and put into its owner's graveyard without resolving.
  - Register cards: Cancel ({1UU} counter target spell), Negate ({1U} counter target noncreature spell)
  - This requires the stack to be targetable
  - Test: counter removes spell from stack to graveyard
  - Test: countered spell does not resolve
  - Test: Negate can't counter creature spells
  - Commit: `[W4] Implement counterspell effects`

### Phase 6: Final Verification

- [x] **Run full test suite and ensure everything passes** (70 passed, 6 pre-existing failures unrelated to W4)
  - `cd python && python -m pytest tests/ -v`
  - Fix any regressions
  - Commit any fixes: `[W4] Fix test regressions`

- [x] **Update this PLAN.md** - check off all completed tasks

- [x] **Notify PM**: Branch is ready for merge

---

## Notes
- You merge LAST (after W1, W2, W3). Your effects integrate with all their work.
- `game_action_util.py` is your PRIMARY file. You own the effect registry.
- Coordinate with W3 on token creation - they need Treasure and Food tokens, you build the framework.
- Coordinate with W2 on temporary effects - they're building the cleanup system, you create temp pump effects.
- If W2's temp effects system isn't ready, build a minimal version that hooks into cleanup.
- The counterspell system is complex - if you run out of time, mark it as incomplete and move on. It can be done in Sprint 2.
- For effects that check Indestructible or keywords, add the check but don't fail if the keyword system isn't merged yet. Use `hasattr` or `getattr` with defaults.
