"""Benchmark the Forge2P environment latency."""

import time
import random
import numpy as np
from forge2p.rl.rl_self_play import SelfPlayEnv

def benchmark(episodes=100):
    print(f"Benchmarking Forge2PEnv over {episodes} episodes...")
    
    env = SelfPlayEnv(seed=42)
    
    reset_times = []
    step_times = []
    total_steps = 0
    
    start_time = time.time()
    
    for i in range(episodes):
        t0 = time.time()
        obs, info = env.reset()
        t1 = time.time()
        reset_times.append(t1 - t0)
        
        done = False
        truncated = False
        
        while not (done or truncated):
            mask = np.asarray(info["action_mask"], dtype=bool)
            legal = np.nonzero(mask)[0]
            if legal.size == 0:
                break

            action = int(random.choice(legal))

            t0 = time.time()
            obs, reward, done, truncated, info = env.step(action)
            t1 = time.time()
            step_times.append(t1 - t0)
            total_steps += 1
            
    end_time = time.time()
    total_time = end_time - start_time
    
    avg_reset = np.mean(reset_times) * 1000
    avg_step = np.mean(step_times) * 1000
    sps = total_steps / total_time
    
    print(f"\nResults:")
    print(f"Total Episodes: {episodes}")
    print(f"Total Steps: {total_steps}")
    print(f"Total Time: {total_time:.2f}s")
    print(f"Average Reset Time: {avg_reset:.2f} ms")
    print(f"Average Step Time: {avg_step:.2f} ms")
    print(f"Steps Per Second: {sps:.2f}")

if __name__ == "__main__":
    benchmark()
