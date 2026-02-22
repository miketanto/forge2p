"""W1 Core Playthroughs: Red Mirror Burn, Creature Combat Gauntlet, Mana Curve Progression.

Each scenario builds a game via the shared utilities, runs it through
``SequentialForge2PEnv`` using ``ScriptedControlBot``, and writes a
human-readable log to ``playthrough_results/``.
"""

from __future__ import annotations

import os
from typing import List

from forge2p.game import Game
from forge2p.sequential_env import SequentialForge2PEnv
from forge2p.playthroughs.playthrough_utils import (
    DeckEntry,
    PlaythroughResult,
    build_game_with_decks,
    configure_game_state,
    make_aggressive_bot_fn,
    run_playthrough,
)

OUTPUT_DIR = os.path.join(os.path.dirname(__file__), "../../../playthrough_results")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_env(game: Game) -> SequentialForge2PEnv:
    env = SequentialForge2PEnv(
        game,
        monotonic_attacker_selection=True,
        forbid_selection_cancellation=True,
    )
    configure_game_state(game)
    env._update_mask()
    return env


# ---------------------------------------------------------------------------
# Scenario A: Red Mirror Burn
# ---------------------------------------------------------------------------

_RED_BURN_DECK: List[DeckEntry] = [
    DeckEntry(count=16, name="Mountain", types=("Land",), mana_production="R"),
    DeckEntry(count=4, name="Lightning Bolt", mana_cost="R", types=("Instant",),
              target_types=("Player", "Creature")),
    DeckEntry(count=4, name="Drill Shot", mana_cost="R", types=("Sorcery",),
              target_types=("Player", "Creature")),
    DeckEntry(count=8, name="Sparring Recruit", mana_cost="1R", types=("Creature",),
              power=2, toughness=2),
    DeckEntry(count=4, name="Training Captain", mana_cost="2R", types=("Creature",),
              power=2, toughness=3),
    DeckEntry(count=4, name="Reserve Infantry", mana_cost="2R", types=("Creature",),
              power=3, toughness=2),
]

_RED_BURN_HAND = [
    dict(name="Mountain", types=("Land",), mana_production="R"),
    dict(name="Mountain", types=("Land",), mana_production="R"),
    dict(name="Lightning Bolt", mana_cost="R", types=("Instant",),
         target_types=("Player", "Creature")),
    dict(name="Drill Shot", mana_cost="R", types=("Sorcery",),
         target_types=("Player", "Creature")),
    dict(name="Sparring Recruit", mana_cost="1R", types=("Creature",),
         power=2, toughness=2),
    dict(name="Training Captain", mana_cost="2R", types=("Creature",),
         power=2, toughness=3),
    dict(name="Reserve Infantry", mana_cost="2R", types=("Creature",),
         power=3, toughness=2),
]


def run_scenario_a(seed: int = 42) -> PlaythroughResult:
    """Scenario A: Red Mirror Burn — two red decks battle it out."""
    game = build_game_with_decks(
        _RED_BURN_DECK, _RED_BURN_DECK,
        p1_hand=_RED_BURN_HAND, p2_hand=_RED_BURN_HAND,
        seed=seed, p1_name="Alice", p2_name="Bob",
    )
    env = _make_env(game)
    bot_fn = make_aggressive_bot_fn(env)
    return run_playthrough(
        env, bot_fn,
        scenario_name="Red Mirror Burn",
        output_dir=OUTPUT_DIR,
        seed=seed,
        p1_deck_desc="Mountain x16, Lightning Bolt x4, Drill Shot x4, Sparring Recruit x8, Training Captain x4, Reserve Infantry x4",
        p2_deck_desc="Mountain x16, Lightning Bolt x4, Drill Shot x4, Sparring Recruit x8, Training Captain x4, Reserve Infantry x4",
    )


# ---------------------------------------------------------------------------
# Scenario B: Creature Combat Gauntlet
# ---------------------------------------------------------------------------

_COMBAT_DECK: List[DeckEntry] = [
    DeckEntry(count=16, name="Mountain", types=("Land",), mana_production="R"),
    DeckEntry(count=8, name="Sparring Recruit", mana_cost="1R", types=("Creature",),
              power=2, toughness=2),
    DeckEntry(count=8, name="Training Captain", mana_cost="2R", types=("Creature",),
              power=2, toughness=3),
    DeckEntry(count=8, name="Reserve Infantry", mana_cost="2R", types=("Creature",),
              power=3, toughness=2),
]

_COMBAT_HAND_P1 = [
    dict(name="Mountain", types=("Land",), mana_production="R"),
    dict(name="Mountain", types=("Land",), mana_production="R"),
    dict(name="Mountain", types=("Land",), mana_production="R"),
    dict(name="Sparring Recruit", mana_cost="1R", types=("Creature",), power=2, toughness=2),
    dict(name="Sparring Recruit", mana_cost="1R", types=("Creature",), power=2, toughness=2),
    dict(name="Training Captain", mana_cost="2R", types=("Creature",), power=2, toughness=3),
    dict(name="Reserve Infantry", mana_cost="2R", types=("Creature",), power=3, toughness=2),
]

_COMBAT_HAND_P2 = [
    dict(name="Mountain", types=("Land",), mana_production="R"),
    dict(name="Mountain", types=("Land",), mana_production="R"),
    dict(name="Mountain", types=("Land",), mana_production="R"),
    dict(name="Sparring Recruit", mana_cost="1R", types=("Creature",), power=2, toughness=2),
    dict(name="Training Captain", mana_cost="2R", types=("Creature",), power=2, toughness=3),
    dict(name="Training Captain", mana_cost="2R", types=("Creature",), power=2, toughness=3),
    dict(name="Reserve Infantry", mana_cost="2R", types=("Creature",), power=3, toughness=2),
]


def run_scenario_b(seed: int = 42) -> PlaythroughResult:
    """Scenario B: Creature Combat Gauntlet — creatures-only decks."""
    game = build_game_with_decks(
        _COMBAT_DECK, _COMBAT_DECK,
        p1_hand=_COMBAT_HAND_P1, p2_hand=_COMBAT_HAND_P2,
        seed=seed, p1_name="Alice", p2_name="Bob",
    )
    env = _make_env(game)
    bot_fn = make_aggressive_bot_fn(env)
    return run_playthrough(
        env, bot_fn,
        scenario_name="Creature Combat Gauntlet",
        output_dir=OUTPUT_DIR,
        seed=seed,
        p1_deck_desc="Mountain x16, Sparring Recruit x8, Training Captain x8, Reserve Infantry x8",
        p2_deck_desc="Mountain x16, Sparring Recruit x8, Training Captain x8, Reserve Infantry x8",
    )


# ---------------------------------------------------------------------------
# Scenario C: Mana Curve Progression
# ---------------------------------------------------------------------------

_CURVE_DECK: List[DeckEntry] = [
    DeckEntry(count=17, name="Mountain", types=("Land",), mana_production="R"),
    # 1-drop (R): we use Drill Shot as the only R-cost card that can be "aggressive"
    # but for creatures, let's use a 1/1 vanilla for 1 mana
    DeckEntry(count=6, name="Sparring Recruit", mana_cost="1R", types=("Creature",),
              power=2, toughness=2),
    DeckEntry(count=6, name="Training Captain", mana_cost="2R", types=("Creature",),
              power=2, toughness=3),
    DeckEntry(count=6, name="Reserve Infantry", mana_cost="2R", types=("Creature",),
              power=3, toughness=2),
    DeckEntry(count=5, name="Drill Shot", mana_cost="R", types=("Sorcery",),
              target_types=("Player", "Creature")),
]

_CURVE_HAND_P1 = [
    dict(name="Mountain", types=("Land",), mana_production="R"),
    dict(name="Mountain", types=("Land",), mana_production="R"),
    dict(name="Mountain", types=("Land",), mana_production="R"),
    dict(name="Drill Shot", mana_cost="R", types=("Sorcery",),
         target_types=("Player", "Creature")),
    dict(name="Sparring Recruit", mana_cost="1R", types=("Creature",), power=2, toughness=2),
    dict(name="Training Captain", mana_cost="2R", types=("Creature",), power=2, toughness=3),
    dict(name="Reserve Infantry", mana_cost="2R", types=("Creature",), power=3, toughness=2),
]

_CURVE_HAND_P2 = [
    dict(name="Mountain", types=("Land",), mana_production="R"),
    dict(name="Mountain", types=("Land",), mana_production="R"),
    dict(name="Mountain", types=("Land",), mana_production="R"),
    dict(name="Sparring Recruit", mana_cost="1R", types=("Creature",), power=2, toughness=2),
    dict(name="Sparring Recruit", mana_cost="1R", types=("Creature",), power=2, toughness=2),
    dict(name="Training Captain", mana_cost="2R", types=("Creature",), power=2, toughness=3),
    dict(name="Reserve Infantry", mana_cost="2R", types=("Creature",), power=3, toughness=2),
]


def run_scenario_c(seed: int = 42) -> PlaythroughResult:
    """Scenario C: Mana Curve Progression — casting at each mana tier."""
    game = build_game_with_decks(
        _CURVE_DECK, _CURVE_DECK,
        p1_hand=_CURVE_HAND_P1, p2_hand=_CURVE_HAND_P2,
        seed=seed, p1_name="Alice", p2_name="Bob",
    )
    env = _make_env(game)
    bot_fn = make_aggressive_bot_fn(env)
    return run_playthrough(
        env, bot_fn,
        scenario_name="Mana Curve Progression",
        output_dir=OUTPUT_DIR,
        seed=seed,
        p1_deck_desc="Mountain x17, Sparring Recruit x6, Training Captain x6, Reserve Infantry x6, Drill Shot x5",
        p2_deck_desc="Mountain x17, Sparring Recruit x6, Training Captain x6, Reserve Infantry x6, Drill Shot x5",
    )


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def run_all(seed: int = 42) -> List[PlaythroughResult]:
    results = []
    for scenario_fn in (run_scenario_a, run_scenario_b, run_scenario_c):
        result = scenario_fn(seed=seed)
        status = "PASS" if result.all_passed else "FAIL"
        print(f"[{status}] {result.scenario_name}: winner={result.winner}, "
              f"steps={result.total_steps}, turns={result.total_turns}")
        results.append(result)
    return results


if __name__ == "__main__":
    run_all()
