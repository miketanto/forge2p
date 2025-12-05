#!/usr/bin/env python3
"""
Run a self-play training session using the new SequentialForge2PEnv and SequentialObservationEncoder.
"""

import sys
import os

# Add the python/src directory to the path so we can import forge2p
sys.path.append(os.path.join(os.path.dirname(__file__), "../../"))

from forge2p.rl.rl_self_play import train_self_play, SelfPlayConfig

if __name__ == "__main__":
    # Configure a short run for testing
    config = SelfPlayConfig(
        episodes=150,          # Longer run
        learning_rate=1e-3,
        batch_size=1,
        checkpoint_interval=50,
        evaluation_games=2,
        mirror_draws=True
    )
    
    print("Starting training run...")
    try:
        train_self_play(config)
        print("Training run completed successfully.")
    except Exception as e:
        print(f"Training run failed: {e}")
        import traceback
        traceback.print_exc()
