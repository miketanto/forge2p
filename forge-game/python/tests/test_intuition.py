"""Tests for the counterfactual-sweep harness + beatdown index (intuition framework)."""

from __future__ import annotations

import forge2p.game_action_util  # noqa: F401 — populate effect registry
from forge2p.rl import intuition as I
from forge2p.rl.metrics_logger import beatdown_index_from_game


def test_beatdown_index_sign():
    # Agent racing ahead (fast clock, low opp life, high own life) -> B > 0 (beatdown).
    assert I.beatdown_index(La=10, Lo=4, Ca=4, opp_powers=[2]) > 0
    # Agent behind (low life, slow clock, high opp life, fast opp clock) -> B < 0 (control).
    assert I.beatdown_index(La=4, Lo=12, Ca=2, opp_powers=[5, 3]) < 0


def test_oracle_returns_valid_class_and_flips():
    # Known face cell (race-or-die corner) and creature cell (stabilize corner) from the
    # verified 2D grid (Ca=3, opp=[5,3]).
    assert I.oracle_correct(La=2, Lo=4, Ca=3, opp_powers=[5, 3]) == "face"
    assert I.oracle_correct(La=10, Lo=10, Ca=3, opp_powers=[5, 3]) == "creature"
    for r in (I.oracle_correct(La=6, Lo=6, Ca=3, opp_powers=[5, 3]),):
        assert r in ("face", "creature", "either", "neither")


def test_beatdown_index_from_game_on_constructed_board():
    env = I.build_race_env(La=10, Lo=4, Ca=4, opp_powers=[2], seed=1)
    me = env.game.players[0].player_id
    B = beatdown_index_from_game(env.game, me)
    assert B is not None and B > 0  # agent is the beatdown on this board
    env.close()


def test_counterfactual_sweep_runs():
    rows = I.counterfactual_sweep(
        I.oracle_policy, base=dict(La=8, Lo=8, Ca=3, opp_powers=[5, 3]),
        axis="Lo", grid=[4, 8, 12],
    )
    assert len(rows) == 3
    for r in rows:
        assert set(r) >= {"Lo", "B", "policy", "oracle"}
        assert r["policy"] in ("face", "creature", "either", "neither", "hold", "own", "other")


def test_probe_policy_classifies(monkeypatch):
    # A trivial deterministic "policy" that always bolts the opponent's face.
    class FacePolicy:
        def initial_state(self, batch_size=1, device=None):
            import torch
            return torch.zeros(1), torch.zeros(1)

        def act(self, obs, mask, game, state, acting, epsilon=0.0, deterministic=False):
            import torch
            # find the bolt hand slot if at NEUTRAL, else target opp face
            from forge2p.sequential_env import InteractionState as IS
            env_state = None
            # We can't see the env here; rely on mask offsets. Hand slots 0-9, opp player 50.
            # Prefer opp-player (target) if legal (SELECT_TARGET); else the first legal hand slot.
            legal = [i for i, m in enumerate(mask) if m]
            OPP_PLAYER = 50
            pick = OPP_PLAYER if (OPP_PLAYER < len(mask) and mask[OPP_PLAYER]) else legal[0]
            return pick, pick, torch.tensor(0.0), torch.tensor(0.0), state, torch.zeros(1)

    decision = I.probe_policy(FacePolicy(), La=8, Lo=5, Ca=3, opp_powers=[5, 3], seed=0)
    assert decision in ("face", "creature", "own", "hold", "other")
