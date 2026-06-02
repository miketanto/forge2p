"""Tests for the trick_gate forced-timing puzzle scenario.

The defining property: the ONLY winning line is pumping the blocker with the Combat
Trick at the pre-CONFIRM blocks-pending window. Block-without-pump must lose. This
locks the reward gradient the timing study depends on.
"""

from __future__ import annotations

import numpy as np

from forge2p.phase import PhaseType
from forge2p.rl.aggro_bot import AggroBot
from forge2p.rl.rl_self_play import SelfPlayEnv
from forge2p.sequential_env import InteractionState as IS
from forge2p.zone import ZoneType


def _my_creature_slot(env):
    board = sorted(env.game.players[0].zone(ZoneType.BATTLEFIELD), key=lambda c: c.card_id)
    for i, c in enumerate(board):
        if c.is_creature():
            return env.OFFSET_MY_BOARD + i
    return None


def _trick_slot(env):
    for i, c in enumerate(env.game.players[0].zone(ZoneType.HAND)):
        if c.name == "Combat Trick":
            return env.OFFSET_HAND + i
    return None


def _ogre_slot(env, biggest=True):
    board = sorted(env.game.players[1].zone(ZoneType.BATTLEFIELD), key=lambda c: c.card_id)
    pick, best = None, (-1 if biggest else 999)
    for i, c in enumerate(board):
        if not c.is_creature():
            continue
        if (biggest and c.effective_power > best) or (not biggest and c.effective_power < best):
            best = c.effective_power
            pick = env.OFFSET_OPP_BOARD + i
    return pick


def _defender_action(env, mask, pump, pumped):
    st = env._interaction_state
    legal = [i for i, m in enumerate(mask) if m]
    if st == IS.SELECT_TARGET:
        hs = _my_creature_slot(env)
        return hs if (hs is not None and mask[hs]) else legal[0]
    if st == IS.SELECT_ATTACKER_TO_BLOCK:
        os_ = _ogre_slot(env)
        return os_ if (os_ is not None and mask[os_]) else legal[0]
    if st != IS.NEUTRAL:
        return legal[0]
    phase = env.game.phase_handler.current_phase
    me = env.game.players[0].player_id
    active = env.game.active_player.player_id
    if phase == PhaseType.DECLARE_BLOCKERS and active != me:
        hs = _my_creature_slot(env)
        if not env._pending_blocks and hs is not None and mask[hs]:
            return hs
        ts = _trick_slot(env)
        if pump and env._pending_blocks and not pumped[0] and ts is not None and mask[ts]:
            pumped[0] = True
            return ts
        return env.OFFSET_CONFIRM if env.OFFSET_CONFIRM in legal else (
            env.OFFSET_PASS if env.OFFSET_PASS in legal else legal[0])
    if phase == PhaseType.DECLARE_ATTACKERS and active == me:
        hs = _my_creature_slot(env)
        if hs is not None and mask[hs]:
            return hs
        if env.OFFSET_CONFIRM in legal:
            return env.OFFSET_CONFIRM
    return env.OFFSET_PASS if env.OFFSET_PASS in legal else legal[0]


def _play(seed, pump, scenario="trick_gate"):
    env = SelfPlayEnv(seed=seed, alternate_starting_player=False,
                      decision_point_mode=True, scenario=scenario)
    bot = AggroBot(env)
    me = env.game.players[0].player_id
    obs, info = env.reset(seed=seed)
    pumped = [False]
    done = False
    steps = 0
    while not done and steps < 400:
        acting = env.game.priority_player.player_id
        mask = info["action_mask"]
        if not np.asarray(mask, bool).any():
            break
        if acting == me:
            a = _defender_action(env, mask, pump, pumped)
        else:
            a, *_ = bot.act(obs, mask, env.game, (None, None), acting)
            a = int(a)
        obs, _, term, trunc, info = env.step(a)
        done = term or trunc
        steps += 1
    winner = env.game.winner
    env.close()
    return winner == me


def test_trick_gate_setup_invariants():
    env = SelfPlayEnv(seed=1, alternate_starting_player=False,
                      decision_point_mode=True, scenario="trick_gate")
    env.reset(seed=1)
    agent, opp = env.game.players
    # Opponent is the attacker and starts.
    assert env.game.active_player.player_id == opp.player_id
    # Agent has exactly one creature and its only hand card is the Combat Trick.
    agent_creatures = [c for c in agent.zone(ZoneType.BATTLEFIELD) if c.is_creature()]
    assert len(agent_creatures) == 1
    hand = list(agent.zone(ZoneType.HAND))
    assert [c.name for c in hand] == ["Combat Trick"]
    # Opponent has exactly one creature (the beater).
    assert len([c for c in opp.zone(ZoneType.BATTLEFIELD) if c.is_creature()]) == 1
    assert agent.life <= 6
    env.close()


def test_only_pump_line_wins():
    """Across seeds: pump at the pre-confirm window WINS; block-without-pump LOSES."""
    for seed in [1, 2, 3, 7, 42]:
        assert _play(seed, pump=True), f"pump line should win (seed {seed})"
        assert not _play(seed, pump=False), f"no-pump line should lose (seed {seed})"


def _mixed_play(seed, bolt_target):
    """Mixed gate: Bolt the 3/3 (enemy) AND pump-block the 4/4 (own). bolt_target in
    {'brute' (correct), 'none', 'own'} drives the wrong lines."""
    from forge2p.card import Card
    env = SelfPlayEnv(seed=seed, alternate_starting_player=False,
                      decision_point_mode=True, scenario="trick_gate_mixed")
    bot = AggroBot(env)
    me = env.game.players[0].player_id
    obs, info = env.reset(seed=seed)
    state = {"bolted": False, "pumped": False}
    done = False
    steps = 0

    def opp_creature(power):
        b = sorted(env.game.players[1].zone(ZoneType.BATTLEFIELD), key=lambda c: c.card_id)
        for i, c in enumerate(b):
            if c.is_creature() and c.effective_power == power:
                return env.OFFSET_OPP_BOARD + i
        return None

    def hand(name):
        for i, c in enumerate(env.game.players[0].zone(ZoneType.HAND)):
            if c.name == name:
                return env.OFFSET_HAND + i
        return None

    while not done and steps < 400:
        m = info["action_mask"]
        if not np.asarray(m, bool).any():
            break
        acting = env.game.priority_player.player_id
        if acting == me:
            st = env._interaction_state
            legal = [i for i, x in enumerate(m) if x]
            if st == IS.SELECT_TARGET:
                src = env._pending_source
                card = src if isinstance(src, Card) else (src[0] if isinstance(src, tuple) else None)
                if card is not None and card.name == "Lightning Bolt":
                    tgt = {"brute": opp_creature(3), "own": _my_creature_slot(env)}.get(bolt_target)
                    a = tgt if (tgt is not None and m[tgt]) else legal[0]
                else:
                    h = _my_creature_slot(env)
                    a = h if (h is not None and m[h]) else legal[0]
            elif st == IS.SELECT_ATTACKER_TO_BLOCK:
                og = opp_creature(4)
                a = og if (og is not None and m[og]) else legal[0]
            elif st != IS.NEUTRAL:
                a = legal[0]
            else:
                ph = env.game.phase_handler.current_phase
                active = env.game.active_player.player_id
                bs = hand("Lightning Bolt")
                if active != me:
                    if bolt_target != "none" and not state["bolted"] and bs is not None and m[bs]:
                        state["bolted"] = True
                        a = bs
                    elif ph == PhaseType.DECLARE_BLOCKERS:
                        h = _my_creature_slot(env)
                        ts = hand("Combat Trick")
                        if not env._pending_blocks and h is not None and m[h]:
                            a = h
                        elif env._pending_blocks and not state["pumped"] and ts is not None and m[ts]:
                            state["pumped"] = True
                            a = ts
                        else:
                            a = env.OFFSET_CONFIRM if env.OFFSET_CONFIRM in legal else env.OFFSET_PASS
                    else:
                        a = env.OFFSET_PASS if env.OFFSET_PASS in legal else legal[0]
                elif ph == PhaseType.DECLARE_ATTACKERS:
                    h = _my_creature_slot(env)
                    a = h if (h is not None and m[h]) else (env.OFFSET_CONFIRM if env.OFFSET_CONFIRM in legal else env.OFFSET_PASS)
                else:
                    a = env.OFFSET_PASS if env.OFFSET_PASS in legal else legal[0]
        else:
            a, *_ = bot.act(obs, m, env.game, (None, None), acting)
            a = int(a)
        obs, _, t, tr, info = env.step(a)
        done = t or tr
        steps += 1
    winner = env.game.winner
    env.close()
    return winner == me


def test_trick_gate_mixed_requires_bolt_enemy_and_pump_own():
    """Only Bolt-the-3/3 (enemy) + pump-block-the-4/4 (own) wins; not bolting loses."""
    for seed in [1, 2, 3, 7, 42]:
        assert _mixed_play(seed, "brute"), f"bolt-enemy+pump-own should win (seed {seed})"
        assert not _mixed_play(seed, "none"), f"skipping the bolt should lose (seed {seed})"
        assert not _mixed_play(seed, "own"), f"bolting own creature should lose (seed {seed})"


def test_trick_gate_multi_requires_block_biggest_and_pump():
    """The 2-attacker variant: block the biggest attacker AND pump = WIN; not pumping
    LOSES (and _defender_action blocks the biggest, which is the only correct target)."""
    for seed in [1, 2, 3, 7, 42]:
        assert _play(seed, pump=True, scenario="trick_gate_multi"), f"block-big+pump should win (seed {seed})"
        assert not _play(seed, pump=False, scenario="trick_gate_multi"), f"no-pump should lose (seed {seed})"
