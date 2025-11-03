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
