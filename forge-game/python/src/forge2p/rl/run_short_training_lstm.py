#!/usr/bin/env python3
"""
Run a short self-play training session using the PPO LSTM Encoder implementation.
"""

import sys
import os

# Add the python/src directory to the path so we can import forge2p
sys.path.append(os.path.join(os.path.dirname(__file__), "../../"))

from forge2p.rl.training.rl_self_play_ppo_lstm_encoder import train_self_play, PPOSelfPlayEncoderConfig

if __name__ == "__main__":
    # Configure a short run for testing/demonstration
    config = PPOSelfPlayEncoderConfig(
        episodes=1000,
        learning_rate=1e-3,
        checkpoint_interval=100,
        evaluation_games=1,
        mirror_draws=True,
        # Reduce batch size requirements for short test
        min_batch_size=10000,
        update_every=5
    )
    
    print("Starting PPO LSTM Encoder short training run...")
    try:
        train_self_play(config)
        print("Training run completed successfully.")
    except Exception as e:
        print(f"Training run failed: {e}")
        import traceback
        traceback.print_exc()
