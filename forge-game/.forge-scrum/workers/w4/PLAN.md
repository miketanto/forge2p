# Worker 4 (W4) - Sprint 3: Card Library + Integration Testing

**Branch:** `w4/sprint-3/card-library`
**Worktree:** `~/forge/forge-game-w4/`
**Primary Files:** `forge2p/card_script/card_library.py`, `forge2p/card_script/token_scripts.py`, `python/cardsfolder/`
**Test Files:** `tests/test_card_library.py`

## Onboarding

When user says "you are W4":
1. Read this file to know your tasks
2. Read `CLAUDE.md` for project context
3. Read `.forge-scrum/WORKFLOW.md` for git conventions
4. Check your branch: should be on `w4/sprint-3/card-library`
5. Start working on the next unchecked task below
6. Use TDD: write test first, then implement, then verify
7. Commit with prefix `[W4]` after each completed task
8. Run `cd python && python -m pytest tests/ -v` before each commit
9. **Run `/compact` after each commit** to clear context before starting next task

**IMPORTANT:** You are the LAST to merge. Your work validates that W1 (parser), W2 (ability engine), and W3 (trigger/static parsers) all work together with real Forge card scripts. You can start downloading and organizing card scripts immediately (no dependencies), but integration testing depends on the full stack.

---

## Context

The goal of Sprint 3 is to adopt Forge's card scripting format so we can download their 18,000+ card scripts directly. W1 builds the parser, W2 builds the effect engine, W3 builds the trigger/static bridge. Your job:

1. Download real Forge card scripts for MTG Foundations from the Card-Forge GitHub repo
2. Build a token script system (many cards reference tokens like `g_3_3_beast`)
3. Validate that downloaded scripts parse and execute correctly
4. Write integration tests proving full game scenarios work with script-loaded cards
5. Build a coverage analysis tool showing which cards work vs. which need unsupported features
6. Migrate existing hardcoded cards to the script system

Card scripts live at: `https://github.com/Card-Forge/forge` under `forge-gui/res/cardsfolder/<first-letter>/<card_name>.txt`

---

## Tasks

### Phase 1: Download MTG Foundations Card Scripts

- [x] **Create download script: `python/tools/download_cards.py`**
  - Downloads card scripts from Forge's GitHub repo (raw.githubusercontent.com)
  - Takes a list of card names, converts to file path: `Lightning Bolt` → `l/lightning_bolt.txt`
  - Saves to `python/cardsfolder/<first-letter>/<card_name>.txt`
  - Rate-limited to avoid GitHub throttling
  - Progress reporting
  - Write test for path conversion logic

- [x] **Create MTG Foundations card list: `python/data/foundations_cards.txt`**
  - List all ~272 MTG Foundations card names, one per line
  - Organize by rarity (comments: `# Commons`, `# Uncommons`, `# Rares`, `# Mythic Rares`)
  - Source from Scryfall or MTG Foundations official card list
  - This is a data file, no tests needed

- [x] **Download all MTG Foundations card scripts**
  - Run the download script against the full card list
  - Verify files downloaded correctly (spot-check 10+ cards)
  - Log any cards not found in Forge's database (they may use different names or not exist yet)
  - Commit the downloaded `.txt` files to `python/cardsfolder/`

> **After Phase 1:** Commit with `[W4]` prefix, run tests, then run `/compact` before continuing.

### Phase 2: Token Script System

- [x] **Create `token_scripts.py` with token definitions**
  - Forge's `Token` ability references tokens by script name: `TokenScript$ g_3_3_beast`
  - Parse token script names: `{color}_{power}_{toughness}_{subtype}`
    - Color codes: w=White, u=Blue, b=Black, r=Red, g=Green, c=Colorless
    - Example: `g_3_3_beast` → Green 3/3 Beast creature token
    - Example: `w_1_1_soldier` → White 1/1 Soldier creature token
    - Example: `r_1_1_goblin` → Red 1/1 Goblin creature token
  - `create_token_from_script(script_name: str, owner_id: int, card_id: int) -> Card`
    - Create a token Card with appropriate stats, types, subtypes
    - Set `is_token = True`
  - Handle common tokens in MTG Foundations: Soldier, Goblin, Beast, Spirit, Zombie, etc.
  - Also handle Treasure tokens (`c_treasure_artifact`) and Food tokens (`c_food_artifact`)
  - Write tests creating each token type

- [x] **Integrate token creation with AbilityEngine (W2's Token handler)**
  - When W2's Token handler encounters `TokenScript$`, call `create_token_from_script()`
  - Tokens with keywords: some token scripts have keywords (e.g., `w_1_1_spirit_flying`)
  - Write test: Token handler creates correct token from script name

> **After Phase 2:** Commit with `[W4]` prefix, run tests, then run `/compact` before continuing.

### Phase 3: Card Coverage Analysis

- [x] **Create `python/tools/card_coverage.py` analysis tool**
  - Load all downloaded card scripts via CardDatabase
  - For each card, analyze which features it uses:
    - Keywords only (no abilities) → "SIMPLE"
    - SP$ abilities with supported ApiTypes → "SPELL_SUPPORTED"
    - AB$ abilities with supported ApiTypes → "ACTIVATED_SUPPORTED"
    - T: triggers with supported modes → "TRIGGER_SUPPORTED"
    - S: statics with supported modes → "STATIC_SUPPORTED"
    - Uses unsupported ApiType → "UNSUPPORTED: {api_type}"
    - Uses unsupported trigger mode → "UNSUPPORTED: trigger {mode}"
  - Generate a coverage report:
    - Total cards: N
    - Fully supported: N (list card names)
    - Partially supported: N (list with unsupported features)
    - Unsupported: N (list with reasons)
  - Output as both console text and JSON
  - Write test for the analysis logic (using a few known cards)

- [x] **Run coverage analysis and document results**
  - Generate the full coverage report for MTG Foundations
  - Identify the most common unsupported features
  - Document in a `python/data/foundations_coverage.json`
  - Target: 100+ cards fully supported in Sprint 3

> **After Phase 3:** Commit with `[W4]` prefix, run tests, then run `/compact` before continuing.

### Phase 4: Integration Tests — Simple Cards

- [x] **Test vanilla creatures from scripts**
  - Load Grizzly Bears (2/2 for 1G) from script
  - Create game, cast it, verify stats
  - Verify it can attack and block
  - Write test

- [x] **Test keyword creatures from scripts**
  - Load Serra Angel (4/4 Flying, Vigilance) from script
  - Cast it, verify it has Flying and Vigilance
  - Verify Flying evasion in combat
  - Verify Vigilance (doesn't tap when attacking)
  - Write tests

- [x] **Test damage spells from scripts**
  - Load Lightning Bolt from script
  - Cast targeting a creature → verify 3 damage
  - Cast targeting player → verify 3 life lost
  - Write tests

- [x] **Test pump spells from scripts**
  - Load Giant Growth from script
  - Cast targeting a creature → verify +3/+3 until EOT
  - Verify buff expires at end of turn
  - Write tests

- [x] **Test mana creatures from scripts**
  - Load Llanowar Elves from script
  - Activate mana ability → verify G added to pool
  - Write test

> **After Phase 4:** Commit with `[W4]` prefix, run tests, then run `/compact` before continuing.

### Phase 5: Integration Tests — Complex Cards

- [x] **Test triggered ability creatures from scripts**
  - Soul Warden: creature enters → gain 1 life
  - Blood Artist: creature dies → opponent loses 1, you gain 1
  - Write tests with full game scenarios

- [x] **Test board wipe from scripts**
  - Wrath of God: destroys all creatures
  - Set up board with multiple creatures, cast Wrath, verify all destroyed
  - Write test

- [x] **Test keyword mechanic creatures from scripts**
  - Monastery Swiftspear: Haste + Prowess
    - Can attack immediately (Haste)
    - Casting noncreature spell → gets +1/+1 until EOT
  - Goblin Bushwhacker: Kicker
    - Kicked → all your creatures get +1/+0 and haste
  - Write tests

- [x] **Test static effect permanents from scripts**
  - Load a Glorious Anthem-style enchantment
  - Verify all your creatures get +1/+1
  - Verify new creatures entering also get the buff
  - Verify effect goes away when enchantment leaves
  - Write tests

- [x] **Test full game simulation with script-loaded decks**
  - Create two 10-card decks from script-loaded cards (mix of creatures, spells, lands)
  - Play a full game with scripted bot or random legal actions
  - Verify no crashes, game reaches conclusion
  - Write test

> **After Phase 5:** Commit with `[W4]` prefix, run tests, then run `/compact` before continuing.

### Phase 6: Migration + Backward Compatibility

- [x] **Create script files for existing hardcoded cards**
  - Write `.txt` scripts for cards currently in `game_action_util.py`'s `_register_default_content()`:
    - Lightning Bolt, Shock, Searing Spear, Lava Spike (damage spells)
    - Giant Growth, Titanic Growth (pump spells)
    - Doom Blade, Murder, Hero's Downfall (removal)
    - Counterspell (counter)
    - Divination, Think Twice (draw)
    - Firebolt (flashback)
    - Soul Warden, Blood Artist, Firebrand Archer (triggers)
    - Monastery Swiftspear (Prowess)
    - Goblin Bushwhacker (Kicker)
    - etc.
  - Verify script-loaded versions behave identically to hardcoded versions
  - Write comparison tests

- [ ] **Verify RL environment compatibility** (deferred: depends on W1/W2/W3 CardDatabase merge)
  - Load script-based cards in `SequentialForge2PEnv`
  - Verify observation encoding works with script-loaded cards
  - Verify action masking works correctly
  - Run a few RL training steps to verify no crashes
  - Write test

- [ ] **Update sample_games.py to use CardDatabase** (deferred: depends on W1/W2/W3 CardDatabase merge)
  - Modify sample game flows to optionally load cards from scripts
  - Demonstrate the script-loading workflow
  - Write test or manual verification

---

## Deliverables

After all tasks are complete:
- `python/cardsfolder/` — Downloaded Forge card scripts for MTG Foundations (~505 files)
- `python/tools/download_cards.py` — Card download script
- `python/tools/card_coverage.py` — Coverage analysis tool
- `python/data/foundations_cards.txt` — MTG Foundations card list
- `python/data/foundations_coverage.json` — Coverage report
- `python/src/forge2p/card_script/token_scripts.py` — Token creation from script names
- `python/src/forge2p/card_script/card_library.py` — Library utilities
- `python/tests/test_card_library.py` — Comprehensive integration tests
- All 312 existing tests still pass + 50+ new integration tests
