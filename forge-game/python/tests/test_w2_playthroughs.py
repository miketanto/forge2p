"""Tests for W2 Complex Playthroughs.

Validates keyword combat, triggered abilities, and multi-step interactions
flow correctly through the SequentialForge2PEnv 54-slot action API.
"""

from __future__ import annotations

import pytest

from forge2p.playthroughs.w2_complex_playthroughs import (
    run_scenario_d,
    run_scenario_e,
    run_scenario_f,
)
from forge2p.playthroughs.playthrough_utils import PlaythroughResult


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _assert_basic_validity(result: PlaythroughResult) -> None:
    for ok, msg in result.assertions:
        assert ok, f"Assertion failed: {msg}"


def _find_steps(result: PlaythroughResult, predicate) -> list:
    return [s for s in result.steps if predicate(s)]


# ---------------------------------------------------------------------------
# Scenario D: Keywords in Combat
# ---------------------------------------------------------------------------

class TestScenarioD:
    @pytest.fixture(autouse=True)
    def _run(self):
        self.result = run_scenario_d(seed=42)

    def test_completes(self):
        assert self.result.winner is not None

    def test_assertions_pass(self):
        _assert_basic_validity(self.result)

    def test_keyword_creatures_cast(self):
        kw_names = ("Sky Guardian", "First Striker", "Trampling Beast",
                     "Longbow Archer", "Deadly Viper")
        cast_steps = _find_steps(
            self.result,
            lambda s: "Play/Cast" in s.action_desc and any(n in s.action_desc for n in kw_names),
        )
        assert len(cast_steps) >= 2, f"Only {len(cast_steps)} keyword creatures cast"

    def test_attacks_declared(self):
        attack_steps = _find_steps(self.result, lambda s: "Attack with" in s.action_desc)
        assert len(attack_steps) > 0, "No attack declarations"

    def test_combat_damage_phase(self):
        phases = set(s.phase for s in self.result.steps)
        assert "COMBAT_DAMAGE" in phases, "Never reached COMBAT_DAMAGE phase"

    def test_blocking_occurred(self):
        block_steps = _find_steps(
            self.result,
            lambda s: "Block" in s.action_desc,
        )
        assert len(block_steps) > 0, "No blocking actions"

    def test_life_changed(self):
        assert self.result.life_p1 < 20 or self.result.life_p2 < 20


# ---------------------------------------------------------------------------
# Scenario E: Triggered Abilities
# ---------------------------------------------------------------------------

class TestScenarioE:
    @pytest.fixture(autouse=True)
    def _run(self):
        self.result = run_scenario_e(seed=42)

    def test_completes(self):
        assert self.result.winner is not None

    def test_assertions_pass(self):
        _assert_basic_validity(self.result)

    def test_soul_warden_cast(self):
        sw_steps = _find_steps(
            self.result,
            lambda s: "Soul Warden" in s.action_desc and "Play/Cast" in s.action_desc,
        )
        assert len(sw_steps) >= 1, "Soul Warden never cast"

    def test_blood_artist_cast(self):
        ba_steps = _find_steps(
            self.result,
            lambda s: "Blood Artist" in s.action_desc and "Play/Cast" in s.action_desc,
        )
        assert len(ba_steps) >= 1, "Blood Artist never cast"

    def test_firebrand_archer_cast(self):
        fa_steps = _find_steps(
            self.result,
            lambda s: "Firebrand Archer" in s.action_desc and "Play/Cast" in s.action_desc,
        )
        assert len(fa_steps) >= 1, "Firebrand Archer never cast"

    def test_trigger_caused_life_change(self):
        # Soul Warden / Blood Artist should cause life to fluctuate.
        # Check that Alice's life increased at some point (Soul Warden gain)
        # or that life differentials are not purely decreasing.
        life_went_up = False
        for i in range(1, len(self.result.steps)):
            prev = self.result.steps[i - 1].life_p1
            curr = self.result.steps[i].life_p1
            if curr > prev:
                life_went_up = True
                break
        assert life_went_up, "Alice's life never increased (expected Soul Warden/Blood Artist triggers)"

    def test_targeting_occurred(self):
        target_steps = _find_steps(self.result, lambda s: "Target" in s.action_desc)
        assert len(target_steps) > 0, "No targeting actions (Lightning Bolt should have targeted)"

    def test_interaction_states(self):
        states = set(s.interaction_state for s in self.result.steps)
        assert "SELECT_TARGET" in states, "SELECT_TARGET state never reached"


# ---------------------------------------------------------------------------
# Scenario F: Multi-Step Interactions
# ---------------------------------------------------------------------------

class TestScenarioF:
    @pytest.fixture(autouse=True)
    def _run(self):
        self.result = run_scenario_f(seed=42)

    def test_completes(self):
        assert self.result.winner is not None

    def test_assertions_pass(self):
        _assert_basic_validity(self.result)

    def test_murder_cast(self):
        murder_steps = _find_steps(
            self.result,
            lambda s: "Murder" in s.action_desc,
        )
        assert len(murder_steps) >= 1, "Murder never cast"

    def test_select_target_state(self):
        states = set(s.interaction_state for s in self.result.steps)
        assert "SELECT_TARGET" in states, "Never entered SELECT_TARGET (Murder/Bolt should trigger it)"

    def test_multi_attacker_declaration(self):
        """Multiple creatures selected as attackers before confirm."""
        confirm_indices = [
            i for i, s in enumerate(self.result.steps)
            if s.action_desc == "Confirm Attackers"
        ]
        multi = 0
        for ci in confirm_indices:
            attacks_before = sum(
                1 for s in self.result.steps[max(0, ci - 20):ci]
                if "Attack with" in s.action_desc
            )
            if attacks_before > 1:
                multi += 1
        assert multi > 0, "No multi-attacker declarations found"

    def test_select_attacker_to_block_state(self):
        block_states = _find_steps(
            self.result,
            lambda s: s.interaction_state == "SELECT_ATTACKER_TO_BLOCK",
        )
        assert len(block_states) > 0, "Never entered SELECT_ATTACKER_TO_BLOCK"

    def test_combat_phases(self):
        phases = set(s.phase for s in self.result.steps)
        assert "DECLARE_ATTACKERS" in phases
        assert "DECLARE_BLOCKERS" in phases
        assert "COMBAT_DAMAGE" in phases

    def test_life_changed(self):
        assert self.result.life_p1 < 20 or self.result.life_p2 < 20
