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
   git merge --no-ff w1/sprint-1/combat-keywords
   ```
3. Run full test suite after each merge
4. Update SPRINT.md to mark workstreams complete
5. If merge conflicts arise, coordinate with affected workers
6. After all Sprint 1 workers merge, create new worktree branches for Sprint 2

### Branch Naming
```
w{N}/sprint-{S}/{feature-slug}
```
Examples:
- `w1/sprint-1/combat-keywords`
- `w2/sprint-1/noncombat-keywords`
- `w3/sprint-1/enchantments-artifacts`
- `w4/sprint-1/effects-tokens`

### Commit Message Format
```
[W{N}] Short description of change

Optional longer explanation.
```

### Test Conventions
- Each worker creates their own test file(s) to minimize merge conflicts
- Worker 1: `tests/test_keywords_combat.py`
- Worker 2: `tests/test_keywords_noncombat.py`
- Worker 3: `tests/test_enchantments.py`, `tests/test_artifacts.py`
- Worker 4: `tests/test_effects.py`, `tests/test_tokens.py`
- After merge, PM runs ALL tests to catch integration issues

### File Ownership (minimize conflicts)

| File | Primary Owner | May Touch |
|------|--------------|-----------|
| `combat.py` | W1 | W2 (lifelink damage) |
| `card.py` | W1 (adds keywords field) | All (read-only after W1 sets up) |
| `game.py` | W2 (timing rules) | W3 (casting new types) |
| `action.py` | W2 (targeting) | W3 (equip action) |
| `state_based.py` | W2 (indestructible) | W1 (deathtouch) |
| `game_action_util.py` | W4 (effects) | W3 (enchantment effects) |
| `zone.py` | W3 (aura detach) | W4 (token cleanup) |
| `trigger.py` | W4 (expand system) | - |
| `events.py` | W4 (expand events) | - |
| `static_effects.py` | W3 (continuous effects) | - |

### Conflict Resolution Rules
1. If two workers need to modify the same file, coordinate via PM
2. The "Primary Owner" makes structural changes; others add to existing structures
3. W1 MUST merge first in Sprint 1 (sets up keywords field that others depend on)
4. Merge order: W1 -> W2 -> W3 -> W4 (each builds on previous)

### Definition of Done
- [ ] All new code has tests that pass
- [ ] Existing tests still pass (`python -m pytest tests/ -v`)
- [ ] PLAN.md tasks are checked off
- [ ] Code is committed with proper prefix
- [ ] Branch is pushed and ready for merge
