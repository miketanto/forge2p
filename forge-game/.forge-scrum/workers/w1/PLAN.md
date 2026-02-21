# Worker 1 (W1) - Sprint 3: Card Script Parser + Card Database

**Branch:** `w1/sprint-3/card-script-parser`
**Worktree:** `~/forge/forge-game-w1/`
**Primary Files:** `forge2p/card_script/parser.py`, `forge2p/card_script/card_database.py`, `forge2p/card_script/__init__.py`
**Test Files:** `tests/test_card_script_parser.py`

## Onboarding

When user says "you are W1":
1. Read this file to know your tasks
2. Read `CLAUDE.md` for project context
3. Read `.forge-scrum/WORKFLOW.md` for git conventions
4. Check your branch: should be on `w1/sprint-3/card-script-parser`
5. Start working on the next unchecked task below
6. Use TDD: write test first, then implement, then verify
7. Commit with prefix `[W1]` after each completed task
8. Run `cd python && python -m pytest tests/ -v` before each commit
9. **Run `/compact` after each commit** to clear context before starting next task

**IMPORTANT:** You are the FIRST to merge in Sprint 3. W2 and W3 depend on your parser output data structures (`CardScript`, `ParsedAbility`, `ParsedTrigger`, etc.). Keep the interface stable and well-documented.

---

## Context

We are adopting Forge's exact card scripting format (`.txt` files) so we can download and use their 18,000+ card scripts directly. The format uses key-value lines:

```
Name:Lightning Bolt
ManaCost:R
Types:Instant
A:SP$ DealDamage | ValidTgts$ Any | NumDmg$ 3 | SpellDescription$ CARDNAME deals 3 damage to any target.
Oracle:Lightning Bolt deals 3 damage to any target.
```

Line prefixes: `A:` (abilities), `T:` (triggers), `S:` (statics), `R:` (replacements), `K:` (keywords), `SVar:` (string variables). Abilities use pipe-delimited params with `$` separators: `Key$ Value | Key2$ Value2`.

Your job: build the parser that reads these `.txt` files and produces structured Python objects. Also build the `CardDatabase` that manages a collection of parsed card scripts and creates `Card` instances for game use.

---

## Tasks

### Phase 1: CardScript Data Structures

- [x] **Create `python/src/forge2p/card_script/__init__.py`**
  - Empty init file to create the package

- [x] **Create `CardScript` and related dataclasses in `parser.py`**
  - `CardScript` — top-level parsed card: name, mana_cost, types, subtypes, pt, keywords, keyword_params, abilities, triggers, statics, replacements, svars, oracle, deck_has, loyalty
  - `ParsedAbility` — parsed A: line: record_type (SP/AB), api_type (DealDamage/Pump/etc), params dict
  - `ParsedTrigger` — parsed T: line: mode, params dict, execute (SVar name), description
  - `ParsedStatic` — parsed S: line: mode, params dict, description
  - `ParsedReplacement` — parsed R: line: event, params dict, description
  - All should be frozen dataclasses (immutable templates)
  - Write tests that construct each dataclass

> **After Phase 1:** Commit with `[W1]` prefix, run tests, then run `/compact` before continuing.

### Phase 2: Base Field Parser

- [x] **Parse header fields from `.txt` content**
  - `Name:` → `name: str`
  - `ManaCost:` → `mana_cost: Optional[str]` (space-separated shards like `3 W W`, or `no cost`)
  - `Types:` → split into `types: tuple[str, ...]` and `subtypes: tuple[str, ...]`
    - Type line format: `Types:Creature Human Wizard` → types=("Creature",), subtypes=("Human", "Wizard")
    - Known card types: Creature, Instant, Sorcery, Enchantment, Artifact, Land, Planeswalker
    - Known supertypes: Basic, Legendary, Snow
    - Everything after the card type(s) = subtypes
  - `PT:` → `pt: Optional[tuple[int, int]]` (parse "4/4" → (4, 4))
  - `Oracle:` → `oracle: str`
  - `Loyalty:` → `loyalty: Optional[int]`
  - `DeckHas:` → `deck_has: Optional[str]`
  - `DeckHints:` → `deck_hints: Optional[str]`
  - `Text:` → `text: Optional[str]`
  - Write tests parsing real Forge card scripts (Grizzly Bears, Serra Angel, Lightning Bolt)

> **After Phase 2:** Commit with `[W1]` prefix, run tests, then run `/compact` before continuing.

### Phase 3: Keyword Line Parser

- [x] **Parse K: lines**
  - Simple keywords: `K:Flying` → add "Flying" to keywords set
  - Parameterized keywords: `K:Kicker:R` → add "Kicker" to keywords, store `{"Kicker": "R"}` in keyword_params
  - Other parameterized: `K:Equip:1`, `K:Cycling:2`, `K:Enchant:Creature`, `K:Flashback:3 R R`
  - `K:Prowess` → add "Prowess" (our engine already handles this keyword)
  - Multiple K: lines per card (one keyword per line)
  - Write tests for Serra Angel (Flying + Vigilance), Monastery Swiftspear (Haste + Prowess), Goblin Bushwhacker (Kicker:R)

> **After Phase 3:** Commit with `[W1]` prefix, run tests, then run `/compact` before continuing.

### Phase 4: Ability Line Parser (A: lines)

- [x] **Parse A: lines into `ParsedAbility` objects**
  - Format: `A:SP$ DealDamage | ValidTgts$ Any | NumDmg$ 3 | SpellDescription$ ...`
  - Split on `|`, then split each part on `$` to get key-value pairs
  - First token determines record_type + api_type: `SP$ DealDamage` → record_type="SP", api_type="DealDamage"
  - Also handle `AB$ Mana` → record_type="AB", api_type="Mana"
  - Store all params in a dict: `{"ValidTgts": "Any", "NumDmg": "3", "SpellDescription": "..."}`
  - Multiple A: lines per card (multiple abilities)
  - Write tests for Lightning Bolt (SP$ DealDamage), Giant Growth (SP$ Pump), Llanowar Elves (AB$ Mana), Wrath of God (SP$ DestroyAll)

> **After Phase 4:** Commit with `[W1]` prefix, run tests, then run `/compact` before continuing.

### Phase 5: Trigger, Static, Replacement, and SVar Line Parsers

- [x] **Parse T: lines into `ParsedTrigger` objects**
  - Format: `T:Mode$ ChangesZone | Origin$ Any | Destination$ Battlefield | ValidCard$ Creature.Other | TriggerZones$ Battlefield | Execute$ TrigGainLife | TriggerDescription$ ...`
  - Extract Mode$ as the trigger mode
  - Extract Execute$ as the SVar reference
  - Extract TriggerDescription$ as description
  - All other params go into params dict
  - Write tests for Soul Warden, Blood Artist, Goblin Bushwhacker triggers

- [x] **Parse SVar: lines**
  - Format: `SVar:TrigGainLife:DB$ GainLife | Defined$ You | LifeAmount$ 1`
  - Key = everything between first and second colon: `TrigGainLife`
  - Value = everything after second colon: `DB$ GainLife | Defined$ You | LifeAmount$ 1`
  - Store in `svars: dict[str, str]`
  - SVars that start with `DB$` are sub-abilities (parsed like ability lines but with record_type="DB")
  - SVars that are simple values (like `SVar:PlayMain1:TRUE`) are stored as-is
  - Write tests for Soul Warden SVars, Blood Artist chained SVars

- [x] **Parse S: lines into `ParsedStatic` objects**
  - Format: `S:Mode$ Continuous | Affected$ Creature.YouCtrl | AddPower$ 1 | AddToughness$ 1 | Description$ ...`
  - Extract Mode$ as mode, Description$ as description, rest as params
  - Write test with a Glorious Anthem-style static

- [x] **Parse R: lines into `ParsedReplacement` objects**
  - Format: `R:Event$ Moved | ValidCard$ Card | Destination$ Graveyard | ReplaceWith$ ExileInstead | Description$ ...`
  - Extract Event$ as event type, Description$ as description, rest as params
  - Write test with a simple replacement

> **After Phase 5:** Commit with `[W1]` prefix, run tests, then run `/compact` before continuing.

### Phase 6: Full Script Parser (top-level `parse_card_script`)

- [x] **Implement `parse_card_script(text: str) -> CardScript` function**
  - Takes raw `.txt` file content, returns a fully populated `CardScript`
  - Handle multi-line Oracle text (some cards have long oracle text)
  - Handle ALTERNATE sections (double-faced cards) — store but skip for now
  - Ignore unknown/unsupported lines gracefully (log warning, don't crash)
  - Write end-to-end tests parsing real Forge scripts: Lightning Bolt, Giant Growth, Serra Angel, Soul Warden, Llanowar Elves, Grizzly Bears, Blood Artist, Monastery Swiftspear, Goblin Bushwhacker, Wrath of God

> **After Phase 6:** Commit with `[W1]` prefix, run tests, then run `/compact` before continuing.

### Phase 7: CardDatabase

- [x] **Create `card_database.py` with `CardDatabase` class**
  - `load_folder(path: str)` — recursively find all `.txt` files, parse each, store by name
  - `get_script(name: str) -> Optional[CardScript]` — lookup by card name
  - `create_card(name: str, card_id: int, owner_id: int) -> Card` — create a Card instance from a CardScript:
    - Set name, mana_cost, types, subtypes, power, toughness, keywords from the script
    - Set keyword-specific fields: flashback_cost from `K:Flashback:...`, kicker_cost from `K:Kicker:...`
    - Store the CardScript reference on the Card (add `card_script` field to Card) for runtime ability lookup
  - `list_cards() -> list[str]` — list all loaded card names
  - `card_count() -> int` — number of loaded cards
  - Handle parse errors gracefully (skip bad files, log errors)
  - Write tests loading a test folder with a few `.txt` files

- [x] **Add `card_script: Optional[Any]` field to `Card` dataclass in `card.py`**
  - This lets the ability engine look up parsed abilities at runtime
  - Default to None (backward compatible with existing card creation)

> **After Phase 7:** Commit with `[W1]` prefix, run tests, then run `/compact` before continuing.

### Phase 8: Integration with Game

- [x] **Add `CardDatabase` integration to `Game` class**
  - `Game.__init__` optionally accepts a `CardDatabase`
  - When `CardDatabase` is provided, `create_card` uses it instead of manual card construction
  - Helper: `game.create_card_from_db(name: str, owner_id: int) -> Card`
  - Write test: create a game, load cards from database, verify card properties match

- [x] **Verify backward compatibility**
  - All existing 312 tests must still pass (manual card creation still works)
  - Script-based card creation is opt-in, not required
  - Write test that mixes manual and script-created cards in the same game

---

## Deliverables

After all tasks are complete:
- `python/src/forge2p/card_script/__init__.py` — package init
- `python/src/forge2p/card_script/parser.py` — full Forge `.txt` parser
- `python/src/forge2p/card_script/card_database.py` — card collection manager
- `python/tests/test_card_script_parser.py` — comprehensive parser tests
- Minor additions to `card.py` (card_script field) and `game.py` (CardDatabase integration)
- All 312 existing tests still pass + new parser tests
