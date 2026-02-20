# Sprint Board

## Current Sprint: Sprint 1 - Core Mechanics

**Goal:** Implement core keyword abilities, new card types, and effects library in parallel.
**Merge Order:** W1 -> W2 -> W3 -> W4 (W1 sets up shared keywords infrastructure)

| Worker | Workstream | Branch | Status | Notes |
|--------|-----------|--------|--------|-------|
| W1 | Combat Keywords | `w1/sprint-1/combat-keywords` | NOT STARTED | Sets up keywords field - MUST merge first |
| W2 | Non-Combat Keywords | `w2/sprint-1/noncombat-keywords` | NOT STARTED | Depends on W1's keywords field at merge time |
| W3 | Enchantments + Artifacts | `w3/sprint-1/enchantments-artifacts` | NOT STARTED | New card types |
| W4 | Effects + Tokens | `w4/sprint-1/effects-tokens` | NOT STARTED | Effect registry expansion |

### Dependencies
```
W1 (keywords field on Card) ──merge──> W2, W3, W4 can merge after
W2 (targeting restrictions)  ──merge──> W3 (aura targeting)
No other hard dependencies during development (only at merge time)
```

### Merge Checklist
- [ ] W1 merged to master (full test suite passes)
- [ ] W2 merged to master (full test suite passes)
- [ ] W3 merged to master (full test suite passes)
- [ ] W4 merged to master (full test suite passes)
- [ ] Integration tests pass across all merged features
- [ ] Sprint 2 branches created from updated master

---

## Sprint 2: Triggers + Named Mechanics (UPCOMING)

| Worker | Workstream | Branch | Status |
|--------|-----------|--------|--------|
| W1 | Event System + Triggers | `w1/sprint-2/triggers` | BLOCKED (Sprint 1) |
| W2 | Landfall + Prowess + Raid | `w2/sprint-2/named-mechanics-1` | BLOCKED (Sprint 1) |
| W3 | Threshold + Morbid + Flashback | `w3/sprint-2/named-mechanics-2` | BLOCKED (Sprint 1) |
| W4 | Kicker + X Costs + Cleanup | `w4/sprint-2/named-mechanics-3` | BLOCKED (Sprint 1) |

---

## Sprint 3: Card Scripting (UPCOMING)

Card scripting for all 292 MTG Foundations cards. Details TBD after Sprint 2.

---

## Completed Sprints

(none yet)
