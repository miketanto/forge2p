"""Stable-Baselines3 compatible wrappers for the Forge self-play environment."""

from __future__ import annotations

import numpy as np

try:  # pragma: no cover - optional dependency
    import gymnasium as gym
    from gymnasium import spaces
except ImportError as exc:  # pragma: no cover - inform users early
    raise ImportError("gymnasium is required to use the SB3 environment wrappers") from exc

from .rl_self_play import SelfPlayEnv, extract_features


class Forge2PSB3Env(gym.Env):  # type: ignore[misc]
    """Wraps :class:`SelfPlayEnv` to expose fixed-size observation/action spaces for SB3."""

    metadata = {"render_modes": ["ansi"]}

    def __init__(self, seed: int = 7, max_actions: int = 256) -> None:
        super().__init__()
        if max_actions <= 0:
            raise ValueError("max_actions must be positive")
        self._seed = seed
        self._max_actions = max_actions
        self._base_env = SelfPlayEnv(seed=seed)
        obs_sample, info = self._base_env.reset()
        obs_vec = extract_features(obs_sample, self._base_env.game).detach().cpu().numpy().astype(np.float32)
        self._legal_actions = list(info["legal_actions"])
        self._obs_dim = obs_vec.shape[0]
        self.observation_space = spaces.Box(
            low=-np.inf,
            high=np.inf,
            shape=(self._obs_dim,),
            dtype=np.float32,
        )
        self.action_space = spaces.Discrete(max_actions)
        self._cached_obs = obs_vec

    def reset(self, *, seed: int | None = None, options=None):  # type: ignore[override]
        actual_seed = seed if seed is not None else self._seed
        observation, info = self._base_env.reset(seed=actual_seed, options=options)
        self._seed = actual_seed
        self._legal_actions = list(info["legal_actions"])
        obs_vec = extract_features(observation, self._base_env.game).detach().cpu().numpy().astype(np.float32)
        self._cached_obs = obs_vec
        return obs_vec, self._build_info()

    def step(self, action: int):  # type: ignore[override]
        legal_actions = self._legal_actions
        if legal_actions and 0 <= action < len(legal_actions):
            selected = legal_actions[action]
        else:
            selected = "pass"
        next_obs, reward, terminated, truncated, info = self._base_env.step(selected)
        self._legal_actions = list(info["legal_actions"])
        obs_vec = extract_features(next_obs, self._base_env.game).detach().cpu().numpy().astype(np.float32)
        self._cached_obs = obs_vec
        step_info = self._build_info()
        step_info["selected_action"] = selected
        step_info["selected_index"] = action
        return obs_vec, reward, terminated, truncated, step_info

    def render(self):  # pragma: no cover - textual render
        return self._base_env.render()

    def close(self) -> None:
        self._base_env.close()

    def _build_info(self) -> dict:
        mask = self.get_action_mask()
        return {
            "legal_actions": list(self._legal_actions[: self._max_actions]),
            "action_mask": mask,
        }

    def get_action_mask(self) -> np.ndarray:
        mask = np.zeros(self._max_actions, dtype=bool)
        limit = min(len(self._legal_actions), self._max_actions)
        mask[:limit] = True
        if not mask.any():
            mask[0] = True
        return mask

    @property
    def game(self):  # expose underlying game for debugging convenience
        return self._base_env.game