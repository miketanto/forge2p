# Sprint Board

## Current Sprint: Sprint 2 - Triggers + Named Mechanics

**Goal:** Expand the event/trigger infrastructure and add named mechanics (Landfall, Prowess, Flashback, Kicker, etc.) needed for MTG Foundations card scripting in Sprint 3.
**Merge Order:** W1 -> W2 -> W3 -> W4 (W1 builds expanded event system that W2/W3 depend on)

| Worker | Workstream | Branch | Status | Notes |
|--------|-----------|--------|--------|-------|
| W1 | Event System + Core Triggers | `w1/sprint-2/event-triggers` | MERGED | 10 new EventTypes, emit at correct points, Soul Warden/Blood Artist/Firebrand Archer trigger cards |
| W2 | Landfall + Prowess + Raid | `w2/sprint-2/named-mechanics-1` | MERGED | attacked-this-turn flag, Landfall/Prowess/Raid mechanics with test cards |
| W3 | Threshold + Morbid + Flashback | `w3/sprint-2/named-mechanics-2` | MERGED | Threshold/Morbid conditions, creature-died tracking, Flashback + AlternateCost framework |
| W4 | Kicker + X Costs + Counters | `w4/sprint-2/kicker-x-costs` | MERGED | Kicker/X costs in mana system, stun counters, -1/-1 counters |

### Dependencies
```
W1 (expanded events) ──merge──> W2, W3 can simplify conditions after
W2/W3 can develop in parallel using existing CARD_MOVED/CARD_CAST events
W4 is mostly independent (mana/counter changes)
Merge order: W1 → W2 → W3 → W4
```

### Merge Checklist
- [x] W1 merged to master (full test suite passes)
- [x] W2 merged to master (full test suite passes)
- [x] W3 merged to master (full test suite passes)
- [x] W4 merged to master (full test suite passes)
- [x] Integration tests pass across all merged features (312/312 passing)
- [ ] Sprint 3 branches created from updated master

---

## Sprint 3: Card Scripting (UPCOMING)

Card scripting for all 292 MTG Foundations cards. Details TBD after Sprint 2.

---

## Completed Sprints

### Sprint 1 — Core Mechanics (COMPLETED)

**Goal:** Implement core keyword abilities, new card types, and effects library in parallel.
**Result:** 171/171 tests passing. All 4 workstreams merged successfully.

| Worker | Workstream | Branch | Status | Notes |
|--------|-----------|--------|--------|-------|
| W1 | Combat Keywords | `w1/sprint-1/combat-keywords` | MERGED | Keywords infra + Flying/Reach/Menace/Defender/First Strike/Double Strike/Trample/Deathtouch/Vigilance |
| W2 | Non-Combat Keywords | `w2/sprint-1/noncombat-keywords-dev` | MERGED | Haste/Flash/Hexproof/Ward/Indestructible/Lifelink/Enters-Tapped/Temporary Effects |
| W3 | Enchantments + Artifacts | `w3/sprint-1/enchantments-artifacts` | MERGED | Enchantments/Auras/Artifacts/Equipment/Treasure/Food tokens |
| W4 | Effects + Tokens | `w4/sprint-1/effects-tokens` | MERGED | Token framework/Destroy/Exile/Bounce/Sacrifice/Fight/Counterspells/Draw/Scry/Mill/Pump/Life effects |
