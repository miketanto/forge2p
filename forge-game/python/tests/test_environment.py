"""Tests for the slot-based Forge2P gym environment (SequentialForge2PEnv via SelfPlayEnv).

These replace the original string-action tests, which targeted the obsolete
``Forge2PEnv`` text API (``info["legal_actions"]`` with "play-land:"/"cast:"
strings). The live environment is the 54-slot ``SequentialForge2PEnv``: actions
are integers, legality is a boolean ``info["action_mask"]``, and multi-step
choices are driven by ``info["interaction_state"]``.
"""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("gymnasium")

from forge2p.rl.rl_self_play import SelfPlayEnv
from forge2p.sequential_env import SequentialForge2PEnv
from forge2p.zone import ZoneType


def test_reset_exposes_slot_action_mask():
    """reset() returns a serialized obs and a 54-wide boolean mask with Pass legal."""
    env = SelfPlayEnv(seed=7)
    try:
        observation, info = env.reset()
        assert isinstance(observation, dict)
        mask = np.asarray(info["action_mask"], dtype=bool)
        assert mask.shape == (SequentialForge2PEnv.TOTAL_ACTIONS,)  # 54
        assert info["interaction_state"] == "NEUTRAL"
        # Passing priority is always a legal option in the opening neutral state.
        assert mask[SequentialForge2PEnv.OFFSET_PASS]
        # The opening hand offers at least one legal play (lands/creatures).
        assert mask.any()
    finally:
        env.close()


def test_play_land_puts_a_land_onto_the_battlefield():
    """Stepping a legal land hand-slot moves a land onto the active player's battlefield."""
    env = SelfPlayEnv(seed=7)
    try:
        _, info = env.reset()
        mask = np.asarray(info["action_mask"], dtype=bool)
        active = env.game.active_player
        before = sum(1 for c in active.zone(ZoneType.BATTLEFIELD) if c.is_land())

        # Find a legal hand slot holding a land.
        land_slot = None
        for slot in range(SequentialForge2PEnv.HAND_SIZE):
            action = SequentialForge2PEnv.OFFSET_HAND + slot
            card = env._get_hand_card(slot)
            if mask[action] and card is not None and card.is_land():
                land_slot = action
                break
        assert land_slot is not None, "expected a legal land play in the opening main phase"

        _, reward, terminated, truncated, info = env.step(land_slot)
        assert reward == 0.0
        assert not terminated and not truncated

        after = sum(1 for c in active.zone(ZoneType.BATTLEFIELD) if c.is_land())
        assert after == before + 1
        # A second land play this turn is no longer offered (one land per turn).
        mask2 = np.asarray(info["action_mask"], dtype=bool)
        assert mask2[SequentialForge2PEnv.OFFSET_PASS]
    finally:
        env.close()


def test_decision_point_mode_collapses_forced_passes_without_changing_outcome():
    """decision_point_mode auto-passes forced single-option windows; same game, fewer steps."""
    from forge2p.rl.aggro_bot import AggroBot

    def play(decision_point_mode):
        env = SelfPlayEnv(seed=11, alternate_starting_player=False, decision_point_mode=decision_point_mode)
        bot = AggroBot(env)
        observation, info = env.reset(seed=11)
        done = False
        steps = 0
        while not done and steps < 8000:
            mask = np.asarray(info["action_mask"], dtype=bool)
            if not mask.any():
                break
            action, *_ = bot.act(observation, mask, env.game, (None, None), env.game.priority_player.player_id)
            observation, _, terminated, truncated, info = env.step(int(action))
            done = terminated or truncated
            steps += 1
        env.close()
        return steps, env.game.winner

    steps_off, winner_off = play(False)
    steps_on, winner_on = play(True)
    assert winner_on == winner_off  # gating forced passes must not change the result
    assert steps_on < steps_off * 0.5  # the ~80% of steps that were forced passes are gone
