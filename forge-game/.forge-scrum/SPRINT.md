# Sprint Board

## Current Sprint: Sprint 3 - Card Script Engine (Forge-Compatible)

**Goal:** Build a Forge-compatible card script parser and execution engine so we can directly download and use Forge's 18,000+ `.txt` card scripts. Target: 100+ MTG Foundations cards playable from scripts.
**Merge Order:** W1 -> W2 -> W3 -> W4 (W1 builds parser that W2/W3 consume; W4 validates everything)

| Worker | Workstream | Branch | Status | Notes |
|--------|-----------|--------|--------|-------|
| W1 | Card Script Parser + Card Database | `w1/sprint-3/card-script-parser` | MERGED | Parse Forge `.txt` format, CardScript dataclasses, CardDatabase, SVar resolution |
| W2 | Ability Engine (SP$/AB$/DB$) | `w2/sprint-3/ability-engine` | MERGED | ApiType enum, 20+ effect handlers (DealDamage, Pump, GainLife, etc.), Cost$ parsing |
| W3 | Trigger + Static + Filter Parsing | `w3/sprint-3/trigger-static-parser` | MERGED | ValidCard$ filters, T: → Trigger, S: → StaticEffect, R: → ReplacementEffect |
| W4 | Card Library + Integration Testing | `w4/sprint-3/card-library` | MERGED | 504 MTG Foundations scripts, token system, coverage analysis (75.7%), 75 integration tests |

### Architecture

New `card_script/` package under `forge2p/`:
```
forge2p/card_script/
├── __init__.py              # W1
├── parser.py                # W1: Parse .txt → CardScript objects
├── card_database.py         # W1: Load cards from folder, lookup by name
├── api_types.py             # W2: ApiType enum (DealDamage, Pump, etc.)
├── ability_engine.py        # W2: Execute parsed abilities against game state
├── filters.py               # W3: ValidCard$/ValidTgts$ filter parsing
├── trigger_parser.py        # W3: T: lines → Trigger registration
├── static_parser.py         # W3: S: lines → StaticEffect registration
├── token_scripts.py         # W4: Token creation from script names
└── card_library.py          # W4: Library utilities
```

### Dependencies
```
W1 (parser + data structures) ──provides──> ParsedAbility, ParsedTrigger, CardScript
  ├── W2 (ability engine) uses ParsedAbility to execute effects
  ├── W3 (trigger/static parser) uses ParsedTrigger/ParsedStatic to register with engine
  └── W4 (card library) uses CardDatabase to load and validate scripts

W2 and W3 can develop in parallel (different subsystems)
W4 depends on W1+W2+W3 for full integration (but can download scripts independently)

Merge order: W1 → W2 → W3 → W4
```

### Merge Checklist
- [x] W1 merged to master (398 tests passing)
- [x] W2 merged to master (444 tests passing)
- [x] W3 merged to master (521 tests passing)
- [x] W4 merged to master (596 tests passing)
- [x] Integration tests pass across all merged features
- [x] Coverage report: 383/506 cards supported (75.7%)

---

## Completed Sprints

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
