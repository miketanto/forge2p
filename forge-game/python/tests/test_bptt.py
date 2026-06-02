"""Truncated-BPTT update trains the encoder (which the flat update leaves frozen)."""

from __future__ import annotations

import torch

from forge2p.rl.aggro_bot import AggroBot
from forge2p.rl.rl_self_play import SelfPlayEnv
from forge2p.rl.training.rl_self_play_ppo_lstm_encoder import (
    PPOSelfPlayEncoderConfig, _policy_for_config, ppo_update, ppo_update_bptt, run_episode,
)


def _rollout(cfg, n=6):
    pol = _policy_for_config(cfg)
    env = SelfPlayEnv(seed=1, scenario=cfg.scenario, decision_point_mode=True)
    bot = AggroBot(env)
    eps = [run_episode(env, pol, opponent_policy=bot, episode_seed=e,
                       gamma=cfg.gamma, gae_lambda=cfg.gae_lambda)[0] for e in range(n)]
    env.close()
    return pol, eps


def _grad_counts(module):
    have = sum(1 for p in module.parameters() if p.grad is not None and p.grad.abs().sum() > 0)
    none = sum(1 for p in module.parameters() if p.grad is None)
    return have, none


def test_flat_update_leaves_encoder_frozen():
    cfg = PPOSelfPlayEncoderConfig(scenario="trick_gate", decision_point_mode=True, min_batch_size=8)
    pol, eps = _rollout(cfg)
    flat = [t for ep in eps for t in ep]
    opt = torch.optim.Adam(pol.parameters(), lr=1e-3)
    ppo_update(pol, opt, flat, cfg)
    have, none = _grad_counts(pol.encoder)
    assert have == 0 and none > 0  # encoder gets NO gradient in the flat update


def test_bptt_update_trains_the_encoder():
    cfg = PPOSelfPlayEncoderConfig(scenario="trick_gate", decision_point_mode=True,
                                   bptt=True, min_batch_size=8)
    pol, eps = _rollout(cfg)
    opt = torch.optim.Adam(pol.parameters(), lr=1e-3)
    ppo_update_bptt(pol, opt, eps, cfg)
    have, _ = _grad_counts(pol.encoder)
    assert have > 0  # BPTT re-runs the encoder -> it gets real gradients
    # and the recurrent core still trains
    core_have, _ = _grad_counts(pol.core)
    assert core_have > 0
