"""Tests for Phase-1 pending-spell encoding: the policy must know WHICH spell it is
resolving during target selection (so damage vs buff can drive own-vs-enemy targeting)."""

from __future__ import annotations

import pytest

import forge2p.game_action_util  # noqa: F401 — populate registries
from forge2p.effect_descriptors import EFFECT_DESCRIPTOR_SIZE, effect_vector_for
from forge2p.features.observation_encoder import CardTemplateVocab
from forge2p.features.sequential_encoder import (
    INTERACTION_STATES,
    PENDING_ACTION_DIM,
    SequentialObservationEncoder,
)
from forge2p.phase import PhaseType
from forge2p.rl.rl_self_play import SelfPlayEnv
from forge2p.zone import ZoneType


def _encoder():
    return SequentialObservationEncoder(CardTemplateVocab(), phase_order=PhaseType.default_sequence())


def _find(env, name):
    for p in env.game.players:
        for z in (ZoneType.HAND, ZoneType.BATTLEFIELD, ZoneType.LIBRARY):
            for c in p.zone(z):
                if c.name == name:
                    return c
    return None


def test_pending_action_absent_is_all_zero():
    enc = _encoder()
    env = SelfPlayEnv(seed=1, decision_point_mode=True, scenario="mirror_timing")
    env.reset(seed=1)
    vec = enc._encode_pending_action({}, env.game)  # no pending_action key
    assert tuple(vec.shape) == (PENDING_ACTION_DIM,)
    assert float(vec.abs().sum()) == 0.0
    env.close()


def test_pending_action_encodes_spell_effect_and_state():
    enc = _encoder()
    env = SelfPlayEnv(seed=1, decision_point_mode=True, scenario="mirror_timing")
    env.reset(seed=1)
    bolt = _find(env, "Lightning Bolt")
    trick = _find(env, "Combat Trick")
    assert bolt is not None and trick is not None

    base = len(INTERACTION_STATES)
    st_idx = INTERACTION_STATES.index("SELECT_TARGET")

    def encode(card):
        obs = {"pending_action": {"interaction_state": "SELECT_TARGET", "card_id": card.card_id}}
        return enc._encode_pending_action(obs, env.game)

    vb, vt = encode(bolt), encode(trick)
    # interaction one-hot set correctly
    assert float(vb[st_idx]) == 1.0 and float(vt[st_idx]) == 1.0
    # effect sub-vector matches the card's effect signature
    assert [float(x) for x in vb[base:base + EFFECT_DESCRIPTOR_SIZE]] == pytest.approx(effect_vector_for(bolt), abs=1e-5)
    assert [float(x) for x in vt[base:base + EFFECT_DESCRIPTOR_SIZE]] == pytest.approx(effect_vector_for(trick), abs=1e-5)
    # damage spell (Bolt) and buff spell (Trick) are distinguishable in the context
    assert not vb.equal(vt)
    env.close()


def test_select_target_observation_carries_pending_card():
    """End-to-end: when the env enters SELECT_TARGET, the returned observation names the
    spell being resolved."""
    import numpy as np
    from forge2p.sequential_env import InteractionState as IS
    env = SelfPlayEnv(seed=1, decision_point_mode=True, scenario="mirror_timing")
    obs, info = env.reset(seed=1)
    for _ in range(80):
        mask = np.asarray(info["action_mask"], bool)
        pick = None
        for a in np.nonzero(mask)[0]:
            if 0 <= a < env.HAND_SIZE:
                c = env._get_hand_card(int(a))
                if c is not None and not c.is_land():
                    pick = int(a)
                    break
        if pick is None:
            pick = int(np.nonzero(mask)[0][0])
        obs, _, term, trunc, info = env.step(pick)
        if env._interaction_state == IS.SELECT_TARGET:
            assert obs["pending_action"]["interaction_state"] == "SELECT_TARGET"
            assert obs["pending_action"]["card_id"] is not None
            env.close()
            return
        if term or trunc:
            obs, info = env.reset(seed=1)
    env.close()
    raise AssertionError("never reached SELECT_TARGET")
