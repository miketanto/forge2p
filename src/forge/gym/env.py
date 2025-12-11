import gymnasium as gym
import numpy as np
from forge.game.game import Game
from forge.game.player import Player
from forge.game.enums import ZoneType

class ForgeEnv(gym.Env):
    def __init__(self):
        self.game = None
        # Define spaces (placeholders for now)
        self.observation_space = gym.spaces.Dict({
            "life_totals": gym.spaces.Box(low=0, high=1000, shape=(2,), dtype=np.int32),
            "hand_sizes": gym.spaces.Box(low=0, high=100, shape=(2,), dtype=np.int32)
        })
        self.action_space = gym.spaces.Discrete(1)

    def reset(self, seed=None, options=None):
        super().reset(seed=seed)
        self.game = Game()
        # Initialize 2 players
        self.game.add_player(Player("Player 1"))
        self.game.add_player(Player("Player 2"))
        return self._get_obs(), {}

    def step(self, action):
        # Dummy action: Decrease life of player 1 by 1
        if self.game:
            self.game.players[0].life -= 1
        
        terminated = False
        truncated = False
        reward = 0.0
        info = {}
        
        return self._get_obs(), reward, terminated, truncated, info

    def _get_obs(self):
        # Return simple dict of life totals
        if self.game:
             return {
                 "life_totals": np.array([p.life for p in self.game.players], dtype=np.int32),
                 "hand_sizes": np.array([len(p.zones[ZoneType.HAND].cards) for p in self.game.players], dtype=np.int32)
             }
        return {
            "life_totals": np.array([0, 0], dtype=np.int32),
            "hand_sizes": np.array([0, 0], dtype=np.int32)
        }
