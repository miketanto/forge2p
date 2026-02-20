# Worker 3 (W3) - Sprint 2: Threshold + Morbid + Flashback

**Branch:** `w3/sprint-2/named-mechanics-2`
**Worktree:** `~/forge/forge-game-w3/`
**Primary Files:** `game_action_util.py`, `game.py`, `card.py`, `action.py`
**Test Files:** `tests/test_named_mechanics_2.py`

## Onboarding

When user says "you are W3":
1. Read this file to know your tasks
2. Read `CLAUDE.md` for project context
3. Read `.forge-scrum/WORKFLOW.md` for git conventions
4. Check your branch: should be on `w3/sprint-2/named-mechanics-2`
5. Start working on the next unchecked task below
6. Use TDD: write test first, then implement, then verify
7. Commit with prefix `[W3]` after each completed task
8. Run `cd python && python -m pytest tests/ -v` before each commit
9. **Run `/compact` after each commit** to clear context before starting next task (see WORKFLOW.md "Context Management")

**IMPORTANT:** W1 is adding `CREATURE_DIES` event type. You can develop in parallel by listening to `CARD_MOVED` events where the card is a creature moving from battlefield to graveyard. After W1 merges, you can optionally switch to `CREATURE_DIES` for cleaner code.

---

## Context

Sprint 1 gave us:
- `EventType.CARD_MOVED` fires on zone changes with payload: `card_id`, `from`, `to`, `cause`
- `TriggerHandler` for registering and dispatching triggers
- Zone types accessible via `ZoneType.GRAVEYARD`, `ZoneType.BATTLEFIELD`, etc.
- `ManaCost.parse()` for parsing mana cost strings
- `change_zone()` in `action.py` handles all zone transitions
- `cast_spell()` in `action.py` handles casting from hand

Your job: implement Threshold and Morbid as game-state conditions, track creature-died-this-turn, and implement Flashback (casting from graveyard with alternate cost).

---

## Tasks

### Phase 1: Threshold Condition

- [x] **Implement Threshold helper**
  - Threshold = "If you have 7 or more cards in your graveyard"
  - Add helper function `has_threshold(player) -> bool` in `game_action_util.py`
    - Returns `len(player.zones[ZoneType.GRAVEYARD].cards) >= 7`
  - This is a pure condition check — no triggers, no tracking needed
  - Test: player with 6 cards in graveyard → `has_threshold` returns False
  - Test: player with 7 cards in graveyard → `has_threshold` returns True
  - Test: player with 10 cards in graveyard → `has_threshold` returns True
  - Commit: `[W3] Implement Threshold condition helper`

- [x] **Threshold test card — Werebear**
  - Card: Werebear ({1G}, 1/1 Creature — Human Bear Druid)
  - Activated ability: tap to add {G} (mana ability, like a land)
  - Threshold: "As long as you have 7+ cards in your graveyard, Werebear gets +3/+3" (becomes 4/4)
  - Implementation: register a static effect for Werebear that checks `has_threshold(controller)` and applies +3/+3
  - Use `static_effects.py` pattern: register a continuous effect that applies when Werebear is on battlefield
  - Test: Werebear is 1/1 with < 7 cards in graveyard
  - Test: Werebear becomes 4/4 with 7+ cards in graveyard
  - Test: if graveyard drops below 7, Werebear goes back to 1/1
  - Commit: `[W3] Add Werebear (Threshold +3/+3 static effect)`

### Phase 2: Morbid Condition + Creature-Died Tracking

- [x] **Track creature-died-this-turn on Game**
  - Add `creature_died_this_turn: bool = False` to `Game`
  - Listen to zone changes: when a creature moves from battlefield to graveyard, set `game.creature_died_this_turn = True`
  - Implementation options:
    1. Register a global trigger on `CARD_MOVED` (or `CREATURE_DIES` after W1 merges) that sets the flag
    2. Set the flag directly in `change_zone()` in `action.py` when the move is battlefield→graveyard and card is creature
  - **Preferred: option 2** (simpler, no trigger overhead) — add a check in `change_zone()` after the zone move
  - Reset at cleanup: in `game.py` `advance_phase()`, at CLEANUP phase, set `game.creature_died_this_turn = False`
  - Test: initially False
  - Test: creature dies → flag becomes True
  - Test: flag persists until end of turn
  - Test: flag resets at cleanup
  - Commit: `[W3] Track creature-died-this-turn flag on Game`

- [x] **Implement Morbid helper**
  - Morbid = "If a creature died this turn"
  - Add helper: `has_morbid(game) -> bool` in `game_action_util.py`
    - Returns `game.creature_died_this_turn`
  - Test: no creature died → `has_morbid` returns False
  - Test: creature died this turn → `has_morbid` returns True
  - Commit: `[W3] Implement Morbid condition helper`

- [x] **Morbid test card — Tragic Slip**
  - Card: Tragic Slip ({B}, Instant)
  - Effect: "Target creature gets -1/-1 until end of turn. Morbid — If a creature died this turn, that creature gets -13/-13 until end of turn instead."
  - Register as spell effect: check `has_morbid(game)`, apply different TemporaryEffect
  - Test: cast without Morbid → target gets -1/-1 (using TemporaryEffect with power_mod=-1, toughness_mod=-1)
  - Test: cast with Morbid → target gets -13/-13 (likely kills it via SBAs)
  - Test: Morbid activates if a creature died earlier in the turn
  - Commit: `[W3] Add Tragic Slip (Morbid -1/-1 or -13/-13)`

### Phase 3: Flashback

- [x] **Add `flashback_cost` field to Card**
  - Add `flashback_cost: Optional[str] = None` to Card dataclass in `card.py`
  - This is the mana cost to cast the spell from graveyard using flashback
  - Example: a card with `flashback_cost="2R"` can be cast from graveyard by paying {2R}
  - No test needed for just the field — test with casting in next task
  - Commit: `[W3] Add flashback_cost field to Card dataclass`

- [x] **Allow casting from graveyard with flashback**
  - Modify `_can_cast_card()` in `game.py`: if card is in graveyard AND has `flashback_cost`, it's castable (with the flashback cost)
  - Modify `cast_spell()` in `action.py`:
    - If card is in graveyard and has flashback_cost, use flashback_cost instead of regular mana_cost
    - Set a flag on the card or in the game context: `card._cast_with_flashback = True` (or track in Game)
  - Modify spell resolution: after a flashback spell resolves, exile it instead of sending to graveyard
    - In `resolve_top_of_stack()`: if card was cast with flashback, change_zone to EXILE instead of GRAVEYARD
  - Flashback only works for instants and sorceries (not permanents)
  - Test: card with flashback in graveyard appears in legal actions
  - Test: card without flashback in graveyard does NOT appear in legal actions
  - Test: casting with flashback pays the flashback cost (not regular cost)
  - Test: after flashback spell resolves, it goes to exile (not back to graveyard)
  - Commit: `[W3] Implement flashback casting from graveyard`

- [x] **Flashback test card — Firebolt**
  - Card: Firebolt ({R}, Sorcery, flashback_cost="4R")
  - Effect: "Firebolt deals 2 damage to any target."
  - Flashback {4R}
  - Register spell effect (same as regular cast — damage to target)
  - Test: cast from hand for {R} → deal 2 damage, goes to graveyard
  - Test: cast from graveyard for {4R} → deal 2 damage, goes to exile
  - Test: after exiled via flashback, cannot cast again
  - Commit: `[W3] Add Firebolt (flashback sorcery — deal 2 damage)`

- [x] **Second Flashback test card — Think Twice**
  - Card: Think Twice ({1U}, Instant, flashback_cost="2U")
  - Effect: "Draw a card."
  - Flashback {2U}
  - Test: cast from hand → draw 1, goes to graveyard
  - Test: cast from graveyard with flashback → draw 1, goes to exile
  - Test: can flash back at instant speed (it's an instant)
  - Commit: `[W3] Add Think Twice (flashback instant — draw a card)`

### Phase 4: Alternate Cost Framework (Minimal)

- [x] **Create AlternateCost abstraction**
  - Define a minimal framework that flashback is the first implementation of:
    ```python
    @dataclass
    class AlternateCost:
        cost_str: str              # Mana cost string (e.g., "4R")
        source_zone: ZoneType      # Zone the card must be in (e.g., GRAVEYARD for flashback)
        post_resolve_zone: ZoneType  # Where card goes after resolution (e.g., EXILE for flashback)
        label: str                 # Name of the mechanic (e.g., "Flashback")
    ```
  - Refactor flashback to use this: `card.flashback_cost` → `card.alternate_costs: List[AlternateCost]`
  - OR keep `flashback_cost` as a convenience field that generates an `AlternateCost` internally
  - **Preferred: keep `flashback_cost` field for simplicity**, but add `AlternateCost` dataclass for Sprint 3 extensibility (Escape, Jump-start, etc.)
  - Update `_can_cast_card` and `cast_spell` to check `alternate_costs` if present
  - Test: flashback still works through the AlternateCost abstraction
  - Test: AlternateCost with a different zone/destination could work (future-proofing)
  - Commit: `[W3] Add AlternateCost abstraction (flashback as first implementation)`

### Phase 5: Final Verification

- [x] **Run full test suite and ensure everything passes**
  - `cd python && python -m pytest tests/ -v`
  - Verify all 171+ existing tests still pass
  - Verify all new named mechanic tests pass
  - Fix any regressions
  - Commit any fixes: `[W3] Fix test regressions`

- [x] **Update this PLAN.md** — check off all completed tasks

- [x] **Notify PM**: Branch is ready for merge

---

## Notes
- You merge THIRD (after W1 and W2). Resolve conflicts with W1's event changes and W2's `game_action_util.py` additions.
- **Parallel dev strategy for Morbid**: Use `CARD_MOVED` events to detect creature deaths (check `from=BATTLEFIELD`, `to=GRAVEYARD`, and card is creature). After W1 merges, you could use `CREATURE_DIES` but it's simpler to just set the flag directly in `change_zone()`.
- For Threshold: it's a pure condition check on graveyard size — no event system needed.
- For Flashback: the main changes are in `game.py` (`_can_cast_card`) and `action.py` (`cast_spell`, `resolve_top_of_stack`). W1 owns these files for event emission, but your changes are in different code paths (casting logic vs event emission), so conflicts should be minimal.
- The `AlternateCost` framework is deliberately minimal — just enough for flashback. Sprint 3 may add Escape, Jump-start, Disturb, etc.
- Keep your `game_action_util.py` additions in a clearly marked section to minimize merge conflicts with W2.
