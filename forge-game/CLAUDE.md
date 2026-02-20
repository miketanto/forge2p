# Forge-Game

A Python port of the Forge MTG engine (`forge2p`) designed for reinforcement learning and data collection on Magic: The Gathering.

## Project Goals

1. **Reinforcement Learning on MTG** — Train RL agents via self-play using PPO+LSTM with learnable observation encoders. The sequential slot-based environment (`SequentialForge2PEnv`) maps all game actions to 54 discrete slots.
2. **Daily Puzzle Game** — Build a "daily puzzle" web experience to farm human gameplay data for imitation learning warm-starts.

## Repository Layout

```
forge-game/
├── src/main/java/forge/           # Original Java Forge engine (reference, ~770 files)
│   └── game/                      # Game, Card, Player, Combat, SpellAbility, Mana, Triggers, etc.
├── python/
│   ├── src/forge2p/               # Python port (active development)
│   │   ├── game.py                # Game orchestrator: priority, phases, stack, events
│   │   ├── card.py                # Mutable Card dataclass (id, P/T, zone, counters, damage)
│   │   ├── player.py              # Player state: life, zones, mana pool
│   │   ├── phase.py               # 13-phase turn sequence (UNTAP → CLEANUP)
│   │   ├── zone.py                # Zone enum + containers, MagicStack, CostPaymentStack
│   │   ├── combat.py              # CombatGroup/CombatState: attackers, blockers, damage assignment
│   │   ├── action.py              # GameAction: cast, resolve, play_land, combat, activate
│   │   ├── game_action_util.py    # Effect registry: spell effects, ETB, activated/triggered abilities
│   │   ├── mana.py                # ManaCost parser + ManaPool (colored/generic payment)
│   │   ├── events.py              # EventType enum + Event dataclass
│   │   ├── trigger.py             # TriggerHandler: condition → effect dispatch
│   │   ├── replacement.py         # ReplacementHandler: intercept events before triggers
│   │   ├── static_effects.py      # Continuous effects (apply each state update)
│   │   ├── state_based.py         # SBAs: lethal damage → graveyard, zero life → game end
│   │   ├── rules.py               # GameRules config (life, hand size, lands/turn)
│   │   ├── env.py                 # Gymnasium text-action env (string-based actions)
│   │   ├── sequential_env.py      # Gymnasium slot-based env (54 discrete actions) ← primary RL env
│   │   ├── sample_games.py        # Scripted game flows for testing/demo
│   │   ├── features/
│   │   │   ├── observation_encoder.py    # CardFeatureEncoder, ZoneEncoder, ObservationEncoder (nn.Module)
│   │   │   └── sequential_encoder.py     # SequentialObservationEncoder aligned to 54-slot actions
│   │   └── rl/
│   │       ├── rl_self_play.py           # SelfPlayEnv: wraps SequentialForge2PEnv for two-agent games
│   │       ├── scripted_bot.py           # Heuristic opponent (plays lands, removes threats, blocks)
│   │       ├── run_inference_lstm.py     # Play against trained model
│   │       ├── run_short_training_lstm.py # Quick training launch script
│   │       └── training/
│   │           ├── rl_self_play_ppo_lstm_encoder.py  # PPO+LSTM with learnable encoder (main trainer)
│   │           ├── rl_self_play_ppo_lstm.py          # PPO+LSTM with frozen encoder
│   │           ├── rl_self_play_ppo_lstm_il.py       # Imitation learning warm-start → PPO
│   │           ├── rl_self_play_ppo.py               # PPO without LSTM
│   │           └── rl_self_play_lstm.py              # LSTM baseline
│   ├── tests/                     # Pytest suite
│   │   ├── test_gameplay.py       # Action legality, casting, land play
│   │   ├── test_combat_scenarios.py # Combat math, damage, lethal
│   │   ├── test_combat_buffs.py   # P1P1 counters, buffed stats
│   │   ├── test_abilities.py      # Spell effects, activated abilities
│   │   ├── test_environment.py    # Gymnasium env wrapper
│   │   ├── test_manual_mana.py    # Manual mana tapping interactions
│   │   ├── conftest.py            # Shared fixtures
│   │   └── helpers.py             # Test utilities
│   └── data/
│       ├── trajectory.json        # Curated imitation learning data
│       └── trajectory.jsonl       # Raw trajectory records
├── rl_learning results/           # Training run outputs (checkpoints, logs)
└── pom.xml                        # Maven config for Java build
```

## Architecture

### Game Engine Core

The engine is **dataclass-based** and **event-driven**:

- `Game` owns two `Player` objects, a `PhaseHandler`, `MagicStack`, `CombatState`, `TriggerHandler`, `ReplacementHandler`, and `StaticEffects`.
- Turn flow: 13 phases cycle (UNTAP → DRAW → MAIN1 → COMBAT → MAIN2 → CLEANUP). Priority passes between players; when all pass, the stack resolves or the phase advances.
- Card effects are **registered by name** via `game_action_util.py` — spell effects, ETB triggers, activated abilities, and triggered abilities are all callables stored in module-level registries.
- Events flow through: mutation → `ReplacementHandler` (can modify) → `TriggerHandler` (fires matching triggers) → `StaticEffects` (reapply continuous effects).

### Card Effect Registration Pattern

```python
# In game_action_util.py or separate card definition files:
register_spell_effect("Lightning Bolt", lambda ctx, target: deal_damage(target, 3))
register_activated_ability("Prodigal Sorcerer", ActivatedAbilityTemplate(
    key="ping", effect=ping_fn, cost_tap=True, target_type="creature"
))
register_enter_the_battlefield_effect("Firebrand Archer", archer_etb_fn)
register_triggered_ability("Soul Warden", TriggeredAbilityTemplate(...))
```

### RL Environment

The primary RL environment is `SequentialForge2PEnv` (54 discrete actions):

| Slots | Meaning |
|-------|---------|
| 0–9 | Hand cards (play land / cast / discard) |
| 10–29 | Own battlefield (activate / attack / block / tap for mana) |
| 30–49 | Opponent battlefield (target / select attacker to block) |
| 50 | Opponent player (target) |
| 51 | Self player (target) |
| 52 | Confirm (submit attackers/blockers) |
| 53 | Pass priority |

`InteractionState` tracks multi-step actions (NEUTRAL → SELECT_TARGET, SELECT_ATTACKER_TO_BLOCK, etc.).

### Observation Encoding

`SequentialObservationEncoder` produces a tensor aligned to the 54 action slots:
- Global features (life totals, turn, phase one-hot, mana, stack size) → 64-dim
- Per-slot card embeddings (card template vocab + 16 numeric descriptors) → card_dim each
- Special learnable embeddings for Confirm and Pass actions

### Training Pipeline

`SelfPlayEnv` wraps the game env for two-agent self-play. The main trainer (`rl_self_play_ppo_lstm_encoder.py`) trains a `RecurrentPPOEncoderPolicy` end-to-end:
- LSTM processes global context per timestep
- Slot scoring: LSTM hidden → context projection, combined with slot embeddings → action logits
- Value head: LSTM hidden → scalar
- Action masking enforces legal moves
- Supports: self-play, scripted opponents, checkpoint saving/loading, imitation learning warm-start

## Currently Implemented MTG Mechanics

- Creatures with power/toughness, summoning sickness
- Lands with mana production (WUBRG)
- Mana cost parsing and payment (colored + generic)
- Full 13-phase turn structure with priority
- Combat: attacker/blocker declaration, damage assignment order, simultaneous damage
- Spell casting and stack resolution
- State-based actions: lethal damage → graveyard, zero life → game over
- P1P1 counters
- Card effects: Lightning Bolt, Drill Shot (3 damage), Giant Growth (+3/+3)
- Activated abilities with tap costs and mana costs
- ETB and triggered ability framework
- Cleanup discard to max hand size

## Not Yet Implemented (Port from Java)

- Keyword abilities (Flying, First Strike, Trample, Lifelink, Deathtouch, Haste, Vigilance, Reach, etc.)
- Instants during combat / on the stack (timing restrictions)
- Enchantments and Artifacts as card types
- Planeswalkers
- Layer system for effect ordering
- Mulligan (London mulligan)
- X costs, alternative costs, additional costs
- Multi-colored mana, hybrid mana
- Many more card effects (the Java engine has hundreds)
- Proper deck building / card database integration

## Commands

```bash
# Run tests
cd python && python -m pytest tests/ -v

# Run a sample game
cd python && python -m forge2p.sample_games

# Train (PPO+LSTM with learnable encoder)
cd python && python -m forge2p.rl.training.rl_self_play_ppo_lstm_encoder

# Run inference against trained model
cd python && python -m forge2p.rl.run_inference_lstm

# PPO training visualizer
cd python && python tools/ppo_visualizer/app.py
```

## Parallel Development (SCRUM Workflow)

This project uses a SCRUM-style parallel development workflow with 4 workers + 1 PM.

### Worker Onboarding

When starting a new Claude Code session in a worktree, the user will say **"you are W1"** (or W2, W3, W4, PM). Here's what to do:

1. **Read your role file:** `.forge-scrum/workers/{your-id}/PLAN.md`
2. **Read the workflow:** `.forge-scrum/WORKFLOW.md`
3. **Check the sprint board:** `.forge-scrum/SPRINT.md`
4. **Find your next unchecked task** in your PLAN.md and start working on it
5. **Follow TDD:** Write test first, implement, verify, commit with `[W{N}]` prefix
6. **Check off tasks** in your PLAN.md as you complete them
7. **Run tests before every commit:** `cd python && python -m pytest tests/ -v`
8. **Save tokens:** Run `/compact` after each commit. Only read files you need for the current task. See WORKFLOW.md "Context Management" section.

### Worktree Locations
| Worker | Directory | Branch |
|--------|-----------|--------|
| PM | `~/forge/forge-game/` | `master` |
| W1 | `~/forge/forge-game-w1/` | `w1/sprint-1/*` |
| W2 | `~/forge/forge-game-w2/` | `w2/sprint-1/*` |
| W3 | `~/forge/forge-game-w3/` | `w3/sprint-1/*` |
| W4 | `~/forge/forge-game-w4/` | `w4/sprint-1/*` |

### Setup
```bash
cd ~/forge/forge-game && bash .forge-scrum/setup-worktrees.sh
```

### Key Rules
- **TDD always**: Write failing test, implement, pass, commit
- **Commit prefix**: `[W1]`, `[W2]`, `[W3]`, `[W4]`
- **Own test files**: Each worker creates separate test files to avoid merge conflicts
- **Merge order**: W1 → W2 → W3 → W4 (W1 sets up keywords infrastructure first)
- **PM merges**: Only PM merges to master and runs integration tests

### SCRUM Files
```
.forge-scrum/
├── BACKLOG.md              # Full product backlog (master TODO)
├── SPRINT.md               # Current sprint status board
├── WORKFLOW.md             # Git workflow and conventions
├── setup-worktrees.sh      # Worktree setup script
└── workers/
    ├── pm/ROLE.md          # PM responsibilities
    ├── w1/PLAN.md          # W1: Combat keywords (Flying, Trample, etc.)
    ├── w2/PLAN.md          # W2: Non-combat keywords (Haste, Flash, Hexproof, etc.)
    ├── w3/PLAN.md          # W3: Enchantments, Artifacts, Equipment
    └── w4/PLAN.md          # W4: Effects library, tokens
```

## Development Notes

- Python 3.10+ with `gymnasium`, `torch`, `numpy`
- The Java source under `src/main/java/forge/` is the **reference implementation** — consult it when porting new mechanics
- Card effects are registered in `game_action_util.py` via `_register_default_content()` — add new cards there or in separate modules
- The `SequentialForge2PEnv` is the environment to use for RL; the older `Forge2PEnv` (text actions) exists but is less suitable for training
- Training checkpoints and results go to `rl_learning results/`
- `.pt` model files should not be committed (add to `.gitignore`)
