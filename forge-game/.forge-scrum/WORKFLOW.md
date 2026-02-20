# Forge-Game SCRUM Workflow

## Roles

| Role | Tab | Branch Pattern | Worktree Dir |
|------|-----|----------------|--------------|
| PM | master terminal | `master` | `forge-game/` (main repo) |
| Worker 1 | "you are W1" | `w1/sprint-N/feature-name` | `forge-game-w1/` |
| Worker 2 | "you are W2" | `w2/sprint-N/feature-name` | `forge-game-w2/` |
| Worker 3 | "you are W3" | `w3/sprint-N/feature-name` | `forge-game-w3/` |
| Worker 4 | "you are W4" | `w4/sprint-N/feature-name` | `forge-game-w4/` |

## Git Workflow

### Setup (PM runs once)
```bash
cd ~/forge/forge-game
bash .forge-scrum/setup-worktrees.sh
```

### Worker Flow
1. Read your PLAN.md: `.forge-scrum/workers/wN/PLAN.md`
2. Check off tasks as you complete them (change `[ ]` to `[x]`)
3. Write tests FIRST (TDD), then implement
4. Run tests frequently: `cd python && python -m pytest tests/ -v`
5. Commit often with descriptive messages prefixed with your worker ID:
   ```
   [W1] Add Flying/Reach keyword to combat system
   [W1] Add tests for Flying evasion in combat
   ```
6. When your plan is complete, push your branch and notify PM

### PM Flow
1. Monitor worker progress by reading their PLAN.md files in each worktree
2. When a worker completes their plan, review and merge to master:
   ```bash
   cd ~/forge/forge-game
   git merge --no-ff w1/sprint-2/event-triggers
   ```
3. Run full test suite after each merge
4. Update SPRINT.md to mark workstreams complete
5. If merge conflicts arise, coordinate with affected workers
6. After all Sprint 2 workers merge, create new worktree branches for Sprint 3

### Branch Naming
```
w{N}/sprint-{S}/{feature-slug}
```
Examples:
- `w1/sprint-2/event-triggers`
- `w2/sprint-2/named-mechanics-1`
- `w3/sprint-2/named-mechanics-2`
- `w4/sprint-2/kicker-x-costs`

### Commit Message Format
```
[W{N}] Short description of change

Optional longer explanation.
```

### Test Conventions
- Each worker creates their own test file(s) to minimize merge conflicts
- Worker 1: `tests/test_triggers.py`
- Worker 2: `tests/test_named_mechanics_1.py`
- Worker 3: `tests/test_named_mechanics_2.py`
- Worker 4: `tests/test_kicker_x_costs.py`
- After merge, PM runs ALL tests to catch integration issues

### File Ownership — Sprint 2 (minimize conflicts)

| File | Primary Owner | May Touch |
|------|--------------|-----------|
| `events.py` | W1 (expand EventType) | — |
| `trigger.py` | W1 (enhancements) | — |
| `action.py` | W1 (emit events in zone changes, combat, damage) | W3 (cast from graveyard), W4 (kicker cost payment) |
| `player.py` | W1 (emit life events) | W4 (stun counters in untap_step) |
| `game.py` | W1 (emit new events) | W3 (flashback casting check in _can_cast_card), W4 (X cost in _can_cast_card) |
| `game_action_util.py` | W2 (Prowess/Landfall/Raid templates) | W1 (trigger test cards), W3 (flashback/Threshold/Morbid), W4 (kicker/X cost card effects) |
| `card.py` | W4 (-1/-1 counters, kicker_cost, x_value) | W3 (flashback_cost field) |
| `mana.py` | W4 (X cost parsing) | — |
| `state_based.py` | W4 (-1/-1 counter check, counter annihilation) | — |
| `static_effects.py` | W3 (Threshold continuous effects) | — |

### Conflict Resolution Rules
1. If two workers need to modify the same file, coordinate via PM
2. The "Primary Owner" makes structural changes; others add to existing structures
3. W1 MUST merge first in Sprint 2 (sets up expanded events that others depend on)
4. Merge order: W1 -> W2 -> W3 -> W4 (each builds on previous)
5. W2/W3 can develop in parallel using existing CARD_MOVED/CARD_CAST events

### Context Management (Reduce Token Usage)

Workers run in long sessions. Follow these rules to keep context lean and avoid wasting tokens:

1. **One task at a time** — Focus on a single PLAN.md task. Don't read ahead or explore unrelated code.
2. **`/compact` after each commit** — After committing a completed task, run `/compact` before starting the next one. This clears accumulated context from the previous task.
3. **Re-read files from disk** — After `/compact`, re-read any files you need from disk. Don't rely on stale context from before the compact.
4. **Only read what you need** — Use targeted `Grep`/`Glob` searches instead of reading entire files. Only read your Primary Files and Test Files unless a specific task requires others.
5. **Keep commits atomic** — One task = one commit. Don't batch multiple tasks into a single commit.
6. **Don't read CLAUDE.md repeatedly** — Read it once during onboarding. It's already loaded as project context.
7. **Skip the Java reference** — Don't explore `src/main/java/` unless your task specifically says to consult the Java implementation.

**Typical task cycle:**
```
1. Read the next unchecked task in PLAN.md
2. Read only the files needed for that task
3. Write test → implement → verify
4. Commit with [WN] prefix
5. Check off task in PLAN.md
6. Run /compact
7. Repeat from step 1
```

### Definition of Done
- [ ] All new code has tests that pass
- [ ] Existing tests still pass (`python -m pytest tests/ -v`)
- [ ] PLAN.md tasks are checked off
- [ ] Code is committed with proper prefix
- [ ] Branch is pushed and ready for merge
