"""Tests for TempoBot — the competent control heuristic / BC demonstrator for the
instant-timing deck (docs/INSTANT_TIMING_PLAN.md).

These also serve as regression guards on the timing study's core empirical claims:
the Tempo deck is winnable with good play, and off-turn instant timing is worth a
large win-rate margin (the ablation hypothesis, previewed on the heuristic).
"""

import random

import numpy as np

from forge2p.rl.aggro_bot import AggroBot
from forge2p.rl.metrics_logger import TimingMetrics
from forge2p.rl.rl_self_play import SelfPlayEnv
from forge2p.rl.tempo_bot import TempoBot


def _play(main_only: bool, games: int, base_seed: int, track: bool = False):
    wins = 0
    agg = TimingMetrics() if track else None
    for g in range(games):
        seed = base_seed + g
        random.seed(seed)
        env = SelfPlayEnv(seed=seed, alternate_starting_player=False, decision_point_mode=True,
                          scenario="timing", main_only_instants=main_only)
        aggro = AggroBot(env)
        tempo = TempoBot(env)
        pid = env.game.players[0].player_id
        obs, info = env.reset(seed=seed)
        tm = TimingMetrics() if track else None
        done = False
        steps = 0
        while not done and steps < 4000:
            m = np.asarray(info["action_mask"], dtype=bool)
            if not m.any():
                break
            acting = env.game.priority_player.player_id
            if acting == pid:
                a, *_ = tempo.act(obs, info["action_mask"], env.game, (None, None), acting)
                a = int(a)
                if tm is not None:
                    tm.record_step(env, a, pid)
            else:
                a, *_ = aggro.act(obs, info["action_mask"], env.game, (None, None), acting)
                a = int(a)
            obs, _, terminated, truncated, info = env.step(a)
            done = terminated or truncated
            steps += 1
        if env.game.winner == pid:
            wins += 1
        if agg is not None:
            for k, v in tm.finalize_episode().items():
                agg.counts[k] = agg.counts.get(k, 0) + v
        env.close()
    return wins, (agg.counts if agg is not None else None)


def test_tempo_bot_wins_majority_vs_aggro():
    # The Tempo deck is winnable with competent control play (random/aggro-on-Tempo
    # both go 0%; this proves the 0% is cold-start, not deck imbalance).
    wins, _ = _play(main_only=False, games=60, base_seed=4000)
    assert wins / 60 > 0.55, f"TempoBot only won {wins}/60"


def test_offturn_timing_is_worth_a_large_margin():
    # Ablation hypothesis previewed on the heuristic: RESPONSE_WINDOWS >> MAIN_ONLY.
    b_wins, _ = _play(main_only=False, games=60, base_seed=5000)
    a_wins, _ = _play(main_only=True, games=60, base_seed=5000)
    assert b_wins - a_wins >= 12, f"expected a large gap, got B={b_wins} A={a_wins}"


def test_tempo_bot_times_correctly():
    # The metrics should certify TempoBot as a near-perfect timer: it snaps the trick
    # at the blocks-pending window, kills the biggest threat, and never self-burns.
    _, counts = _play(main_only=False, games=40, base_seed=6000, track=True)
    assert counts["ctab_den"] > 0 and counts["ctab_num"] / counts["ctab_den"] > 0.9
    assert counts["rsbt_den"] > 0 and counts["rsbt_num"] / counts["rsbt_den"] > 0.9
    assert counts["m6_num"] == 0  # never burns its own face/creatures
