# Sprint Board

## Current Sprint: Sprint 4 - Coverage Gap Closure (COMPLETED)

**Goal:** Close the remaining 123-card coverage gap from Sprint 3 (75.7% → 100%). Implement replacement effects, modal spells, library search, delayed triggers, spell copying, and missing keywords/statics.
**Merge Order:** W1 -> W2 -> W3 -> W4
**Starting Tests:** 596
**Final Tests:** 813

| Worker | Workstream | Branch | Status | Notes |
|--------|-----------|--------|--------|-------|
| W1 | Replacement Effects + Enters-Tapped Lands | `w1/sprint-4/replacement-effects` | MERGED | R: line execution, Event$ Moved/DamageDone, ETB tapped (guildgates, gainlands, temples), zone redirections, conditional replacements (51 new tests) |
| W2 | Modal Spells (Charm) + Choice APIs | `w2/sprint-4/charm-choice-apis` | MERGED | Charm handler + SELECT_CHARM_MODE RL integration, ChooseType/Color/Card/Player, Branch, GenericChoice (55 new tests) |
| W3 | Library Search (Dig) + Surveil | `w3/sprint-4/dig-surveil` | MERGED | Dig/DigUntil/Surveil/Play/PeekAndReveal/TwoPiles + SELECT_DIG_CARD RL integration (33 new tests) |
| W4 | Delayed Triggers + Copy + Misc APIs + Keywords | `w4/sprint-4/delayed-copy-misc` | MERGED | DelayedTrigger, CopySpellAbility, MultiplyCounter, Affinity, Crew, Protection, 15+ new ApiTypes, 100% coverage (78 new tests) |

### Merge Checklist
- [x] W1 merged to master (647 tests passing)
- [x] W2 merged to master (702 tests passing)
- [x] W3 merged to master (735 tests passing)
- [x] W4 merged to master (813 tests passing)
- [x] Integration tests pass across all merged features
- [x] Final coverage: 528/528 MTG Foundations cards (100%)

---

## Completed Sprints

### Sprint 4 — Coverage Gap Closure (COMPLETED)

**Goal:** Close remaining coverage gaps from Sprint 3.
**Result:** 813/813 tests passing. All 4 workstreams merged successfully. 100% MTG Foundations card coverage achieved (528/528 cards).

| Worker | Workstream | Branch | Status | Notes |
|--------|-----------|--------|--------|-------|
| W1 | Replacement Effects + Enters-Tapped Lands | `w1/sprint-4/replacement-effects` | MERGED | R: line parser, ETB tapped lands/creatures, damage doubling, zone redirections (51 new tests) |
| W2 | Modal Spells (Charm) + Choice APIs | `w2/sprint-4/charm-choice-apis` | MERGED | Charm + 6 Choice APIs, SELECT_CHARM_MODE RL integration (55 new tests) |
| W3 | Library Search (Dig) + Surveil | `w3/sprint-4/dig-surveil` | MERGED | Dig/DigUntil/Surveil/Play/PeekAndReveal/TwoPiles, SELECT_DIG_CARD RL integration (33 new tests) |
| W4 | Delayed Triggers + Copy + Misc APIs + Keywords | `w4/sprint-4/delayed-copy-misc` | MERGED | DelayedTrigger, CopySpell, 15+ new ApiTypes, Affinity/Crew/Protection keywords (78 new tests) |

### Sprint 3 — Card Script Engine (COMPLETED)

**Goal:** Build a Forge-compatible card script parser and execution engine.
**Result:** 596/596 tests passing. All 4 workstreams merged successfully. 504 MTG Foundations card scripts downloaded, 75.7% coverage.

| Worker | Workstream | Branch | Status | Notes |
|--------|-----------|--------|--------|-------|
| W1 | Card Script Parser + Card Database | `w1/sprint-3/card-script-parser` | MERGED | Forge .txt parser, CardScript dataclasses, CardDatabase, Game integration (86 new tests) |
| W2 | Ability Engine (SP$/AB$/DB$) | `w2/sprint-3/ability-engine` | MERGED | ApiType enum, 20+ handlers, SubAbility chaining, Cost$ parsing (46 new tests) |
| W3 | Trigger + Static + Filter Parsing | `w3/sprint-3/trigger-static-parser` | MERGED | ValidCard$ filters, trigger/static/replacement parsers, action.py integration (77 new tests) |
| W4 | Card Library + Integration Testing | `w4/sprint-3/card-library` | MERGED | 504 card scripts, token system, coverage analysis, migration tests (75 new tests) |

### Sprint 2 — Triggers + Named Mechanics (COMPLETED)

**Goal:** Expand the event/trigger infrastructure and add named mechanics.
**Result:** 312/312 tests passing. All 4 workstreams merged successfully.

| Worker | Workstream | Branch | Status | Notes |
|--------|-----------|--------|--------|-------|
| W1 | Event System + Core Triggers | `w1/sprint-2/event-triggers` | MERGED | 10 new EventTypes, emit at correct points, Soul Warden/Blood Artist/Firebrand Archer trigger cards |
| W2 | Landfall + Prowess + Raid | `w2/sprint-2/named-mechanics-1` | MERGED | attacked-this-turn flag, Landfall/Prowess/Raid mechanics with test cards |
| W3 | Threshold + Morbid + Flashback | `w3/sprint-2/named-mechanics-2` | MERGED | Threshold/Morbid conditions, creature-died tracking, Flashback + AlternateCost framework |
| W4 | Kicker + X Costs + Counters | `w4/sprint-2/kicker-x-costs` | MERGED | Kicker/X costs in mana system, stun counters, -1/-1 counters |

### Sprint 1 — Core Mechanics (COMPLETED)

**Goal:** Implement core keyword abilities, new card types, and effects library in parallel.
**Result:** 171/171 tests passing. All 4 workstreams merged successfully.

| Worker | Workstream | Branch | Status | Notes |
|--------|-----------|--------|--------|-------|
| W1 | Combat Keywords | `w1/sprint-1/combat-keywords` | MERGED | Keywords infra + Flying/Reach/Menace/Defender/First Strike/Double Strike/Trample/Deathtouch/Vigilance |
| W2 | Non-Combat Keywords | `w2/sprint-1/noncombat-keywords-dev` | MERGED | Haste/Flash/Hexproof/Ward/Indestructible/Lifelink/Enters-Tapped/Temporary Effects |
| W3 | Enchantments + Artifacts | `w3/sprint-1/enchantments-artifacts` | MERGED | Enchantments/Auras/Artifacts/Equipment/Treasure/Food tokens |
| W4 | Effects + Tokens | `w4/sprint-1/effects-tokens` | MERGED | Token framework/Destroy/Exile/Bounce/Sacrifice/Fight/Counterspells/Draw/Scry/Mill/Pump/Life effects |
