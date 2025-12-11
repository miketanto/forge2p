import gymnasium as gym
import forge
import pytest

def test_gym_env_creation():
    env = gym.make('Forge-v0')
    assert env is not None
    
    obs, info = env.reset()
    assert isinstance(obs, dict)
    # Phase 2 only requires valid observation, not specific content yet
    
    assert env.unwrapped.game is not None
    assert len(env.unwrapped.game.players) == 2

def test_gym_env_step():
    env = gym.make('Forge-v0')
    env.reset()
    
    # Initial state
    obs = env.unwrapped._get_obs()
    assert obs['life_totals'][0] == 20
    
    # Step
    obs, reward, terminated, truncated, info = env.step(0)
    
    # Verify life decreased
    assert obs['life_totals'][0] == 19
    assert not terminated
    assert not truncated
    assert reward == 0.0