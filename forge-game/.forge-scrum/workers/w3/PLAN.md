# Worker 3 (W3) - Sprint 1: Enchantments + Artifacts + Equipment

**Branch:** `w3/sprint-1/enchantments-artifacts`
**Worktree:** `~/forge/forge-game-w3/`
**Primary Files:** `card.py` (types), `game.py` (casting), `static_effects.py`, `zone.py`
**Test Files:** `tests/test_enchantments.py`, `tests/test_artifacts.py`

## Onboarding

When user says "you are W3":
1. Read this file to know your tasks
2. Read `CLAUDE.md` for project context
3. Read `.forge-scrum/WORKFLOW.md` for git conventions
4. Check your branch: should be on `w3/sprint-1/enchantments-artifacts`
5. Start working on the next unchecked task below
6. Use TDD: write test first, then implement, then verify
7. Commit with prefix `[W3]` after each completed task
8. Run `cd python && python -m pytest tests/ -v` before each commit

---

## Tasks

### Phase 1: Enchantment Card Type

- [x] **Basic Enchantment support**
  - Ensure "Enchantment" is a recognized card type (check `card.is_type()`)
  - Enchantments can be cast at sorcery speed (like creatures)
  - Enchantments go to the battlefield when they resolve (like creatures, but no P/T, no summoning sickness)
  - Enchantments go to graveyard when destroyed
  - Test: cast an enchantment, it resolves to battlefield
  - Test: enchantment has no power/toughness
  - Test: enchantment can be destroyed and goes to graveyard
  - Commit: `[W3] Add basic Enchantment card type support`

- [x] **Non-Aura enchantment effects (continuous)**
  - Non-Aura enchantments provide ongoing effects while on the battlefield
  - Use `static_effects.py` to register continuous effects tied to specific enchantment cards
  - Example: Impact Tremors - "Whenever a creature enters the battlefield under your control, deal 1 damage to each opponent"
  - Example: Pacifism (Aura, but the continuous effect pattern is the same)
  - Create a pattern for registering enchantment effects by card name, similar to spell effects
  - Test: enchantment with static effect applies while on battlefield
  - Test: enchantment effect stops when enchantment leaves battlefield
  - Commit: `[W3] Implement continuous enchantment effects via StaticEffects`

### Phase 2: Aura Subtype

- [x] **Aura targeting on cast**
  - Auras have "Enchant [something]" (usually "Enchant creature")
  - Add `aura_target_type: Optional[str]` to Card (e.g., "creature", "land", "permanent")
  - When casting an Aura, require a valid target to be chosen
  - If no valid target exists, Aura can't be cast
  - Test: casting Aura requires choosing a target creature
  - Test: can't cast Aura if no valid target exists
  - Commit: `[W3] Implement Aura targeting on cast`

- [x] **Aura attachment**
  - When an Aura resolves, it attaches to its target
  - Add `attached_to: Optional[int]` to Card (card_id of enchanted permanent)
  - Add `attachments: List[int]` to Card (card_ids of auras/equipment attached to this)
  - The Aura stays on the battlefield attached to the target
  - Test: Aura resolves and is attached to target creature
  - Test: attached Aura appears on battlefield
  - Commit: `[W3] Implement Aura attachment system`

- [x] **Aura effects on enchanted creature**
  - Auras modify the creature they're attached to
  - Pattern: register aura effect by card name, effect receives (aura_card, enchanted_card)
  - Example: Pacifism - enchanted creature can't attack or block
  - Example: Untamed Hunger - enchanted creature gets +2/+1 and menace
  - Apply aura effects via StaticEffects (reapply each state update)
  - Test: Pacifism prevents creature from attacking
  - Test: Pacifism prevents creature from blocking
  - Test: stat-boosting Aura increases creature's power/toughness
  - Commit: `[W3] Implement Aura effects on enchanted creatures`

- [x] **Aura detachment (falls off)**
  - When the enchanted permanent leaves the battlefield, the Aura goes to graveyard
  - Listen for zone change events: if enchanted creature moves from battlefield, detach and destroy aura
  - If Aura's target becomes illegal (e.g., gains protection), aura falls off (SBA)
  - Test: creature dies, attached Aura goes to graveyard
  - Test: creature is bounced to hand, attached Aura goes to graveyard
  - Test: creature is exiled, attached Aura goes to graveyard
  - Commit: `[W3] Implement Aura detachment on enchanted permanent leaving`

### Phase 3: Artifact Card Type

- [x] **Basic Artifact support**
  - Ensure "Artifact" is a recognized card type
  - Artifacts can be cast at sorcery speed
  - Artifacts are colorless by default (can be cast with any color mana for generic costs)
  - Artifacts go to battlefield when they resolve
  - Artifacts can be destroyed
  - Test: cast an artifact, it resolves to battlefield
  - Test: artifact can be destroyed
  - Commit: `[W3] Add basic Artifact card type support`

- [x] **Artifact Creature subtype**
  - Some cards are both "Artifact" and "Creature" (Artifact Creature)
  - These behave as creatures (have P/T, can attack/block, summoning sickness) AND as artifacts
  - Test: artifact creature can attack and block
  - Test: artifact creature can be targeted by both "destroy artifact" and "destroy creature"
  - Commit: `[W3] Support Artifact Creature dual type`

### Phase 4: Equipment Subtype

- [x] **Equipment as a card type**
  - Equipment is an Artifact subtype that can be attached to creatures
  - Add `is_equipment: bool = False` or check `subtypes` on Card
  - Equipment enters battlefield unattached
  - Test: equipment enters battlefield without being attached
  - Commit: `[W3] Add Equipment subtype recognition`

- [x] **Equip activated ability**
  - Equipment has "Equip {cost}" - an activated ability at sorcery speed
  - When activated, attach the equipment to target creature you control
  - Equipment can only be attached to one creature at a time
  - Use the same attachment system as Auras (`attached_to`, `attachments`)
  - Test: pay equip cost, equipment attaches to creature
  - Test: equip moves equipment from one creature to another
  - Test: equip can only target your own creatures
  - Test: equip is sorcery speed only
  - Commit: `[W3] Implement Equip activated ability`

- [x] **Equipment effects**
  - While attached, equipment modifies the equipped creature (stats, keywords)
  - Register equipment effects by card name, similar to aura effects
  - Example: Goldvein Pick - equipped creature gets +1/+1
  - When creature leaves battlefield, equipment stays on battlefield (unattached)
  - Test: equipment gives +1/+1 to equipped creature
  - Test: creature dies, equipment stays on battlefield unattached
  - Test: equipment effect stops when unattached
  - Commit: `[W3] Implement Equipment stat/keyword bonuses`

### Phase 5: Artifact Tokens

- [x] **Treasure tokens**
  - "Create a Treasure token" → creates a colorless Artifact token with "Sacrifice: Add one mana of any color"
  - Use W4's token framework if available, or build minimal token creation
  - Treasure is an artifact with a sacrifice activated ability
  - Test: create Treasure token, it appears on battlefield
  - Test: sacrifice Treasure, add one mana to pool
  - Commit: `[W3] Implement Treasure token creation and sacrifice`

- [x] **Food tokens**
  - "Create a Food token" → colorless Artifact token with "{2}, Sacrifice: Gain 3 life"
  - Test: create Food token, it appears on battlefield
  - Test: pay 2 mana and sacrifice Food, gain 3 life
  - Commit: `[W3] Implement Food token creation and sacrifice`

### Phase 6: Final Verification

- [x] **Run full test suite and ensure everything passes**
  - `cd python && python -m pytest tests/ -v`
  - Fix any regressions
  - Commit any fixes: `[W3] Fix test regressions`

- [x] **Update this PLAN.md** - check off all completed tasks

- [ ] **Notify PM**: Branch is ready for merge

---

## Notes
- You merge THIRD (after W1 and W2).
- The attachment system you build (attached_to, attachments) is shared between Auras and Equipment.
- Coordinate with W4 on token creation - they're building the general token framework. You handle artifact-specific tokens (Treasure, Food).
- If W4's token framework isn't ready, build a minimal version that W4 can expand.
- Keep `game_action_util.py` changes minimal - W4 owns that file. Register enchantment/equipment effects in a separate section or module.
- The StaticEffects system is your primary tool for continuous effects. Make sure it properly handles add/remove of enchantments.
