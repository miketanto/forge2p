"""Tests for the Forge2P gym environment behaviour."""

from __future__ import annotations

import pytest

pytest.importorskip("gymnasium")

from forge2p.rl_self_play import SelfPlayEnv


def _first_action(actions, prefix: str) -> str:
    for action in actions:
        if action.startswith(prefix):
            return action
    raise AssertionError(f"No action starting with {prefix!r} found in {actions}")


def test_cast_requires_follow_up_mana_payment():
    env = SelfPlayEnv(seed=7)
    try:
        _, info = env.reset()
        land_action = _first_action(info["legal_actions"], "play-land:")
        _, _, _, _, info = env.step(land_action)
        cast_action = _first_action(info["legal_actions"], "cast:")

        _, reward, terminated, truncated, info = env.step(cast_action)
        assert reward == 0.0
        assert not terminated
        assert not truncated
        pay_action = _first_action(info["legal_actions"], "pay-mana:")

        _, reward, terminated, truncated, info = env.step(pay_action)
        assert reward == 0.0
        assert not terminated
        assert not truncated
        assert all(not action.startswith("pay-mana:") for action in info["legal_actions"])
    finally:
        env.close()


def test_legal_actions_exclude_tap_land():
    env = SelfPlayEnv(seed=7)
    try:
        _, info = env.reset()
        assert all(not action.startswith("tap-land:") for action in info["legal_actions"])
    finally:
        env.close()
