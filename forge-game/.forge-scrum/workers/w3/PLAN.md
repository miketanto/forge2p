# Worker 3 (W3) - Sprint 4: Library Search (Dig) + Surveil

**Branch:** `w3/sprint-4/dig-surveil`
**Worktree:** `~/forge/forge-game-w3/`
**Primary Files:** `forge2p/card_script/ability_engine.py` (add handlers), `forge2p/card_script/api_types.py`
**Test Files:** `tests/test_dig_surveil.py`

## Onboarding

When user says "you are W3":
1. Read this file to know your tasks
2. Read `CLAUDE.md` for project context
3. Read `.forge-scrum/WORKFLOW.md` for git conventions
4. Check your branch: should be on `w3/sprint-4/dig-surveil`
5. Start working on the next unchecked task below
6. Use TDD: write test first, then implement, then verify
7. Commit with prefix `[W3]` after each completed task
8. Run `cd python && python -m pytest tests/ -v` before each commit
9. **Run `/compact` after each commit** to clear context before starting next task

**IMPORTANT:** You implement library search (Dig/DigUntil) and Surveil — mechanics that let players look at the top of their library and choose cards. These require RL integration for card selection. You also add the Play API (cast from exile/other zones) and PeekAndReveal/TwoPiles. You can develop in parallel with W2 (Charm) since these are independent subsystems.

---

## Context

Library search in Forge uses the `Dig` API:
```
A:SP$ Dig | DigNum$ 3 | ChangeNum$ 1 | ChangeValid$ Creature | DestinationZone$ Hand | RestDestination$ Graveyard | SpellDescription$ Look at top 3, put a creature into your hand, rest into graveyard.
```

This means: look at top 3 cards, player picks 1 creature from among them → hand, rest → graveyard (or bottom of library).

Surveil is similar but simpler:
```
A:SP$ Surveil | SurveilNum$ 2 | SpellDescription$ Surveil 2.
```

Look at top 2, put any number into graveyard, rest on top in any order.

For RL, the player needs to choose which cards to keep vs. which to discard. This requires a new interaction state where revealed cards are mapped to action slots.

Currently in the ability engine: 17 handlers. You'll add Dig, DigUntil, Surveil, Play, PeekAndReveal, and TwoPiles.

---

## Tasks

### Phase 1: Dig ApiType — Framework

- [x] **Add `Dig` to ApiType enum in `api_types.py`**
  - New enum value: `Dig = "Dig"`

- [x] **Implement `_handle_dig()` handler in `ability_engine.py`**
  - Read `DigNum$` for how many cards to reveal from top of library
  - Read `ChangeNum$` for how many to pick (default: 1)
  - Read `ChangeValid$` for filter on pickable cards (e.g., "Creature", "Card" for any)
  - Read `DestinationZone$` for where picked cards go (Hand, Battlefield, etc.)
  - Read `RestDestination$` for where non-picked cards go (Graveyard, LibraryBottom, Library)
  - Implementation steps:
    1. Remove top `DigNum$` cards from library (reveal them)
    2. Filter which are valid picks based on `ChangeValid$`
    3. Player picks up to `ChangeNum$` valid cards → move to `DestinationZone$`
    4. Move remaining cards to `RestDestination$`
  - For now: auto-pick the first valid card(s) (RL integration in Phase 2)
  - Write tests:
    - Dig 3, pick 1 creature → hand, rest → graveyard
    - Dig 5, pick 2 cards → hand, rest → bottom of library
    - Dig 3 with no valid picks → all go to RestDestination

- [x] **Register Dig handler in `build_default_engine()`**
  - Write integration test: resolve a Dig ability, verify correct zone movements

> **After Phase 1:** Commit with `[W3]` prefix, run tests, then run `/compact` before continuing.

### Phase 2: Dig RL Integration (InteractionState)

- [x] **Add `SELECT_DIG_CARD` to InteractionState enum**
  - In `sequential_env.py`: add `SELECT_DIG_CARD` interaction state
  - When a Dig effect resolves and controller is the RL agent:
    - Enter `SELECT_DIG_CARD` state
    - Map each revealed card to a hand slot (0-9)
    - Valid picks highlighted via action masking
  - When the agent selects a slot → that card goes to DestinationZone
  - If `ChangeNum$ > 1`, remain in SELECT_DIG_CARD for additional picks
  - Special action: slot for "done picking" (confirm slot 52) if fewer than max can be picked
  - Write test: Dig 3 in RL env → 3 cards visible, agent picks slot 1, card moves to hand

- [x] **Handle Dig action masking**
  - Only revealed cards that pass `ChangeValid$` filter should be valid actions
  - Already-picked cards should be masked out for subsequent picks
  - Confirm slot available if minimum picks reached
  - Write test: verify action mask

> **After Phase 2:** Commit with `[W3]` prefix, run tests, then run `/compact` before continuing.

### Phase 3: Implement Dig Cards

- [ ] **Implement basic Dig cards from Forge scripts**
  - Load and test:
    - Loot Exuberant Explorer: Dig for a basic land
    - Squad Rallier: Dig for a creature
    - Gutless Plunderer: Dig + mill
    - Kellan Planar Trailblazer: Dig for noncreature
    - Redcap Gutter-Dweller: Dig for creature, put on battlefield
    - Vivien Reid: Dig for creature or land
  - Write integration test for each: resolve Dig → correct card moves to correct zone

- [ ] **Implement complex Dig cards**
  - Cards with bigger Dig or special conditions:
    - Etali Primal Storm: attack trigger → exile top card of each player's library, cast for free
    - Genesis Wave: X-cost → dig X, put permanents with CMC ≤ X onto battlefield
    - Chandra Flameshaper: dig for instant/sorcery
    - Strongbox Raider: dig + choice
  - Note: Etali needs `Play` API (Phase 5) for "cast for free" — implement the Dig part now
  - Write integration tests for supported parts

> **After Phase 3:** Commit with `[W3]` prefix, run tests, then run `/compact` before continuing.

### Phase 4: Surveil ApiType

- [x] **Add `Surveil` to ApiType enum**
  - New enum value: `Surveil = "Surveil"`

- [x] **Implement `_handle_surveil()` handler**
  - Read `SurveilNum$` for how many cards to look at
  - Implementation:
    1. Reveal top `SurveilNum$` cards from library
    2. Player chooses which go to graveyard vs. stay on top
    3. Cards kept on top can be reordered (simplified: just keep original order)
  - For RL: use SELECT_DIG_CARD-style interaction
    - Each revealed card mapped to a slot
    - "Select" = send to graveyard, "Confirm" = done (rest stay on top)
  - Write tests:
    - Surveil 2: put 1 in graveyard, keep 1 on top
    - Surveil 3: put 2 in graveyard, keep 1 on top
    - Surveil 1: keep on top (choose not to mill)

- [ ] **Implement Surveil cards from Forge scripts**
  - Load and test:
    - Cephalid Inkmage: Surveil 2
    - Lightshell Duo: Surveil 1 on noncreature cast
    - Rune-Sealed Wall: Surveil on ETB
    - Uncharted Voyage: Surveil + draw
    - Vanguard Seraph: Surveil on attack
    - Wary Thespian: Surveil on death trigger
  - Write integration test for each

> **After Phase 4:** Commit with `[W3]` prefix, run tests, then run `/compact` before continuing.

### Phase 5: DigUntil + Play APIs

- [x] **Add `DigUntil` and `Play` to ApiType enum**

- [x] **Implement `_handle_dig_until()` handler**
  - Reveal cards from the top of library one at a time until a condition is met
  - Read `Valid$` for what to find (e.g., "Land")
  - Read `RevealedDestination$` for where revealed non-matching cards go (default: graveyard)
  - Read `FoundDestination$` for where the found card goes (default: hand)
  - Cards: Consuming Aberration (mill until land), Spinner of Souls (dig until creature)
  - Write tests:
    - DigUntil land: reveal 4 non-lands → graveyard, land → hand
    - DigUntil with empty library: don't crash

- [x] **Implement `_handle_play()` handler**
  - Cast or play a card from a non-hand zone (exile, top of library, graveyard)
  - Read `Origin$` for source zone
  - Read `ValidCards$` for what can be played
  - Read `WithoutManaCost$` for free casting
  - Implementation: move the card to stack and resolve as if cast, optionally skipping mana payment
  - Cards: Etali Primal Storm (play from exile for free)
  - Write tests:
    - Play card from exile without mana cost
    - Play card from top of library

> **After Phase 5:** Commit with `[W3]` prefix, run tests, then run `/compact` before continuing.

### Phase 6: PeekAndReveal + TwoPiles

- [ ] **Add `PeekAndReveal` and `TwoPiles` to ApiType enum**

- [ ] **Implement `_handle_peek_and_reveal()` handler**
  - Look at top N cards, reveal if condition met
  - Read `PeekAmount$` for how many to peek
  - Cards: various "reveal top card" effects
  - Write test: peek at top 3, reveal creatures

- [ ] **Implement `_handle_two_piles()` handler**
  - Fact or Fiction-style: reveal N cards, opponent splits into 2 piles, player picks one
  - Cards: Curator of Destinies
  - For RL: simplified — auto-split or random split for opponent
  - Write test: reveal 5 cards, split into 2 piles, player picks

> **After Phase 6:** Commit with `[W3]` prefix, run tests, then run `/compact` before continuing.

### Phase 7: Integration Testing + Coverage Verification

- [ ] **Write comprehensive integration tests**
  - Full game with Dig: cast tutor spell → dig 3, pick creature → hand
  - Surveil on ETB: creature enters → surveil 2 → mill 1, keep 1
  - DigUntil in game: mill until land, put land in hand
  - Play from exile: Etali attacks → exile top → cast for free
  - Multiple Dig effects in same game: no interference
  - Verify RL environment works with SELECT_DIG_CARD interaction

- [ ] **Re-run coverage analysis**
  - Run coverage tool to verify 18+ cards newly supported
  - Update `python/data/foundations_coverage.json`
  - Document results in commit message

---

## Deliverables

After all tasks are complete:
- Updated `python/src/forge2p/card_script/api_types.py` — 5 new ApiTypes (Dig, DigUntil, Surveil, Play, PeekAndReveal, TwoPiles)
- Updated `python/src/forge2p/card_script/ability_engine.py` — 6 new handlers
- Updated `python/src/forge2p/sequential_env.py` — SELECT_DIG_CARD interaction state
- `python/tests/test_dig_surveil.py` — comprehensive dig/surveil tests
- All 596 existing tests still pass + 50+ new tests
- 18+ previously unsupported cards now working
