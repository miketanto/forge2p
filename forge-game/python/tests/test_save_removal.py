"""save_removal scenario: forced 'respond to removal' puzzle.

The opponent has already cast a Lightning Bolt at the agent's only creature (it is ON THE
STACK) and the agent holds priority + a Combat Trick. The unique creature-preserving line is
to respond with the pump so the creature survives the 3 damage. This isolates the
stack-response-to-removal skill (distinct from trick_gate's combat-block pump) and exercises
the stack-top observation block (the agent must perceive the incoming Bolt + its target).
"""

from __future__ import annotations

import numpy as np

import forge2p.game_action_util  # noqa: F401 — populate effect registry
from forge2p.rl.rl_self_play import SelfPlayEnv
from forge2p.zone import ZoneType

HERO_ID = 70_001


def _env():
    env = SelfPlayEnv(seed=1, scenario="save_removal")
    env.reset(seed=1)
    return env


def _hero_alive(env) -> bool:
    hero = env.game.find_card(HERO_ID)
    return hero is not None and hero.zone is not None and hero.zone.zone_type == ZoneType.BATTLEFIELD


def test_setup_puts_bolt_on_stack_targeting_hero_with_agent_priority():
    env = _env()
    agent = env.game.players[0].player_id
    assert env.game.priority_player.player_id == agent, "agent must hold priority to respond"
    st = env._observation()["stack_top"]
    assert st is not None, "the opponent's Bolt must be on the stack at reset"
    assert st["controller_id"] != agent, "the on-stack spell is the opponent's"
    assert st["target_card_id"] == HERO_ID, "the Bolt targets the agent's creature"
    # the only decisions are cast-the-trick (hand slot 0) or pass
    legal = list(np.nonzero(np.asarray(env._valid_mask, bool))[0])
    assert 0 in legal and env.OFFSET_PASS in legal


def test_passing_lets_the_bolt_kill_the_creature():
    env = _env()
    for _ in range(6):
        if len(env.game.stack) == 0:
            break
        env.step(env.OFFSET_PASS)
    assert not _hero_alive(env), "passing -> Bolt resolves -> the 3-toughness Hero dies"


def test_responding_with_the_pump_saves_the_creature():
    env = _env()
    env.step(0)   # cast Combat Trick (hand slot 0)
    env.step(10)  # target own Hero (board slot 0 -> action 10)
    for _ in range(8):
        if len(env.game.stack) == 0:
            break
        env.step(env.OFFSET_PASS)
    assert _hero_alive(env), "respond with +3/+3 -> Hero survives the Bolt"
