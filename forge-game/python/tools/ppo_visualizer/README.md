# PPO Step Visualizer

This utility starts a small web server that lets you replay a PPO LSTM policy one action at a time while inspecting the model head outputs (logits, softmax probabilities, and value prediction). It is intended as a lightweight debugging aid while iterating on training.

## Features

- Load an existing PPO LSTM checkpoint and Forge self-play environment
- Step through a single episode, automatically advancing with either the greedy or stochastic policy action (or a user-selected legal action)
- Display the current phase/turn, priority player, predicted state value, and per-action logits/probabilities

## Quick start

```bash
cd /Users/michaelsutanto/forge/forge-game
python3 -m venv .venv
. .venv/bin/activate
pip install -r python/tools/ppo_visualizer/requirements.txt
PYTHONPATH=python/src uvicorn python.tools.ppo_visualizer.app:app --reload
```

Then open http://127.0.0.1:8000 in a browser. Provide the absolute path to a PPO LSTM checkpoint (for example `self_play_policy_ppo_lstm_ep0600.pt`) and click **Start Session**. Use the **Step** buttons to walk through the episode and examine the model outputs.

## Notes

- The server keeps a single active session; restarting will discard any in-progress run.
- Hidden state handling mirrors the training loop, so the inspection view reflects the true LSTM behaviour.
- The value head produces a single scalar estimate for the current position. It is displayed alongside the action table for context.
- This tool loads checkpoints directly through PyTorch, so it must run inside the same virtual environment that contains the project dependencies.
