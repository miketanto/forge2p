"""Tests for W1 Core Playthroughs.

Validates that each scenario completes, rewards are correct, action masks are valid,
and key game events are observed (land play, targeting, combat phases).
"""

from __future__ import annotations

import pytest

from forge2p.playthroughs.w1_core_playthroughs import (
    run_scenario_a,
    run_scenario_b,
    run_scenario_c,
)
from forge2p.playthroughs.playthrough_utils import PlaythroughResult


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _assert_basic_validity(result: PlaythroughResult) -> None:
    """Check all built-in assertions passed."""
    for ok, msg in result.assertions:
        assert ok, f"Assertion failed: {msg}"


def _find_steps(result: PlaythroughResult, predicate) -> list:
    return [s for s in result.steps if predicate(s)]


# ---------------------------------------------------------------------------
# Scenario A: Red Mirror Burn
# ---------------------------------------------------------------------------

class TestScenarioA:
    @pytest.fixture(autouse=True)
    def _run(self):
        self.result = run_scenario_a(seed=42)

    def test_completes(self):
        assert self.result.winner is not None

    def test_assertions_pass(self):
        _assert_basic_validity(self.result)

    def test_land_was_played(self):
        land_steps = _find_steps(self.result, lambda s: "Play/Cast" in s.action_desc and "Mountain" in s.action_desc)
        assert len(land_steps) > 0, "No land plays detected"

    def test_spell_was_cast(self):
        spell_steps = _find_steps(
            self.result,
            lambda s: "Play/Cast" in s.action_desc and (
                "Lightning Bolt" in s.action_desc or "Drill Shot" in s.action_desc
            ),
        )
        assert len(spell_steps) > 0, "No burn spells cast"

    def test_targeting_occurred(self):
        target_steps = _find_steps(
            self.result,
            lambda s: "Target" in s.action_desc,
        )
        assert len(target_steps) > 0, "No targeting actions observed"

    def test_combat_phases_reached(self):
        attack_steps = _find_steps(self.result, lambda s: s.phase == "DECLARE_ATTACKERS")
        assert len(attack_steps) > 0, "Never reached DECLARE_ATTACKERS phase"

    def test_life_changed(self):
        # At least one player should have taken damage
        assert self.result.life_p1 < 20 or self.result.life_p2 < 20

    def test_game_ended_properly(self):
        # Game can end by life=0 or deckout; either way winner is determined
        winner = self.result.winner
        assert winner in ("Alice", "Bob")


# ---------------------------------------------------------------------------
# Scenario B: Creature Combat Gauntlet
# ---------------------------------------------------------------------------

class TestScenarioB:
    @pytest.fixture(autouse=True)
    def _run(self):
        self.result = run_scenario_b(seed=42)

    def test_completes(self):
        assert self.result.winner is not None

    def test_assertions_pass(self):
        _assert_basic_validity(self.result)

    def test_creatures_were_cast(self):
        creature_steps = _find_steps(
            self.result,
            lambda s: "Play/Cast" in s.action_desc and (
                "Sparring Recruit" in s.action_desc
                or "Training Captain" in s.action_desc
                or "Reserve Infantry" in s.action_desc
            ),
        )
        assert len(creature_steps) > 0, "No creatures were cast"

    def test_attackers_declared(self):
        attack_steps = _find_steps(self.result, lambda s: "Attack with" in s.action_desc)
        assert len(attack_steps) > 0, "No attackers declared"

    def test_combat_damage_dealt(self):
        # Life should change purely from combat
        assert self.result.life_p1 < 20 or self.result.life_p2 < 20

    def test_confirm_attackers(self):
        confirm_steps = _find_steps(self.result, lambda s: "Confirm Attackers" in s.action_desc)
        assert len(confirm_steps) > 0, "No attacker confirmations"


# ---------------------------------------------------------------------------
# Scenario C: Mana Curve Progression
# ---------------------------------------------------------------------------

class TestScenarioC:
    @pytest.fixture(autouse=True)
    def _run(self):
        self.result = run_scenario_c(seed=42)

    def test_completes(self):
        assert self.result.winner is not None

    def test_assertions_pass(self):
        _assert_basic_validity(self.result)

    def test_multiple_lands_played(self):
        land_steps = _find_steps(self.result, lambda s: "Play/Cast" in s.action_desc and "Mountain" in s.action_desc)
        assert len(land_steps) >= 3, f"Only {len(land_steps)} lands played, expected >=3"

    def test_multiple_creature_types_cast(self):
        names_cast = set()
        for s in self.result.steps:
            if "Play/Cast" in s.action_desc:
                for name in ("Sparring Recruit", "Training Captain", "Reserve Infantry"):
                    if name in s.action_desc:
                        names_cast.add(name)
        assert len(names_cast) >= 2, f"Only cast {names_cast}, expected >=2 different creature types"

    def test_phase_progression(self):
        phases_seen = set(s.phase for s in self.result.steps)
        assert "MAIN_PRECOMBAT" in phases_seen
        assert "DECLARE_ATTACKERS" in phases_seen

    def test_pass_priority_used(self):
        pass_steps = _find_steps(self.result, lambda s: "Pass Priority" in s.action_desc)
        assert len(pass_steps) > 0, "No priority passes observed"
