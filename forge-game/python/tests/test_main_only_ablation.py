"""Tests for the MAIN_ONLY ablation arm (docs/INSTANT_TIMING_PLAN.md step 5).

Arm A (MAIN_ONLY, main_only_instants=True) suppresses off-turn instant casts so
instants degrade to sorcery speed. Arm B (RESPONSE_WINDOWS, default) permits them.
Both run on the identical decision-point wrapper so only WHEN instants may be cast
differs.
"""

import numpy as np

from forge2p.card import Card
from forge2p.game import Game
from forge2p.rules import GameRules
from forge2p.sequential_env import SequentialForge2PEnv
from forge2p.rl.aggro_bot import AggroBot
from forge2p.rl.rl_self_play import SelfPlayEnv
from forge2p.zone import ZoneType

from .helpers import build_player


def _offturn_bolt_env(main_only: bool):
    """Construct a state where the NON-active player holds a castable Lightning Bolt
    with priority, and return (env, bolt hand-slot index)."""
    game = Game(players=[build_player(1, "P1"), build_player(2, "P2")], rules=GameRules())
    game.start()
    active = game.active_player
    defender = game.opponents(active.player_id)[0]

    hand = defender.zone(ZoneType.HAND)
    for c in list(hand):
        hand.remove(c)
    defender.mana_pool.add("R", 1)  # enough to pay for the Bolt
    bolt = Card(card_id=9002, name="Lightning Bolt", owner_id=defender.player_id,
                mana_cost="R", types=("Instant",), target_types=("Player", "Creature"))
    hand.add(bolt)

    game.pass_priority()  # active -> defender, empty stack, NEUTRAL off-turn window
    assert game.priority_player.player_id == defender.player_id

    # decision_point_mode off so we can inspect the raw mask without auto-passing.
    env = SequentialForge2PEnv(game, decision_point_mode=False, main_only_instants=main_only)
    env._update_mask()
    return env, env.OFFSET_HAND  # bolt is the only hand card -> slot 0


def test_main_only_suppresses_offturn_instant():
    env, slot = _offturn_bolt_env(main_only=True)
    assert not env._valid_mask[slot], "MAIN_ONLY should hide the off-turn instant cast"
    # the player can still always pass
    assert env._valid_mask[env.OFFSET_PASS]


def test_response_windows_offers_offturn_instant():
    env, slot = _offturn_bolt_env(main_only=False)
    assert env._valid_mask[slot], "RESPONSE_WINDOWS should offer the off-turn instant cast"


def test_main_only_still_allows_onturn_instant():
    """The restriction is off-turn only: the active player may cast its own instants."""
    game = Game(players=[build_player(1, "P1"), build_player(2, "P2")], rules=GameRules())
    game.start()
    active = game.active_player
    hand = active.zone(ZoneType.HAND)
    for c in list(hand):
        hand.remove(c)
    active.mana_pool.add("R", 1)
    bolt = Card(card_id=9003, name="Lightning Bolt", owner_id=active.player_id,
                mana_cost="R", types=("Instant",), target_types=("Player", "Creature"))
    hand.add(bolt)

    env = SequentialForge2PEnv(game, decision_point_mode=False, main_only_instants=True)
    env._update_mask()
    assert env._valid_mask[env.OFFSET_HAND], "on-turn instants must not be suppressed"


def test_main_only_arm_never_offers_offturn_instants_in_rollout():
    """End-to-end: across a full timing episode the MAIN_ONLY arm never exposes an
    off-turn instant cast to the priority player."""
    for seed in (1, 7, 21):
        env = SelfPlayEnv(seed=seed, alternate_starting_player=False,
                          decision_point_mode=True, scenario="timing",
                          main_only_instants=True)
        bot = AggroBot(env)
        agent_id = env.game.players[0].player_id
        _, info = env.reset(seed=seed)
        done = False
        steps = 0
        while not done and steps < 1500:
            mask = np.asarray(info["action_mask"], dtype=bool)
            game = env.game
            pp = game.priority_player
            if info["interaction_state"] == "NEUTRAL" and pp.player_id != game.active_player.player_id:
                for i, card in enumerate(list(pp.zone(ZoneType.HAND))[: env.HAND_SIZE]):
                    assert not (card.is_type("INSTANT") and mask[env.OFFSET_HAND + i])
            acting = pp.player_id
            if acting == agent_id:
                action = int(np.nonzero(mask)[0][0])
            else:
                action, *_ = bot.act(None, info["action_mask"], game, (None, None), acting)
                action = int(action)
            _, _, terminated, truncated, info = env.step(action)
            done = terminated or truncated
            steps += 1
        env.close()
