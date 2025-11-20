# forge2p Minimal Engine

This folder contains an early Python port of the Forge game engine focused on
supporting two-player constructed games.  The goal is to provide a foundation
for reinforcement-learning experiments while remaining close in spirit to the
original Java architecture.

## Provided components

- `Game` orchestrates players, phases, the stack, and event dispatch.
- `PhaseHandler` reproduces the canonical Magic turn structure.
- `MagicStack`, `CostPaymentStack`, and `GameAction` now support spell casting
  (including mana-cost payment) and state-based clean-up of permanents.
- `TriggerHandler`, `ReplacementHandler`, and `StaticEffects` implement the
  event-driven infrastructure used by replacement and continuous effects.
- Zone abstractions (`Zone`, `ZoneType`) and mutable `Card` instances mirror how
  cards move through the game.
- Combat flow is handled through `CombatState`, allowing attacker/blocker
  declarations and simultaneous damage resolution with lethal checks.
- `StateBasedActions` applies lethal damage checks and detects zero-life game
  endings.
- `env.Forge2PEnv` exposes the engine as a `gymnasium.Env` (only available when
  Gymnasium is installed).

## Next steps

- Expand the card model with additional characteristics (keyword abilities,
  activated/triggered effects) and hook them into `GameAction` to widen the
  supported card pool.
- Flesh out priority passing, replacement/trigger events, and action
  enumeration so agents can reason about a comprehensive move set.
- Translate additional Forge rules logic (layer system, mulligans, stack-based
  resolution of non-permanent spells) and add tests mirroring key Java unit
  cases to ensure parity.
- Enhance the Gym adaptor with structured observation/action spaces for RL
  training once the action catalogue is sufficiently rich.

## Running tests

```bash
cd python
/path/to/.venv/bin/python -m pytest
```

## Optional Gym support

Install Gymnasium to enable the RL adaptor:

```bash
/path/to/.venv/bin/pip install -e .[rl]
```

## PPO LSTM training (with imitation warm start)

Use the imitation-capable trainer to warm-start PPO from the recorded human (or visualizer) decisions captured in `data/trajectory.json` before self-play resumes:

```bash
cd python
PYTHONPATH=src /path/to/.venv/bin/python -m forge2p.rl_self_play_ppo_lstm_il \
  --episodes 2000 \
  --update-every 5 \
  --imitation-data data/trajectory.json \
  --imitation-epochs 1 \
  --imitation-batch-size 128
```

- `--imitation-data` points at the FastAPI visualizer export (e.g., `trajectory.json`). The trainer automatically accepts JSON/JSONL trajectories.
- `--imitation-epochs 1` runs one full imitation pass before PPO self-play, ensuring the policy initializes from the provided demonstrations.
- Tweak `--episodes`, `--update-every`, or other PPO flags as needed—the imitation pretraining always completes before the first self-play rollout.

### Preparing trajectories from the visualizer export

The FastAPI visualizer records every priority pass as its own JSONL row (`data/trajectory.jsonl`).
Aggregate those entries into the `steps` format expected by the imitation loader before
pointing `--imitation-data` at the file:

```bash
cd python
/path/to/.venv/bin/python tools/convert_visualizer_trajectory.py \
  data/trajectory.jsonl \
  data/trajectory.json
```

- The converter keeps the `action` string and `is_human` flag for every row and groups
  consecutive moves into one trajectory per game. Use `--keep-fields` if you need additional
  metadata.
- Set `--increment-seed` when the JSONL log contains multiple games so each synthesized
  trajectory uses a distinct seed value.
- The output (`data/trajectory.json`) is what you should pass via `--imitation-data`.

## PPO LSTM with a trainable observation encoder

`forge2p.rl_self_play_ppo_lstm_encoder` keeps the observation encoder modules (card/zone embeddings)
inside the policy so they are optimized jointly with the LSTM actor-critic. This lets PPO discover
new card descriptors instead of relying on frozen, precomputed features.

```bash
cd python
PYTHONPATH=src /path/to/.venv/bin/python -m forge2p.rl_self_play_ppo_lstm_encoder \
  --episodes 3000 \
  --min-batch-size 512 \
  --zone-embedding-dim 96 \
  --card-embedding-dim 64 \
  --disable-epsilon
```

- All standard checkpoint-opponent flags from `rl_self_play_ppo_lstm.py` are supported. Resume files
  also capture `card_vocab_state`, so the learned encoder and its template vocabulary can be restored
  exactly.
- Additional flags control encoder capacity: `--card-embedding-dim`, `--zone-embedding-dim`, and
  `--use-zone-cache` (helps when battlefields contain many permanents).
- PPO updates recompute observations from the serialized game state now that `Card.export_public_view`
  includes combat stats, counters, and controller metadata. No full `Game` snapshot is required to
  keep gradients flowing through the encoder.
