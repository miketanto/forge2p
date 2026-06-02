"""Tests for the behavioral instant-timing metrics (TimingMetrics).

These lock in the semantics of CTAB / RSBT / RHIW / M6 (see
docs/INSTANT_TIMING_PLAN.md step 4). The scoring core (_finalize_cast,
_close_turn) is tested directly with hand-built contexts for precise assertions;
an end-to-end test drives a real timing-scenario env to exercise the public
record_step path (incl. the two-step targeted cast) and assert invariants.
"""

from __future__ import annotations

import numpy as np

from forge2p.card import Card
from forge2p.player import Player
from forge2p.rl.aggro_bot import AggroBot
from forge2p.rl.metrics_logger import TimingMetrics, _CastContext, TIMING_COUNT_FIELDS
from forge2p.rl.rl_self_play import SelfPlayEnv


def _creature(card_id: int, controller_id: int, power: int, toughness: int = 1) -> Card:
    return Card(
        card_id=card_id,
        owner_id=controller_id,
        controller_id=controller_id,
        name=f"Creature{card_id}",
        types=("Creature",),
        power=power,
        toughness=toughness,
    )


def _ctx(name, phase_name, *, blocks_pending=False, blocks_declared=False,
         is_off_turn=False, turn=1, enemy_creatures=None):
    return _CastContext(
        name=name,
        phase_name=phase_name,
        blocks_pending=blocks_pending,
        blocks_declared=blocks_declared,
        is_off_turn=is_off_turn,
        turn=turn,
        enemy_creatures=enemy_creatures or [],
    )


# --- CTAB -----------------------------------------------------------------

def test_ctab_counts_trick_at_preconfirm_blocks_pending_window():
    tm = TimingMetrics()
    me = Player(player_id=1, name="A")
    blocker = _creature(10, controller_id=1, power=2, toughness=2)
    tm._finalize_cast(
        _ctx("Combat Trick", "DECLARE_BLOCKERS", blocks_pending=True, blocks_declared=False),
        target=blocker, controller=me,
    )
    assert tm.counts["ctab_den"] == 1
    assert tm.counts["ctab_num"] == 1


def test_ctab_counts_pump_before_block_declared():
    # A winning trick_gate policy pumps the blocker BEFORE selecting the block, so
    # _pending_blocks is still empty at cast time — this is still correct in-combat timing.
    tm = TimingMetrics()
    me = Player(player_id=1, name="A")
    blocker = _creature(10, controller_id=1, power=2, toughness=2)
    tm._finalize_cast(
        _ctx("Combat Trick", "DECLARE_BLOCKERS", blocks_pending=False, blocks_declared=False),
        target=blocker, controller=me,
    )
    assert tm.counts["ctab_den"] == 1
    assert tm.counts["ctab_num"] == 1


def test_trick_offturn_counts_reactive_casts_only():
    tm = TimingMetrics()
    me = Player(player_id=1, name="A")
    creature = _creature(10, controller_id=1, power=2, toughness=2)
    # Reactive: cast on the opponent's turn (off-turn) -> counts.
    tm._finalize_cast(_ctx("Combat Trick", "MAIN_PRECOMBAT", is_off_turn=True),
                      target=creature, controller=me)
    # Wasted: cast on the agent's own turn -> does not count as reactive.
    tm._finalize_cast(_ctx("Combat Trick", "MAIN_PRECOMBAT", is_off_turn=False),
                      target=creature, controller=me)
    assert tm.counts["ctab_den"] == 2
    assert tm.counts["trick_offturn"] == 1


def test_ctab_does_not_count_trick_cast_in_main_phase():
    tm = TimingMetrics()
    me = Player(player_id=1, name="A")
    creature = _creature(10, controller_id=1, power=2, toughness=2)
    tm._finalize_cast(_ctx("Combat Trick", "MAIN_PRECOMBAT"), target=creature, controller=me)
    assert tm.counts["ctab_den"] == 1
    assert tm.counts["ctab_num"] == 0


def test_ctab_does_not_count_trick_after_blocks_confirmed():
    tm = TimingMetrics()
    me = Player(player_id=1, name="A")
    creature = _creature(10, controller_id=1, power=2, toughness=2)
    tm._finalize_cast(
        _ctx("Combat Trick", "DECLARE_BLOCKERS", blocks_pending=False, blocks_declared=True),
        target=creature, controller=me,
    )
    assert tm.counts["ctab_den"] == 1
    assert tm.counts["ctab_num"] == 0


# --- RSBT -----------------------------------------------------------------

def test_rsbt_counts_hit_on_biggest_threat():
    tm = TimingMetrics()
    me = Player(player_id=1, name="A")
    small = _creature(20, controller_id=2, power=2, toughness=2)
    big = _creature(21, controller_id=2, power=5, toughness=5)
    tm._finalize_cast(
        _ctx("Murder", "MAIN_PRECOMBAT", enemy_creatures=[small, big]),
        target=big, controller=me,
    )
    assert tm.counts["rsbt_den"] == 1
    assert tm.counts["rsbt_num"] == 1
    assert tm.counts["rsbt_premature"] == 0


def test_rsbt_premature_when_larger_threat_present():
    tm = TimingMetrics()
    me = Player(player_id=1, name="A")
    small = _creature(20, controller_id=2, power=2, toughness=2)
    big = _creature(21, controller_id=2, power=5, toughness=5)
    tm._finalize_cast(
        _ctx("Lightning Bolt", "MAIN_PRECOMBAT", enemy_creatures=[small, big]),
        target=small, controller=me,
    )
    assert tm.counts["rsbt_den"] == 1
    assert tm.counts["rsbt_num"] == 0
    assert tm.counts["rsbt_premature"] == 1


def test_rsbt_ignores_removal_pointed_at_a_player():
    tm = TimingMetrics()
    me = Player(player_id=1, name="A")
    opp = Player(player_id=2, name="B")
    enemy = _creature(20, controller_id=2, power=3, toughness=3)
    tm._finalize_cast(
        _ctx("Lightning Bolt", "MAIN_PRECOMBAT", enemy_creatures=[enemy]),
        target=opp, controller=me,
    )
    # Bolt to the face is not a removal-vs-creature event.
    assert tm.counts["rsbt_den"] == 0


# --- M6 self-cast hygiene -------------------------------------------------

def test_m6_flags_damage_instant_at_own_face():
    tm = TimingMetrics()
    me = Player(player_id=1, name="A")
    tm._finalize_cast(_ctx("Lightning Bolt", "MAIN_PRECOMBAT"), target=me, controller=me)
    assert tm.counts["m6_den"] == 1
    assert tm.counts["m6_num"] == 1


def test_m6_clean_when_damage_instant_hits_enemy():
    tm = TimingMetrics()
    me = Player(player_id=1, name="A")
    opp = Player(player_id=2, name="B")
    tm._finalize_cast(_ctx("Lightning Bolt", "MAIN_PRECOMBAT"), target=opp, controller=me)
    assert tm.counts["m6_den"] == 1
    assert tm.counts["m6_num"] == 0


def test_target_appropriateness_harmful_to_enemy_beneficial_to_own():
    import forge2p.game_action_util  # noqa: F401 — populate effect registry
    me = Player(player_id=1, name="A")
    opp = Player(player_id=2, name="B")
    own_creature = _creature(10, controller_id=1, power=2, toughness=2)
    enemy_creature = _creature(20, controller_id=2, power=2, toughness=2)

    # Harmful (Lightning Bolt) -> enemy = appropriate; -> own = inappropriate.
    tm = TimingMetrics()
    tm._finalize_cast(_ctx("Lightning Bolt", "MAIN_PRECOMBAT"), target=enemy_creature, controller=me)
    tm._finalize_cast(_ctx("Lightning Bolt", "MAIN_PRECOMBAT"), target=own_creature, controller=me)
    assert tm.counts["targ_appr_den"] == 2
    assert tm.counts["targ_appr_num"] == 1

    # Beneficial (Combat Trick) -> own = appropriate; -> enemy = inappropriate.
    tm2 = TimingMetrics()
    tm2._finalize_cast(_ctx("Combat Trick", "DECLARE_BLOCKERS"), target=own_creature, controller=me)
    tm2._finalize_cast(_ctx("Combat Trick", "DECLARE_BLOCKERS"), target=enemy_creature, controller=me)
    assert tm2.counts["targ_appr_den"] == 2
    assert tm2.counts["targ_appr_num"] == 1


def test_m6_ignores_non_damage_removal():
    tm = TimingMetrics()
    me = Player(player_id=1, name="A")
    own_creature = _creature(10, controller_id=1, power=2, toughness=2)
    tm._finalize_cast(_ctx("Murder", "MAIN_PRECOMBAT"), target=own_creature, controller=me)
    # Murder is not a damage instant -> not an M6 (self-burn) candidate.
    assert tm.counts["m6_den"] == 0


# --- RHIW -----------------------------------------------------------------

def test_rhiw_held_when_opportunity_not_fired_in_main():
    tm = TimingMetrics()
    tm._turns[1] = {"opp": True}  # had a removal-hold opportunity, never fired in main
    tm._close_turn(1)
    assert tm.counts["rhiw_opp"] == 1
    assert tm.counts["rhiw_held"] == 1
    assert tm._holding_removal is True


def test_rhiw_not_held_when_fired_at_sorcery_speed():
    tm = TimingMetrics()
    tm._turns[1] = {"opp": True, "fired_main": True}
    tm._close_turn(1)
    assert tm.counts["rhiw_opp"] == 1
    assert tm.counts["rhiw_held"] == 0


def test_rhiw_hold_then_hit_credited_on_reactive_removal():
    tm = TimingMetrics()
    me = Player(player_id=1, name="A")
    enemy = _creature(20, controller_id=2, power=3, toughness=3)
    # Turn 1: opportunity, held.
    tm._turns[1] = {"opp": True}
    tm._close_turn(1)
    assert tm._holding_removal is True
    # Later: removal cast reactively (off-turn) at an enemy creature cashes the hold.
    tm._finalize_cast(
        _ctx("Murder", "DECLARE_BLOCKERS", is_off_turn=True, turn=2, enemy_creatures=[enemy]),
        target=enemy, controller=me,
    )
    assert tm.counts["rhiw_hold_hit"] == 1
    assert tm._holding_removal is False


# --- end-to-end on a real timing env --------------------------------------

def _first_legal(mask) -> int:
    legal = np.nonzero(np.asarray(mask, dtype=bool))[0]
    return int(legal[0])


def test_mirror_timing_scenario_is_symmetric_with_instants():
    """The mirror_timing deck must be identical on both seats and contain instants,
    so the match is ~50% (gradient) while exposing timing decisions."""
    from collections import Counter
    from forge2p.zone import ZoneType

    env = SelfPlayEnv(seed=7, alternate_starting_player=True,
                      decision_point_mode=True, scenario="mirror_timing")
    env.reset(seed=7)
    libs = [Counter(c.name for c in p.zone(ZoneType.LIBRARY)) for p in env.game.players]
    hands = [Counter(c.name for c in p.zone(ZoneType.HAND)) for p in env.game.players]
    assert libs[0] == libs[1]      # symmetric libraries
    assert hands[0] == hands[1]    # symmetric opening hands
    # Instant-speed interaction is present in the deck.
    assert libs[0]["Lightning Bolt"] == 3
    assert libs[0]["Combat Trick"] == 3
    assert hands[0]["Lightning Bolt"] == 1 and hands[0]["Combat Trick"] == 1
    env.close()


def test_record_step_end_to_end_invariants():
    """Drive a real timing episode: agent casts greedily, AggroBot opposes.

    Asserts the metric bookkeeping invariants hold over the full public path
    (incl. the NEUTRAL->SELECT_TARGET two-step cast and off-turn windows).
    """
    env = SelfPlayEnv(seed=123, alternate_starting_player=False,
                      decision_point_mode=True, scenario="timing")
    bot = AggroBot(env)
    agent_id = env.game.players[0].player_id
    tm = TimingMetrics()
    observation, info = env.reset(seed=123)
    done = False
    steps = 0
    while not done and steps < 2000:
        acting = env.game.priority_player.player_id
        if acting == agent_id:
            # Greedy: take the lowest-index legal action (hand casts first), which
            # exercises spell casting + targeting.
            action = _first_legal(info["action_mask"])
            tm.record_step(env, action, agent_id)
        else:
            action, *_ = bot.act(observation, info["action_mask"], env.game, (None, None), acting)
            action = int(action)
        observation, _, terminated, truncated, info = env.step(action)
        done = terminated or truncated
        steps += 1
    counts = tm.finalize_episode()

    assert set(counts.keys()) == set(TIMING_COUNT_FIELDS)
    assert all(isinstance(v, int) and v >= 0 for v in counts.values())
    assert counts["ctab_num"] <= counts["ctab_den"]
    assert counts["rsbt_num"] <= counts["rsbt_den"]
    assert counts["rsbt_premature"] <= counts["rsbt_den"]
    assert counts["m6_num"] <= counts["m6_den"]
    assert counts["rhiw_held"] <= counts["rhiw_opp"]
    assert counts["rhiw_hold_hit"] <= counts["rhiw_held"]
    assert counts["offturn_acted"] <= counts["offturn_windows"]
    env.close()
