"""W2 Complex Playthroughs: Keywords in Combat, Triggered Abilities, Multi-Step Interactions.

Each scenario exercises advanced mechanics through the ``SequentialForge2PEnv``
54-slot action API and writes a human-readable log.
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
# Scenario D: Keywords in Combat
# ---------------------------------------------------------------------------

_KEYWORDS_DECK_A: List[DeckEntry] = [
    DeckEntry(count=16, name="Mountain", types=("Land",), mana_production="R"),
    # Flying + Vigilance creature (Serra Angel stats)
    DeckEntry(count=4, name="Sky Guardian", mana_cost="3R", types=("Creature",),
              power=3, toughness=4, keywords={"FLYING", "VIGILANCE"}),
    # First Strike creature
    DeckEntry(count=4, name="First Striker", mana_cost="1R", types=("Creature",),
              power=2, toughness=1, keywords={"FIRST_STRIKE"}),
    # Trample creature
    DeckEntry(count=4, name="Trampling Beast", mana_cost="2R", types=("Creature",),
              power=4, toughness=3, keywords={"TRAMPLE"}),
    # Filler creatures
    DeckEntry(count=8, name="Sparring Recruit", mana_cost="1R", types=("Creature",),
              power=2, toughness=2),
    DeckEntry(count=4, name="Drill Shot", mana_cost="R", types=("Sorcery",),
              target_types=("Player", "Creature")),
]

_KEYWORDS_DECK_B: List[DeckEntry] = [
    DeckEntry(count=16, name="Mountain", types=("Land",), mana_production="R"),
    # Reach creature (can block flyers)
    DeckEntry(count=4, name="Longbow Archer", mana_cost="1R", types=("Creature",),
              power=2, toughness=3, keywords={"REACH"}),
    # Deathtouch creature
    DeckEntry(count=4, name="Deadly Viper", mana_cost="1R", types=("Creature",),
              power=1, toughness=1, keywords={"DEATHTOUCH"}),
    # Filler creatures
    DeckEntry(count=8, name="Training Captain", mana_cost="2R", types=("Creature",),
              power=2, toughness=3),
    DeckEntry(count=4, name="Reserve Infantry", mana_cost="2R", types=("Creature",),
              power=3, toughness=2),
    DeckEntry(count=4, name="Drill Shot", mana_cost="R", types=("Sorcery",),
              target_types=("Player", "Creature")),
]

_KEYWORDS_HAND_A = [
    dict(name="Mountain", types=("Land",), mana_production="R"),
    dict(name="Mountain", types=("Land",), mana_production="R"),
    dict(name="Mountain", types=("Land",), mana_production="R"),
    dict(name="Mountain", types=("Land",), mana_production="R"),
    dict(name="First Striker", mana_cost="1R", types=("Creature",),
         power=2, toughness=1, keywords={"FIRST_STRIKE"}),
    dict(name="Trampling Beast", mana_cost="2R", types=("Creature",),
         power=4, toughness=3, keywords={"TRAMPLE"}),
    dict(name="Sky Guardian", mana_cost="3R", types=("Creature",),
         power=3, toughness=4, keywords={"FLYING", "VIGILANCE"}),
]

_KEYWORDS_HAND_B = [
    dict(name="Mountain", types=("Land",), mana_production="R"),
    dict(name="Mountain", types=("Land",), mana_production="R"),
    dict(name="Mountain", types=("Land",), mana_production="R"),
    dict(name="Mountain", types=("Land",), mana_production="R"),
    dict(name="Longbow Archer", mana_cost="1R", types=("Creature",),
         power=2, toughness=3, keywords={"REACH"}),
    dict(name="Deadly Viper", mana_cost="1R", types=("Creature",),
         power=1, toughness=1, keywords={"DEATHTOUCH"}),
    dict(name="Training Captain", mana_cost="2R", types=("Creature",),
         power=2, toughness=3),
]


def run_scenario_d(seed: int = 42) -> PlaythroughResult:
    """Scenario D: Keywords in Combat — flying, first strike, trample, reach, deathtouch."""
    game = build_game_with_decks(
        _KEYWORDS_DECK_A, _KEYWORDS_DECK_B,
        p1_hand=_KEYWORDS_HAND_A, p2_hand=_KEYWORDS_HAND_B,
        seed=seed, p1_name="Alice", p2_name="Bob",
    )
    env = _make_env(game)
    bot_fn = make_aggressive_bot_fn(env)
    return run_playthrough(
        env, bot_fn,
        scenario_name="Keywords in Combat",
        output_dir=OUTPUT_DIR,
        seed=seed,
        p1_deck_desc="Mountain x16, Sky Guardian x4 (flying/vigilance), First Striker x4, Trampling Beast x4, Sparring Recruit x8, Drill Shot x4",
        p2_deck_desc="Mountain x16, Longbow Archer x4 (reach), Deadly Viper x4 (deathtouch), Training Captain x8, Reserve Infantry x4, Drill Shot x4",
    )


# ---------------------------------------------------------------------------
# Scenario E: Triggered Abilities
# ---------------------------------------------------------------------------

_TRIGGERS_DECK_A: List[DeckEntry] = [
    DeckEntry(count=16, name="Mountain", types=("Land",), mana_production="R"),
    # Soul Warden: gains 1 life on every creature ETB
    DeckEntry(count=4, name="Soul Warden", mana_cost="R", types=("Creature",),
              power=1, toughness=1),
    # Blood Artist: opponent loses 1, you gain 1 on creature death
    DeckEntry(count=4, name="Blood Artist", mana_cost="1R", types=("Creature",),
              power=0, toughness=1),
    DeckEntry(count=8, name="Sparring Recruit", mana_cost="1R", types=("Creature",),
              power=2, toughness=2),
    DeckEntry(count=4, name="Training Captain", mana_cost="2R", types=("Creature",),
              power=2, toughness=3),
    DeckEntry(count=4, name="Drill Shot", mana_cost="R", types=("Sorcery",),
              target_types=("Player", "Creature")),
]

_TRIGGERS_DECK_B: List[DeckEntry] = [
    DeckEntry(count=16, name="Mountain", types=("Land",), mana_production="R"),
    # Firebrand Archer: deals 1 to each opponent on noncreature cast
    DeckEntry(count=4, name="Firebrand Archer", mana_cost="1R", types=("Creature",),
              power=2, toughness=1),
    DeckEntry(count=6, name="Lightning Bolt", mana_cost="R", types=("Instant",),
              target_types=("Player", "Creature")),
    DeckEntry(count=6, name="Sparring Recruit", mana_cost="1R", types=("Creature",),
              power=2, toughness=2),
    DeckEntry(count=4, name="Training Captain", mana_cost="2R", types=("Creature",),
              power=2, toughness=3),
    DeckEntry(count=4, name="Reserve Infantry", mana_cost="2R", types=("Creature",),
              power=3, toughness=2),
]

_TRIGGERS_HAND_A = [
    dict(name="Mountain", types=("Land",), mana_production="R"),
    dict(name="Mountain", types=("Land",), mana_production="R"),
    dict(name="Mountain", types=("Land",), mana_production="R"),
    dict(name="Soul Warden", mana_cost="R", types=("Creature",), power=1, toughness=1),
    dict(name="Blood Artist", mana_cost="1R", types=("Creature",), power=0, toughness=1),
    dict(name="Sparring Recruit", mana_cost="1R", types=("Creature",), power=2, toughness=2),
    dict(name="Training Captain", mana_cost="2R", types=("Creature",), power=2, toughness=3),
]

_TRIGGERS_HAND_B = [
    dict(name="Mountain", types=("Land",), mana_production="R"),
    dict(name="Mountain", types=("Land",), mana_production="R"),
    dict(name="Mountain", types=("Land",), mana_production="R"),
    dict(name="Firebrand Archer", mana_cost="1R", types=("Creature",), power=2, toughness=1),
    dict(name="Lightning Bolt", mana_cost="R", types=("Instant",),
         target_types=("Player", "Creature")),
    dict(name="Lightning Bolt", mana_cost="R", types=("Instant",),
         target_types=("Player", "Creature")),
    dict(name="Sparring Recruit", mana_cost="1R", types=("Creature",), power=2, toughness=2),
]


def run_scenario_e(seed: int = 42) -> PlaythroughResult:
    """Scenario E: Triggered Abilities — Soul Warden, Blood Artist, Firebrand Archer."""
    game = build_game_with_decks(
        _TRIGGERS_DECK_A, _TRIGGERS_DECK_B,
        p1_hand=_TRIGGERS_HAND_A, p2_hand=_TRIGGERS_HAND_B,
        seed=seed, p1_name="Alice", p2_name="Bob",
    )
    env = _make_env(game)
    bot_fn = make_aggressive_bot_fn(env)
    return run_playthrough(
        env, bot_fn,
        scenario_name="Triggered Abilities",
        output_dir=OUTPUT_DIR,
        seed=seed,
        p1_deck_desc="Mountain x16, Soul Warden x4, Blood Artist x4, Sparring Recruit x8, Training Captain x4, Drill Shot x4",
        p2_deck_desc="Mountain x16, Firebrand Archer x4, Lightning Bolt x6, Sparring Recruit x6, Training Captain x4, Reserve Infantry x4",
    )


# ---------------------------------------------------------------------------
# Scenario F: Multi-Step Interactions
# ---------------------------------------------------------------------------

_MULTISTEP_DECK_A: List[DeckEntry] = [
    DeckEntry(count=16, name="Mountain", types=("Land",), mana_production="R"),
    # Murder: targeted removal (Instant, targets creature)
    DeckEntry(count=4, name="Murder", mana_cost="1R", types=("Instant",),
              target_types=("Creature",)),
    DeckEntry(count=8, name="Sparring Recruit", mana_cost="1R", types=("Creature",),
              power=2, toughness=2),
    DeckEntry(count=8, name="Training Captain", mana_cost="2R", types=("Creature",),
              power=2, toughness=3),
    DeckEntry(count=4, name="Reserve Infantry", mana_cost="2R", types=("Creature",),
              power=3, toughness=2),
]

_MULTISTEP_DECK_B: List[DeckEntry] = [
    DeckEntry(count=16, name="Mountain", types=("Land",), mana_production="R"),
    DeckEntry(count=4, name="Lightning Bolt", mana_cost="R", types=("Instant",),
              target_types=("Player", "Creature")),
    DeckEntry(count=8, name="Sparring Recruit", mana_cost="1R", types=("Creature",),
              power=2, toughness=2),
    DeckEntry(count=8, name="Training Captain", mana_cost="2R", types=("Creature",),
              power=2, toughness=3),
    DeckEntry(count=4, name="Reserve Infantry", mana_cost="2R", types=("Creature",),
              power=3, toughness=2),
]

_MULTISTEP_HAND_A = [
    dict(name="Mountain", types=("Land",), mana_production="R"),
    dict(name="Mountain", types=("Land",), mana_production="R"),
    dict(name="Mountain", types=("Land",), mana_production="R"),
    dict(name="Murder", mana_cost="1R", types=("Instant",), target_types=("Creature",)),
    dict(name="Murder", mana_cost="1R", types=("Instant",), target_types=("Creature",)),
    dict(name="Sparring Recruit", mana_cost="1R", types=("Creature",), power=2, toughness=2),
    dict(name="Training Captain", mana_cost="2R", types=("Creature",), power=2, toughness=3),
]

_MULTISTEP_HAND_B = [
    dict(name="Mountain", types=("Land",), mana_production="R"),
    dict(name="Mountain", types=("Land",), mana_production="R"),
    dict(name="Mountain", types=("Land",), mana_production="R"),
    dict(name="Lightning Bolt", mana_cost="R", types=("Instant",),
         target_types=("Player", "Creature")),
    dict(name="Sparring Recruit", mana_cost="1R", types=("Creature",), power=2, toughness=2),
    dict(name="Training Captain", mana_cost="2R", types=("Creature",), power=2, toughness=3),
    dict(name="Reserve Infantry", mana_cost="2R", types=("Creature",), power=3, toughness=2),
]


def run_scenario_f(seed: int = 42) -> PlaythroughResult:
    """Scenario F: Multi-Step Interactions — targeted removal, multi-attacker, blocking."""
    game = build_game_with_decks(
        _MULTISTEP_DECK_A, _MULTISTEP_DECK_B,
        p1_hand=_MULTISTEP_HAND_A, p2_hand=_MULTISTEP_HAND_B,
        seed=seed, p1_name="Alice", p2_name="Bob",
    )
    env = _make_env(game)
    bot_fn = make_aggressive_bot_fn(env)
    return run_playthrough(
        env, bot_fn,
        scenario_name="Multi-Step Interactions",
        output_dir=OUTPUT_DIR,
        seed=seed,
        p1_deck_desc="Mountain x16, Murder x4, Sparring Recruit x8, Training Captain x8, Reserve Infantry x4",
        p2_deck_desc="Mountain x16, Lightning Bolt x4, Sparring Recruit x8, Training Captain x8, Reserve Infantry x4",
    )


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def run_all(seed: int = 42) -> List[PlaythroughResult]:
    results = []
    for scenario_fn in (run_scenario_d, run_scenario_e, run_scenario_f):
        result = scenario_fn(seed=seed)
        status = "PASS" if result.all_passed else "FAIL"
        print(f"[{status}] {result.scenario_name}: winner={result.winner}, "
              f"steps={result.total_steps}, turns={result.total_turns}")
        results.append(result)
    return results


if __name__ == "__main__":
    run_all()
