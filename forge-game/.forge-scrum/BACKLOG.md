# MTG Foundations Engine - Product Backlog

Master tracking for all features needed to fully script MTG Foundations cards.

## Legend
- `[ ]` = Not started
- `[~]` = In progress (assigned to worker)
- `[x]` = Complete and merged to master
- `[!]` = Blocked

---

## Sprint 1: Core Mechanics (COMPLETED — 171 tests)

### 1.1 Keywords System + Combat Keywords [W1]
- [x] Add `keywords: Set[str]` field to Card dataclass
- [x] Add keyword helper methods (has_keyword, add_keyword, remove_keyword)
- [x] Flying / Reach (evasion and blocking restriction)
- [x] First Strike / Double Strike (two combat damage steps)
- [x] Trample (excess damage to defending player)
- [x] Vigilance (don't tap when attacking)
- [x] Menace (must be blocked by 2+ creatures)
- [x] Defender (cannot attack)
- [x] Deathtouch (any damage = lethal to creatures)

### 1.2 Non-Combat Keywords + Game Rules [W2]
- [x] Haste (full keyword-based implementation)
- [x] Flash (cast permanents at instant speed)
- [x] Hexproof (can't be targeted by opponents)
- [x] Ward N (counter opponent's targeting spell unless they pay N)
- [x] Indestructible (survive destroy + lethal damage)
- [x] Lifelink (gain life equal to damage dealt)
- [x] Enters-tapped mechanic
- [x] Temporary effects cleanup (end-of-turn removal)

### 1.3 Enchantments + Artifacts + Equipment [W3]
- [x] Enchantment card type (non-Aura, permanent on battlefield)
- [x] Aura subtype (target on cast, attach, "enchant creature")
- [x] Aura detachment (falls off when enchanted permanent leaves)
- [x] Pacifism-style effects (restrict creature actions)
- [x] Static/continuous enchantment effects via StaticEffects
- [x] Artifact card type
- [x] Equipment subtype (equip activated ability, attach/detach)
- [x] Equipment stat bonuses and keyword granting

### 1.4 Effects Library + Token System [W4]
- [x] Token creation framework (token flag, token factory)
- [x] Creature tokens (Goblin 1/1, Cat 2/2, etc.)
- [x] Artifact tokens (Treasure, Food)
- [x] Destroy target creature/permanent effect
- [x] Exile target effect
- [x] Bounce effect (return to owner's hand)
- [x] Counterspell effect (counter spell on stack)
- [x] Sacrifice as cost / Sacrifice as effect
- [x] Fight / Bite (creature-based removal)
- [x] Scry N (look at top N, rearrange)
- [x] Temporary pump (+X/+X until end of turn)
- [x] Give keyword until end of turn
- [x] Discard effects (targeted, opponent hand reveal)
- [x] Direct life gain / life loss effects

---

## Sprint 2: Triggers + Named Mechanics (COMPLETED — 312 tests)

### 2.1 Event System + Core Triggers [W1]
- [x] Expand EventType enum (CREATURE_ENTERS, CREATURE_DIES, DAMAGE_DEALT, LIFE_GAINED, LIFE_LOST, LAND_PLAYED, NONCREATURE_CAST)
- [x] ETB trigger system (enter-the-battlefield)
- [x] LTB trigger system (leave-the-battlefield)
- [x] Death trigger system (when creature dies)
- [x] Combat triggers (when attacks, when deals combat damage)
- [x] Spell cast triggers (when you cast a spell)

### 2.2 Landfall + Prowess + Raid [W2]
- [x] Landfall (trigger when land enters under your control)
- [x] Prowess (+1/+1 until EOT when you cast noncreature spell)
- [x] Raid (conditional: did you attack this turn?)
- [x] "Attacked this turn" flag tracking

### 2.3 Threshold + Morbid + Flashback [W3]
- [x] Threshold condition (7+ cards in graveyard)
- [x] Morbid condition (a creature died this turn)
- [x] "Creature died this turn" flag tracking
- [x] Flashback (cast from graveyard with alternate cost, exile after)
- [x] Alternate cost framework

### 2.4 Kicker + X Costs + Cleanup [W4]
- [x] Kicker (optional additional cost for enhanced effect)
- [x] X cost resolution (variable mana cost)
- [x] End-of-turn cleanup (remove temporary buffs/keywords)
- [x] Stun counters (don't untap, remove counter instead)
- [x] -1/-1 counters

---

## Sprint 3: Card Script Engine — Forge-Compatible (CURRENT)

Adopt Forge's exact `.txt` card scripting format so we can download their 18,000+ card scripts. Build parser, ability engine, and integration layer.

### 3.1 Card Script Parser + Card Database [W1]
- [ ] CardScript + ParsedAbility/ParsedTrigger/ParsedStatic/ParsedReplacement dataclasses
- [ ] Header field parser (Name, ManaCost, Types, PT, Oracle, Loyalty)
- [ ] K: line parser (keywords, parameterized keywords)
- [ ] A: line parser (SP$/AB$ abilities with pipe-delimited params)
- [ ] T:/SVar:/S:/R: line parsers
- [ ] Top-level `parse_card_script()` function
- [ ] CardDatabase: load folder, lookup by name, create Card instances
- [ ] Card.card_script field for runtime ability lookup
- [ ] Game integration (CardDatabase → Game)

### 3.2 Ability Engine — SP$/AB$/DB$ Dispatch [W2]
- [ ] ApiType enum (20+ effect types)
- [ ] AbilityEngine dispatch framework
- [ ] DealDamage + DamageAll handlers
- [ ] Pump + PumpAll handlers
- [ ] GainLife + LoseLife + Draw + Mill + Discard handlers
- [ ] Destroy + DestroyAll + Sacrifice + Counter handlers
- [ ] ChangeZone + Mana + PutCounter + Token handlers
- [ ] DB$ sub-ability chaining (SubAbility$)
- [ ] Cost$ parsing for activated abilities
- [ ] ValidTgts$ targeting + integration with action.py

### 3.3 Trigger + Static + Filter Parsing [W3]
- [ ] ValidCard$ filter parser (Type.Qualifier+Qualifier syntax)
- [ ] ValidTgts$ filter parser (targets including players)
- [ ] Trigger mode → EventType mapping
- [ ] Trigger condition builder (ValidCard$, TriggerZones$, Origin$, Destination$)
- [ ] Trigger effect builder (Execute$ → SVar → DB$ ability)
- [ ] register_card_triggers() — T: lines → Trigger objects
- [ ] Static effect builder (Continuous mode, AddPower$, AddToughness$, AddKeyword$)
- [ ] register_card_statics() — S: lines → StaticEffect objects
- [ ] Replacement effect builder (Event$, ReplaceWith$)
- [ ] register_card_replacements() — R: lines → ReplacementEffect objects
- [ ] Integration with action.py (script-based registration fallback)

### 3.4 Card Library + Integration Testing [W4]
- [ ] Download script for MTG Foundations cards from Forge GitHub
- [ ] MTG Foundations card list (~272 cards)
- [ ] Download and commit card scripts to cardsfolder/
- [ ] Token script system (parse TokenScript$ names → token Cards)
- [ ] Card coverage analysis tool
- [ ] Coverage report (target: 100+ fully supported cards)
- [ ] Integration tests: vanilla creatures, keyword creatures, damage spells, pump spells, mana creatures
- [ ] Integration tests: triggered abilities, board wipes, static effects, keyword mechanics
- [ ] Full game simulation with script-loaded decks
- [ ] Migration: script files for existing hardcoded cards
- [ ] RL environment compatibility verification

---

## Deferred (Post-Sprint 3)
- [ ] Planeswalker card type (loyalty, loyalty abilities, can be attacked)
- [ ] Emblems
- [ ] Mulligan system (London mulligan)
- [ ] Hybrid mana
- [ ] Multi-target spells
- [ ] Modal spells (choose one / Charm)
- [ ] Copy effects (token copies of permanents)
- [ ] Gain control effects
- [ ] Layer system for effect ordering
- [ ] Protection from X
- [ ] Morph / Manifest
- [ ] Transform / double-faced cards
- [ ] Saga enchantments
- [ ] Additional ApiTypes (200+ in Forge, we start with ~20)
