# MTG Foundations Engine - Product Backlog

Master tracking for all features needed to fully script MTG Foundations cards.

## Legend
- `[ ]` = Not started
- `[~]` = In progress (assigned to worker)
- `[x]` = Complete and merged to master
- `[!]` = Blocked

---

## Sprint 1: Core Mechanics (Parallel)

### 1.1 Keywords System + Combat Keywords [W1]
- [ ] Add `keywords: Set[str]` field to Card dataclass
- [ ] Add keyword helper methods (has_keyword, add_keyword, remove_keyword)
- [ ] Flying / Reach (evasion and blocking restriction)
- [ ] First Strike / Double Strike (two combat damage steps)
- [ ] Trample (excess damage to defending player)
- [ ] Vigilance (don't tap when attacking)
- [ ] Menace (must be blocked by 2+ creatures)
- [ ] Defender (cannot attack)
- [ ] Deathtouch (any damage = lethal to creatures)

### 1.2 Non-Combat Keywords + Game Rules [W2]
- [ ] Haste (full keyword-based implementation)
- [ ] Flash (cast permanents at instant speed)
- [ ] Hexproof (can't be targeted by opponents)
- [ ] Ward N (counter opponent's targeting spell unless they pay N)
- [ ] Indestructible (survive destroy + lethal damage)
- [ ] Lifelink (gain life equal to damage dealt)
- [ ] Enters-tapped mechanic
- [ ] Temporary effects cleanup (end-of-turn removal)

### 1.3 Enchantments + Artifacts + Equipment [W3]
- [ ] Enchantment card type (non-Aura, permanent on battlefield)
- [ ] Aura subtype (target on cast, attach, "enchant creature")
- [ ] Aura detachment (falls off when enchanted permanent leaves)
- [ ] Pacifism-style effects (restrict creature actions)
- [ ] Static/continuous enchantment effects via StaticEffects
- [ ] Artifact card type
- [ ] Equipment subtype (equip activated ability, attach/detach)
- [ ] Equipment stat bonuses and keyword granting

### 1.4 Effects Library + Token System [W4]
- [ ] Token creation framework (token flag, token factory)
- [ ] Creature tokens (Goblin 1/1, Cat 2/2, etc.)
- [ ] Artifact tokens (Treasure, Food)
- [ ] Destroy target creature/permanent effect
- [ ] Exile target effect
- [ ] Bounce effect (return to owner's hand)
- [ ] Counterspell effect (counter spell on stack)
- [ ] Sacrifice as cost / Sacrifice as effect
- [ ] Fight / Bite (creature-based removal)
- [ ] Scry N (look at top N, rearrange)
- [ ] Temporary pump (+X/+X until end of turn)
- [ ] Give keyword until end of turn
- [ ] Discard effects (targeted, opponent hand reveal)
- [ ] Direct life gain / life loss effects

---

## Sprint 2: Triggers + Named Mechanics (After Sprint 1 Merge)

### 2.1 Event System + Core Triggers [W1]
- [ ] Expand EventType enum (CREATURE_ENTERS, CREATURE_DIES, DAMAGE_DEALT, LIFE_GAINED, LIFE_LOST, LAND_PLAYED, NONCREATURE_CAST)
- [ ] ETB trigger system (enter-the-battlefield)
- [ ] LTB trigger system (leave-the-battlefield)
- [ ] Death trigger system (when creature dies)
- [ ] Combat triggers (when attacks, when deals combat damage)
- [ ] Spell cast triggers (when you cast a spell)

### 2.2 Landfall + Prowess + Raid [W2]
- [ ] Landfall (trigger when land enters under your control)
- [ ] Prowess (+1/+1 until EOT when you cast noncreature spell)
- [ ] Raid (conditional: did you attack this turn?)
- [ ] "Attacked this turn" flag tracking

### 2.3 Threshold + Morbid + Flashback [W3]
- [ ] Threshold condition (7+ cards in graveyard)
- [ ] Morbid condition (a creature died this turn)
- [ ] "Creature died this turn" flag tracking
- [ ] Flashback (cast from graveyard with alternate cost, exile after)
- [ ] Alternate cost framework

### 2.4 Kicker + X Costs + Cleanup [W4]
- [ ] Kicker (optional additional cost for enhanced effect)
- [ ] X cost resolution (variable mana cost)
- [ ] End-of-turn cleanup (remove temporary buffs/keywords)
- [ ] Stun counters (don't untap, remove counter instead)
- [ ] -1/-1 counters

---

## Sprint 3: Card Scripting + Integration (After Sprint 2 Merge)

### 3.1 Card Data Infrastructure
- [ ] Card template/definition format (JSON or Python dict)
- [ ] Card loader from definition files
- [ ] Card database for MTG Foundations (292 cards)

### 3.2 Script MTG Foundations Commons (~91 cards)
- [ ] White commons
- [ ] Blue commons
- [ ] Black commons
- [ ] Red commons
- [ ] Green commons
- [ ] Colorless/multicolor commons

### 3.3 Script MTG Foundations Uncommons (~101 cards)
- [ ] White uncommons
- [ ] Blue uncommons
- [ ] Black uncommons
- [ ] Red uncommons
- [ ] Green uncommons
- [ ] Multicolor uncommons

### 3.4 Script MTG Foundations Rares + Mythics (~80 cards)
- [ ] Rares (60 cards)
- [ ] Mythic Rares (20 cards)
- [ ] Planeswalkers (5 walkers - may defer)

### 3.5 Integration Testing
- [ ] Full game simulations with Foundations cards
- [ ] Edge case testing (complex board states)
- [ ] RL environment compatibility verification
- [ ] Performance benchmarking

---

## Deferred (Post-Foundations)
- [ ] Planeswalker card type (loyalty, loyalty abilities, can be attacked)
- [ ] Emblems
- [ ] Mulligan system (London mulligan)
- [ ] Hybrid mana
- [ ] Multi-target spells
- [ ] Modal spells (choose one)
- [ ] Copy effects (token copies of permanents)
- [ ] Gain control effects
- [ ] Layer system for effect ordering
- [ ] Full card database integration
