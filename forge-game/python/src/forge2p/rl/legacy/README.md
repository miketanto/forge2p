# Legacy RL code (string-action era) — DO NOT IMPORT

These modules predate the move to the 54-slot `SequentialForge2PEnv` action
space. They are tied to the **obsolete string-action API** — they import
`encode_action` / `extract_features` from `forge2p.rl.rl_self_play` (symbols that
no longer exist) and/or use the wrong module paths. **They fail at import and are
not wired into anything.** They are kept here for reference because some contain
logic worth porting, not because they run.

Quarantined on 2026-06-01 during the "clean dead code" pass (see
`docs/PROGRESS.md`).

| File | What it was | Why dead |
|---|---|---|
| `rl_self_play_ppo.py` | PPO without LSTM | uses `encode_action`; imports `PPOSelfPlayConfig` from a sibling |
| `rl_self_play_ppo_lstm.py` | PPO+LSTM, frozen encoder (`RecurrentPPOPolicy`) | string-action API |
| `rl_self_play_lstm.py` | LSTM REINFORCE baseline (`RecurrentSelfPlayPolicy`) | string-action API |
| `rl_self_play_ppo_lstm_il.py` | **Imitation-learning warm-start → PPO** | string-action API; the only IL implementation |
| `export_self_play_dataset.py` | Export self-play trajectories for IL | uses `encode_action` + dead `rl_self_play_lstm` |
| `run_self_play_inference*.py` | Inference for the dead trainers above | depend on the dead trainers |
| `verify_actions.py` | Scratch check of `policy.encode_actions(...)` | that method never existed on the policy |

## The one worth reviving: `rl_self_play_ppo_lstm_il.py`

Imitation-learning warm-start is the project's stated antidote to priority noise
(`docs/RL_STRATEGY.md`), and this file holds the original supervised-cross-entropy
+ DAgger logic. To resurrect it for the current stack you must **rewrite it
against the 54-slot action space and `RecurrentPPOEncoderPolicy`** (in
`../training/rl_self_play_ppo_lstm_encoder.py`), and feed it trajectories in the
slot format produced by `tools/mtgo_gui/` or a future `TurnSample` → 54-slot
exporter from the replay pipeline (`forge2p/data/`). A one-line import fix is
**not** enough — the action representation is fundamentally different.

The canonical, working trainer is `forge2p.rl.training.rl_self_play_ppo_lstm_encoder`;
the canonical evaluator is `forge2p.rl.inference.evaluate_policy`.
