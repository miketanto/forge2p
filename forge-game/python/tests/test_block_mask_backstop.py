"""Regression: a selection sub-state must never present an empty action mask.

SELECT_ATTACKER_TO_BLOCK only marks attacker slots within OPP_BOARD_SIZE and (with
forbid_selection_cancellation) suppresses Pass. On a wide board an attacker can sort
past the slot limit, leaving the mask empty — which forced the policy to sample an
illegal action and crashed env.step (ValueError: Illegal action ... in state
SELECT_ATTACKER_TO_BLOCK). The mask builder now adds a Pass escape, and _update_mask
has a general empty-mask backstop. See sequential_env._mask_block_targets / _update_mask.
"""

from __future__ import annotations

import numpy as np

from forge2p.rl.rl_self_play import SelfPlayEnv
from forge2p.sequential_env import InteractionState as IS


def test_block_selection_never_empty_mask():
    env = SelfPlayEnv(seed=3, scenario="mirror_timing", decision_point_mode=True)
    env.reset(seed=3)
    # Force block-selection with no attackers in combat -> attacker mask would be empty.
    env._interaction_state = IS.SELECT_ATTACKER_TO_BLOCK
    env._pending_source = None
    env._update_mask()
    mask = env._valid_mask
    assert mask.any(), "block selection presented an empty mask (would force an illegal action)"
    assert mask[env.OFFSET_PASS], "Pass must be the escape when no attacker is selectable"
    # And stepping the (only) legal action must not raise.
    env.step(int(np.nonzero(mask)[0][0]))
    env.close()


def test_generic_empty_mask_backstop_falls_back_to_pass():
    # Defense-in-depth: any non-terminal state with an empty mask recovers to a legal Pass.
    env = SelfPlayEnv(seed=5, scenario="mirror_timing", decision_point_mode=True)
    env.reset(seed=5)
    env._interaction_state = IS.SELECT_ATTACKER_TO_BLOCK
    env._pending_source = None
    env._valid_mask = np.zeros(env.TOTAL_ACTIONS, dtype=bool)  # simulate an empty mask
    env._update_mask()
    assert env._valid_mask.any(), "empty-mask backstop failed to restore a legal action"
    env.close()
