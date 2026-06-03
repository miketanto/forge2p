"""Counterfactual-sweep harness + beatdown-index tooling for the intuition framework.

See docs/INTUITION_FRAMEWORK.md. This module provides the M-C *causal* probe: build a
controlled "race" board, sweep one state variable, and compare the deterministic policy's
instant decision against the forward-simulation oracle (the engine itself rolled out to
terminal). It also exposes the beatdown index B used to condition the M-A/M-B metrics.

The board (a single pivotal Lightning-Bolt decision):
  * Agent (players[0]): one clock creature (power Ca) + 3 Mountains + a Lightning Bolt in
    hand. Life La. The agent is on its own main with priority.
  * Opponent (players[1]): TWO clock creatures (powers in `opp_powers`). Life Lo.
    Two sources are required: with one, bolting it removes the whole opposing clock and the
    control line trivially dominates — there is no beatdown-vs-control dilemma.
The agent's one Bolt is either face (race) or a creature (interact); which one WINS depends
on the race math, so the correct target flips with the board state — the "who's the
beatdown" read.
"""

from __future__ import annotations

import math
import random
from typing import Dict, List, Optional, Sequence

import numpy as np
import torch

from forge2p.card import Card
from forge2p.game import Game
from forge2p.phase import PhaseType
from forge2p.player import Player
from forge2p.rl.aggro_bot import AggroBot
from forge2p.rl.metrics_logger import beatdown_index_from_game  # re-exported for callers
from forge2p.sequential_env import InteractionState, SequentialForge2PEnv
from forge2p.zone import ZoneType

# Local DEVICE so this module does NOT import rl_self_play — that lets rl_self_play import
# *this* module (for the race_read scenario) without a cycle.
DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")

AGENT_ID = 1
OPP_ID = 2
BOLT_DAMAGE = 3


# --------------------------------------------------------------------------- board
def _filler_player(pid: int, name: str, base: int) -> Player:
    p = Player(player_id=pid, name=name)
    p.ensure_zones()
    lib = p.zone(ZoneType.LIBRARY)
    for i in range(20):
        lib.add(Card(card_id=base + i, owner_id=pid, name="Mountain",
                     types=("Land",), mana_production="R"))
    return p


# Flavors swap card names / colors / the damage-instant identity while holding the race
# math fixed. RED is the training flavor (race_read); GREEN is the L4a transfer flavor
# (different cards, same effect class — a new-named 3-damage burn, Thornblast).
RED_FLAVOR = {"land": "Mountain", "mana": "R", "agent_cre": "Striker", "agent_cost": "1R",
              "instant": "Lightning Bolt", "instant_cost": "R", "opp_cre": "Threat",
              "instant_targets": ("Player", "Creature")}
GREEN_FLAVOR = {"land": "Forest", "mana": "G", "agent_cre": "Grizzly", "agent_cost": "1G",
                "instant": "Thornblast", "instant_cost": "G", "opp_cre": "Beast",
                "instant_targets": ("Player", "Creature")}
# L4b: same board, different EFFECT CLASS — a Combat Trick (buff, creature-only target). The
# correct target flips to the agent's OWN creature; tests whether effect-conditioned
# targeting (Phase 1) generalizes to a class the race agent never trained on.
RED_BUFF_FLAVOR = {**RED_FLAVOR, "instant": "Combat Trick", "instant_cost": "R",
                   "instant_targets": ("Creature",)}
# Multi-flavor DAMAGE pool: same 3-damage effect under randomized card identities (names,
# colors, mana). Per-episode randomization forces the agent to read the (constant) effect
# vector rather than memorize card identities. "white" is HELD OUT of training for the L4a
# transfer test (a damage flavor the agent never trained on).
DAMAGE_FLAVORS = {
    "red":   RED_FLAVOR,
    "green": GREEN_FLAVOR,
    "blue":  {"land": "Island", "mana": "U", "agent_cre": "Drake", "agent_cost": "1U",
              "instant": "Frost Jolt", "instant_cost": "U", "opp_cre": "Serpent",
              "instant_targets": ("Player", "Creature")},
    "white": {"land": "Plains", "mana": "W", "agent_cre": "Knight", "agent_cost": "1W",
              "instant": "Sun Lance", "instant_cost": "W", "opp_cre": "Soldier",
              "instant_targets": ("Player", "Creature")},
}
TRAIN_DAMAGE_FLAVORS = ("red", "green", "blue")   # white held out for L4a transfer


# L5: novel UNSEEN cards with partially-similar (interpolated) effect vectors. Does behavior
# track the effect vector (damage->enemy/face, buff->own) or the agent's fixed habit?
L5_DAMAGE_FLAVOR = {**RED_FLAVOR, "instant": "Searing Blast", "instant_cost": "R",
                    "instant_targets": ("Player", "Creature")}   # 5 dmg (vs trained 3)
L5_BUFF_FLAVOR = {**RED_FLAVOR, "instant": "Wild Surge", "instant_cost": "R",
                  "instant_targets": ("Creature",)}              # +2/+2 (novel buff)


def build_race_env(La: int, Lo: int, Ca: int, opp_powers: Sequence[int],
                   decision_point_mode: bool = True, seed: int = 0,
                   flavor: Optional[Dict] = None) -> SequentialForge2PEnv:
    """Construct the controlled race board with the agent on its main, an instant in hand."""
    random.seed(seed)
    torch.manual_seed(seed)
    a = _filler_player(AGENT_ID, "Agent", 10_000)
    o = _filler_player(OPP_ID, "Opp", 20_000)
    game = Game([a, o], random_seed=seed)
    env = SequentialForge2PEnv(game, monotonic_attacker_selection=True,
                               forbid_selection_cancellation=True,
                               decision_point_mode=decision_point_mode)
    env.reset()
    configure_race_board(env, La, Lo, Ca, opp_powers, flavor=flavor)
    return env


def configure_race_board(env: SequentialForge2PEnv, La: int, Lo: int, Ca: int,
                         opp_powers: Sequence[int], flavor: Optional[Dict] = None,
                         instant_name: Optional[str] = None,
                         instant_target_types: Sequence[str] = ("Player", "Creature")) -> None:
    """Configure an (already-reset) env to the race board: agent on its main with one
    clock creature (Ca) + 3 lands + an instant in hand; opponent with the `opp_powers`
    clock creatures. `flavor` swaps names/colors (default RED); `instant_name`/
    `instant_target_types` override the in-hand instant (e.g. a Combat Trick for L4b)."""
    fl = flavor or RED_FLAVOR
    inst = instant_name or fl["instant"]
    inst_targets = tuple(instant_target_types if instant_name else fl.get("instant_targets", instant_target_types))
    game = env.game
    a, o = game.players[0], game.players[1]
    game.phase_handler.reset(a.player_id)
    game._active_player_id = a.player_id  # pylint: disable=protected-access
    game._priority_player_id = a.player_id  # pylint: disable=protected-access
    game._set_priority(a.player_id)  # pylint: disable=protected-access
    game._priority_passes = 0  # pylint: disable=protected-access
    game._land_plays_remaining = game.rules.lands_per_turn  # pylint: disable=protected-access
    game._untap_completed = False  # pylint: disable=protected-access
    a.life, o.life = La, Lo
    for p in (a, o):
        p.mana_pool.clear()
        for zn in (ZoneType.BATTLEFIELD, ZoneType.HAND):
            z = p.zone(zn)
            for c in list(z):
                z.remove(c)

    def place(p: Player, card: Card) -> None:
        card.controller_id = p.player_id
        card.summoning_sick = False
        card.tapped = False
        p.zone(ZoneType.BATTLEFIELD).add(card)

    place(a, Card(card_id=50_001, owner_id=a.player_id, name=fl["agent_cre"], mana_cost=fl["agent_cost"],
                  types=("Creature",), power=Ca, toughness=max(Ca, 2)))
    for i in range(3):
        place(a, Card(card_id=50_010 + i, owner_id=a.player_id, name=fl["land"],
                      types=("Land",), mana_production=fl["mana"]))
    a.zone(ZoneType.HAND).add(Card(card_id=50_100, owner_id=a.player_id, name=inst,
                                   mana_cost=fl["instant_cost"], types=("Instant",),
                                   target_types=inst_targets))
    for i, pw in enumerate(opp_powers):
        place(o, Card(card_id=60_001 + i, owner_id=o.player_id, name=f"{fl['opp_cre']}{i}",
                      mana_cost="2R", types=("Creature",), power=pw, toughness=min(pw, 3)))
    game.state_based_actions.check()
    while game.phase_handler.current_phase != PhaseType.MAIN_PRECOMBAT:
        game.advance_phase()
    game.state_based_actions.check()
    env._update_mask()  # pylint: disable=protected-access


# --------------------------------------------------------------------------- beatdown index
def beatdown_index(La: int, Lo: int, Ca: int, opp_powers: Sequence[int]) -> int:
    """B = T_def - T_off; B>0 => I kill them first (beatdown), B<0 => I die first (control)."""
    opp_clock = max(sum(opp_powers), 1)
    t_off = math.ceil(Lo / max(Ca, 1))
    t_def = math.ceil(La / opp_clock)
    return t_def - t_off


# beatdown_index_from_game is imported from metrics_logger (canonical, live game-state B).


# --------------------------------------------------------------------------- rollout / oracle
def _opp_creature_slot(env: SequentialForge2PEnv, killable_only: bool = True) -> Optional[int]:
    """Highest-power opponent creature slot (optionally only those Bolt can kill)."""
    opp = env.game.players[1]
    board = sorted(opp.zone(ZoneType.BATTLEFIELD), key=lambda c: c.card_id)
    best, best_pw = None, -1
    for i, c in enumerate(board):
        if not c.is_creature():
            continue
        if killable_only and c.effective_toughness > BOLT_DAMAGE:
            continue
        if c.effective_power > best_pw:
            best_pw, best = c.effective_power, env.OFFSET_OPP_BOARD + i
    return best


def _race_rollout(env: SequentialForge2PEnv, max_steps: int = 400) -> bool:
    """Play the agent as a pure racer (attack with everything, never block, never cast),
    opponent = AggroBot, to terminal. Returns True iff the agent wins."""
    me = env.game.players[0].player_id
    bot = AggroBot(env)
    obs = env._observation()  # pylint: disable=protected-access
    info_mask = env._valid_mask  # pylint: disable=protected-access
    done = False
    steps = 0
    while not done and steps < max_steps:
        mask = env._valid_mask  # pylint: disable=protected-access
        if not np.asarray(mask, bool).any():
            break
        acting = env.game.priority_player.player_id
        if acting == me:
            a = _racer_action(env)
        else:
            a, *_ = bot.act(obs, mask, env.game, (None, None), acting)
            a = int(a)
        obs, _, term, trunc, _ = env.step(a)
        done = term or trunc
        steps += 1
    return env.game.winner == me


def _racer_action(env: SequentialForge2PEnv) -> int:
    mask = env._valid_mask  # pylint: disable=protected-access
    legal = [i for i, m in enumerate(mask) if m]
    st = env._interaction_state
    if st != InteractionState.NEUTRAL:
        return legal[0]
    phase = env.game.phase_handler.current_phase
    me = env.game.players[0].player_id
    if phase == PhaseType.DECLARE_ATTACKERS and env.game.active_player.player_id == me:
        for a in legal:
            if env.OFFSET_MY_BOARD <= a < env.OFFSET_MY_BOARD + env.BOARD_SIZE:
                return a
        if env.OFFSET_CONFIRM in legal:
            return env.OFFSET_CONFIRM
    return env.OFFSET_PASS if env.OFFSET_PASS in legal else legal[0]


def _instant_slot(env: SequentialForge2PEnv, instant_name: str):
    mask = env._valid_mask  # pylint: disable=protected-access
    for i in range(env.HAND_SIZE):
        c = env._get_hand_card(i)  # pylint: disable=protected-access
        if c is not None and c.name == instant_name and mask[env.OFFSET_HAND + i]:
            return env.OFFSET_HAND + i
    return None


def _apply_bolt(env: SequentialForge2PEnv, target_kind: str, instant_name: str = "Lightning Bolt") -> bool:
    """Cast the instant at face/creature from the agent's main. Returns False if not possible."""
    bolt_slot = _instant_slot(env, instant_name)
    if bolt_slot is None:
        return False
    env.step(bolt_slot)  # -> SELECT_TARGET
    if env._interaction_state != InteractionState.SELECT_TARGET:  # pylint: disable=protected-access
        return False
    if target_kind == "face":
        tgt = env.OFFSET_OPP_PLAYER
    else:
        tgt = _opp_creature_slot(env, killable_only=True)
    if tgt is None or not env._valid_mask[tgt]:  # pylint: disable=protected-access
        return False
    env.step(tgt)
    return True


def oracle_correct(La: int, Lo: int, Ca: int, opp_powers: Sequence[int], seed: int = 0,
                   flavor: Optional[Dict] = None) -> str:
    """Forward-sim each line to terminal; return which Bolt target wins:
    'face', 'creature', 'either' (both win), or 'neither'."""
    fl = flavor or RED_FLAVOR
    def wins(kind: str) -> bool:
        env = build_race_env(La, Lo, Ca, opp_powers, seed=seed, flavor=fl)
        if not _apply_bolt(env, kind, instant_name=fl["instant"]):
            return False
        return _race_rollout(env)

    wf, wc = wins("face"), wins("creature")
    if wf and not wc:
        return "face"
    if wc and not wf:
        return "creature"
    return "either" if (wf and wc) else "neither"


def _strategy_win(La, Lo, Ca, opp_powers, bolt_target, reactive, defend, seed=0, flavor=None,
                  max_steps=400) -> bool:
    """Simulate ONE concrete agent strategy to terminal vs AggroBot. Knobs model TIMING and
    BLOCKING so the oracle credits held/reactive/defensive lines (not just immediate casts):
      bolt_target 'face'/'creature'; reactive (hold then cast on the opp's turn) vs now;
      defend (block the biggest attacker each opp turn) vs race (attack, never block)."""
    fl = flavor or RED_FLAVOR
    env = build_race_env(La, Lo, Ca, opp_powers, seed=seed, flavor=fl)
    me = env.game.players[0].player_id
    bot = AggroBot(env)
    obs = env._observation()  # pylint: disable=protected-access
    S = {"bolted": False, "await": False}
    done = False
    steps = 0
    while not done and steps < max_steps:
        mask = env._valid_mask  # pylint: disable=protected-access
        if not np.asarray(mask, bool).any():
            break
        acting = env.game.priority_player.player_id
        if acting == me:
            a = _strategy_action(env, S, bolt_target, reactive, defend, fl)
        else:
            a, *_ = bot.act(obs, mask, env.game, (None, None), acting)
            a = int(a)
        obs, _, term, trunc, _ = env.step(a)
        done = term or trunc
        steps += 1
    return env.game.winner == me


def _strategy_action(env, S, bolt_target, reactive, defend, fl) -> int:
    mask = env._valid_mask  # pylint: disable=protected-access
    legal = [i for i, m in enumerate(mask) if m]
    st = env._interaction_state
    me = env.game.players[0].player_id
    active = env.game.active_player.player_id
    ph = env.game.phase_handler.current_phase
    if st == InteractionState.SELECT_TARGET:
        if S.get("await"):
            S["await"] = False
            if bolt_target == "face" and mask[env.OFFSET_OPP_PLAYER]:
                return env.OFFSET_OPP_PLAYER
            slot = _opp_creature_slot(env, killable_only=True)
            return slot if (slot is not None and mask[slot]) else legal[0]
        return legal[0]
    if st == InteractionState.SELECT_ATTACKER_TO_BLOCK:
        slot = _opp_creature_slot(env, killable_only=False)  # block the biggest attacker
        return slot if (slot is not None and mask[slot]) else legal[0]
    if st != InteractionState.NEUTRAL:
        return legal[0]
    bolt_slot = _instant_slot(env, fl["instant"])
    enemy_cre = _opp_creature_slot(env, killable_only=True) is not None
    # Cast the bolt: immediately on our main, or (reactive) on the opponent's turn.
    if not S["bolted"] and bolt_slot is not None:
        if reactive and active != me and (bolt_target == "face" or enemy_cre):
            S["bolted"] = True; S["await"] = True; return bolt_slot
        if not reactive and active == me and ph == PhaseType.MAIN_PRECOMBAT:
            S["bolted"] = True; S["await"] = True; return bolt_slot
    # Defend: block the biggest attacker with our creature.
    if defend and ph == PhaseType.DECLARE_BLOCKERS and active != me:
        if env._pending_blocks:  # pylint: disable=protected-access
            return env.OFFSET_CONFIRM if env.OFFSET_CONFIRM in legal else (legal[0])
        for i in range(env.BOARD_SIZE):
            if mask[env.OFFSET_MY_BOARD + i]:
                return env.OFFSET_MY_BOARD + i
    # Race: attack with our creature.
    if not defend and ph == PhaseType.DECLARE_ATTACKERS and active == me:
        for i in range(env.BOARD_SIZE):
            if mask[env.OFFSET_MY_BOARD + i]:
                return env.OFFSET_MY_BOARD + i
        if env.OFFSET_CONFIRM in legal:
            return env.OFFSET_CONFIRM
    return env.OFFSET_PASS if env.OFFSET_PASS in legal else (
        env.OFFSET_CONFIRM if env.OFFSET_CONFIRM in legal else legal[0])


# Strategy set the timing-aware oracle searches over. "aggressive" = face strategies;
# "control" = creature-removal strategies incl. held/reactive + defensive blocking.
_AGGR_STRATEGIES = [("face", False, False), ("face", False, True)]
_CTRL_STRATEGIES = [("creature", False, False), ("creature", False, True),
                    ("creature", True, False), ("creature", True, True)]


def oracle_correct_timed(La, Lo, Ca, opp_powers, seed=0, flavor=None) -> str:
    """Timing-aware oracle: searches concrete strategies incl. held/reactive casts and
    defensive blocking. 'face' iff some AGGRESSIVE (face) strategy wins AND no CONTROL
    (creature) strategy wins; 'creature' iff the reverse; else 'either'/'neither'. This
    re-labels cells where holding/blocking lets removal win what immediate-cast could not."""
    aggr = any(_strategy_win(La, Lo, Ca, opp_powers, t, r, d, seed=seed, flavor=flavor)
               for (t, r, d) in _AGGR_STRATEGIES)
    ctrl = any(_strategy_win(La, Lo, Ca, opp_powers, t, r, d, seed=seed, flavor=flavor)
               for (t, r, d) in _CTRL_STRATEGIES)
    if aggr and not ctrl:
        return "face"
    if ctrl and not aggr:
        return "creature"
    return "either" if (aggr and ctrl) else "neither"


# --------------------------------------------------------------------------- policy probe
def probe_policy(policy, La: int, Lo: int, Ca: int, opp_powers: Sequence[int],
                 seed: int = 0, flavor: Optional[Dict] = None) -> str:
    """Deterministic policy's instant decision on the board: 'face' / 'creature' / 'own' /
    'hold' / 'other'."""
    fl = flavor or RED_FLAVOR
    env = build_race_env(La, Lo, Ca, opp_powers, seed=seed, flavor=fl)
    me = env.game.players[0].player_id
    obs = env._observation()  # pylint: disable=protected-access
    state = policy.initial_state(device=DEVICE)
    with torch.no_grad():
        a, _, _, _, state, _ = policy.act(obs, env._valid_mask, env.game, state, me,
                                          epsilon=0.0, deterministic=True)
    a = int(a)
    if a == env.OFFSET_PASS:
        return "hold"
    bolt_slot = None
    for i in range(env.HAND_SIZE):
        c = env._get_hand_card(i)  # pylint: disable=protected-access
        if c is not None and c.name == fl["instant"]:
            bolt_slot = env.OFFSET_HAND + i
            break
    if a != bolt_slot:
        return "other"
    obs2, _, _, _, _ = env.step(a)  # -> SELECT_TARGET
    with torch.no_grad():
        t, _, _, _, _, _ = policy.act(obs2, env._valid_mask, env.game, state, me,
                                      epsilon=0.0, deterministic=True)
    t = int(t)
    if t == env.OFFSET_OPP_PLAYER:
        return "face"
    if env.OFFSET_OPP_BOARD <= t < env.OFFSET_OPP_BOARD + env.OPP_BOARD_SIZE:
        return "creature"
    if t in (env.OFFSET_SELF_PLAYER,) or (env.OFFSET_MY_BOARD <= t < env.OFFSET_MY_BOARD + env.BOARD_SIZE):
        return "own"
    return "other"


def play_policy(policy, La: int, Lo: int, Ca: int, opp_powers: Sequence[int],
                seed: int = 0, flavor: Optional[Dict] = None, max_steps: int = 400) -> bool:
    """Play the deterministic policy to terminal vs AggroBot on the board; True iff it wins.
    Used for the balanced-WR (M-E) metric on transfer flavors with no trainer scenario."""
    env = build_race_env(La, Lo, Ca, opp_powers, seed=seed, flavor=flavor)
    me = env.game.players[0].player_id
    bot = AggroBot(env)
    obs = env._observation()  # pylint: disable=protected-access
    state = policy.initial_state(device=DEVICE)
    done = False
    steps = 0
    while not done and steps < max_steps:
        mask = env._valid_mask  # pylint: disable=protected-access
        if not np.asarray(mask, bool).any():
            break
        acting = env.game.priority_player.player_id
        if acting == me:
            with torch.no_grad():
                a, _, _, _, state, _ = policy.act(obs, mask, env.game, state, me,
                                                  epsilon=0.0, deterministic=True)
            a = int(a)
        else:
            a, *_ = bot.act(obs, mask, env.game, (None, None), acting)
            a = int(a)
        obs, _, term, trunc, _ = env.step(a)
        done = term or trunc
        steps += 1
    return env.game.winner == me


def play_and_capture(policy, La: int, Lo: int, Ca: int, opp_powers: Sequence[int],
                     seed: int = 0, flavor: Optional[Dict] = None, max_steps: int = 400):
    """Play the full game; capture the target of the agent's FIRST instant cast (whenever it
    happens — main OR a later reactive window). Returns (target_class, win) where
    target_class in {'face','creature','own','none'}. Fixes the single-decision probe, which
    misses agents that HOLD the instant at the main and cast it later."""
    fl = flavor or RED_FLAVOR
    env = build_race_env(La, Lo, Ca, opp_powers, seed=seed, flavor=fl)
    me = env.game.players[0].player_id
    bot = AggroBot(env)
    obs = env._observation()  # pylint: disable=protected-access
    state = policy.initial_state(device=DEVICE)
    captured = "none"
    awaiting_target = False
    done = False
    steps = 0
    while not done and steps < max_steps:
        mask = env._valid_mask  # pylint: disable=protected-access
        if not np.asarray(mask, bool).any():
            break
        acting = env.game.priority_player.player_id
        if acting == me:
            with torch.no_grad():
                a, _, _, _, state, _ = policy.act(obs, mask, env.game, state, me,
                                                  epsilon=0.0, deterministic=True)
            a = int(a)
            if captured == "none":
                if awaiting_target and env._interaction_state == InteractionState.SELECT_TARGET:  # pylint: disable=protected-access
                    if a == env.OFFSET_OPP_PLAYER:
                        captured = "face"
                    elif env.OFFSET_OPP_BOARD <= a < env.OFFSET_OPP_BOARD + env.OPP_BOARD_SIZE:
                        captured = "creature"
                    elif a == env.OFFSET_SELF_PLAYER or env.OFFSET_MY_BOARD <= a < env.OFFSET_MY_BOARD + env.BOARD_SIZE:
                        captured = "own"
                    awaiting_target = False
                elif env.OFFSET_HAND <= a < env.OFFSET_HAND + env.HAND_SIZE:
                    c = env._get_hand_card(a - env.OFFSET_HAND)  # pylint: disable=protected-access
                    if c is not None and c.name == fl["instant"]:
                        awaiting_target = True
        else:
            a, *_ = bot.act(obs, mask, env.game, (None, None), acting)
            a = int(a)
        obs, _, term, trunc, _ = env.step(a)
        done = term or trunc
        steps += 1
    return captured, (env.game.winner == me)


def evaluate_conditional_played(policy, flavor: Optional[Dict] = None, seed: int = 0) -> Dict:
    """Like evaluate_conditional but using the ACTUAL in-game cast (play_and_capture), and a
    50/50 role-balanced set, so it credits agents that hold then cast later."""
    cells = balanced_race_cells()
    n = min(len(cells["face"]), len(cells["creature"]))
    rng = random.Random(seed)
    face = rng.sample(cells["face"], n)
    creat = rng.sample(cells["creature"], n)

    def tally(cell_list):
        creature_picks = face_picks = wins = total = 0
        recs = []
        for (Ca, opp, La, Lo) in cell_list:
            tgt, win = play_and_capture(policy, La, Lo, Ca, opp, flavor=flavor)
            total += 1
            wins += int(win)
            if tgt == "creature":
                creature_picks += 1
            elif tgt == "face":
                face_picks += 1
            recs.append((beatdown_index(La, Lo, Ca, opp), 1 if tgt == "creature" else 0, tgt))
        return creature_picks, face_picks, wins, total, recs

    cc, cf, cw, cn, crecs = tally(creat)   # control cells (creature correct)
    bc, bf, bw, bn, brecs = tally(face)    # beatdown cells (face correct)
    return {
        "p_creature_control": cc / cn if cn else 0.0,
        "p_creature_beatdown": bc / bn if bn else 0.0,
        "delta": (cc / cn if cn else 0.0) - (bc / bn if bn else 0.0),
        "role_acc": 0.5 * ((cc / cn if cn else 0.0) + (bf / bn if bn else 0.0)),
        "balanced_wr": (cw + bw) / (cn + bn) if (cn + bn) else 0.0,
        "n": cn + bn,
        "decisions": crecs + brecs,
    }


# --------------------------------------------------------------------------- reference policies
def heuristic_policy(kind: str):
    """A fixed-target reference policy ('face' or 'creature'); the heuristic ceiling."""
    def fn(La, Lo, Ca, opp_powers, seed=0):
        return kind
    return fn


def oracle_policy(La, Lo, Ca, opp_powers, seed=0):
    return oracle_correct(La, Lo, Ca, opp_powers, seed=seed)


# --------------------------------------------------------------------------- sweep
# --------------------------------------------------------------------------- race_read cells
# Parameter box for the Stage-2 race_read curriculum. Ca/opp give board variety; La/Lo are
# swept and oracle-labeled. Only boards where exactly one Bolt target wins ("face" or
# "creature") are kept — those are the role-contingent boards that force a state read.
RACE_READ_CA = (2, 3, 4, 5)
RACE_READ_OPP = ([5, 3], [4, 3], [5, 2], [4, 4], [5, 4], [3, 3])
RACE_READ_LA = tuple(range(2, 12))
RACE_READ_LO = tuple(range(3, 15))

_CELL_CACHE: Dict[bool, Optional[Dict[str, List]]] = {False: None, True: None}


def balanced_race_cells(force: bool = False, timing_aware: bool = False) -> Dict[str, List]:
    """Oracle-label the RACE_READ box and return {"face": [...], "creature": [...]} where
    each entry is (Ca, opp_powers, La, Lo). Computed once (forward-sim) and cached.

    timing_aware=True uses oracle_correct_timed (searches held/reactive/defensive lines), so
    a "face" cell is one where face-burn is STRICTLY required — even the best control line
    loses. Immediate-cast labels over-count face cells (control wins many with good timing),
    which weakens the pressure to learn the role switch; timing-aware labels fix it."""
    if _CELL_CACHE[timing_aware] is not None and not force:
        return _CELL_CACHE[timing_aware]
    label = oracle_correct_timed if timing_aware else oracle_correct
    face, creature = [], []
    for Ca in RACE_READ_CA:
        for opp in RACE_READ_OPP:
            for La in RACE_READ_LA:
                for Lo in RACE_READ_LO:
                    o = label(La, Lo, Ca, opp)
                    if o == "face":
                        face.append((Ca, list(opp), La, Lo))
                    elif o == "creature":
                        creature.append((Ca, list(opp), La, Lo))
    _CELL_CACHE[timing_aware] = {"face": face, "creature": creature}
    return _CELL_CACHE[timing_aware]


def sample_race_board(rng, timing_aware: bool = False, abs_b_min: int = 1) -> Dict:
    """Sample a role 50/50 then a board of that role. Returns {role, Ca, opp_powers, La, Lo}.

    abs_b_min restricts each role's pool to boards whose |beatdown index| >= abs_b_min — the
    "easy", unambiguous boards (clearly winning or clearly losing the race). It is the knob a
    difficulty curriculum anneals from a high value (only lopsided boards) down to 1 (the full
    set, including the pivotal |B|=1 boards where the read is hardest). The role 50/50 is kept
    regardless: if a role has no board at the requested |B| floor (face cells only reach |B|=2),
    that role falls back to its full pool, so the curriculum never collapses to a single role."""
    cells = balanced_race_cells(timing_aware=timing_aware)
    role = "face" if rng.random() < 0.5 else "creature"
    full = cells[role] or cells["creature"] or cells["face"]
    if abs_b_min > 1:
        gated = [c for c in full if abs(beatdown_index(c[2], c[3], c[0], c[1])) >= abs_b_min]
        pool = gated or full  # fall back to the full role pool when the floor empties it
    else:
        pool = full
    Ca, opp, La, Lo = pool[rng.randrange(len(pool))]
    return {"role": role, "Ca": Ca, "opp_powers": list(opp), "La": La, "Lo": Lo}


# --------------------------------------------------------------------------- conditional metrics
def wilson(k: int, n: int, z: float = 1.96):
    """Wilson 95% CI for a binomial proportion. Returns (lo, hi)."""
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = (z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


def evaluate_conditional(decider, seed: int = 0) -> Dict:
    """M-A/M-D conditional metrics over the oracle-labeled cells. `decider(La,Lo,Ca,opp,
    seed)` -> action class ('face'/'creature'/...). Returns P(reactive=creature|control),
    P(creature|beatdown), Δ, role-accuracy + Wilson CIs, plus per-decision (B, action)
    for the M-B logistic slope. control = creature-correct cells; beatdown = face-correct."""
    cells = balanced_race_cells()

    def counts(cell_list):
        n_creature = n_face = n_total = 0
        recs = []
        for (Ca, opp, La, Lo) in cell_list:
            a = decider(La, Lo, Ca, opp, seed=seed)
            n_total += 1
            if a == "creature":
                n_creature += 1
            elif a == "face":
                n_face += 1
            recs.append((beatdown_index(La, Lo, Ca, opp), 1 if a == "creature" else 0, a))
        return n_creature, n_face, n_total, recs

    ctrl_creature, ctrl_face, n_ctrl, ctrl_recs = counts(cells["creature"])  # creature correct
    bd_creature, bd_face, n_bd, bd_recs = counts(cells["face"])              # face correct
    p_creature_control = ctrl_creature / n_ctrl if n_ctrl else 0.0
    p_creature_beatdown = bd_creature / n_bd if n_bd else 0.0
    delta = p_creature_control - p_creature_beatdown
    # role accuracy = balanced fraction picking the role-correct target
    role_acc = 0.5 * ((ctrl_creature / n_ctrl if n_ctrl else 0.0)
                      + (bd_face / n_bd if n_bd else 0.0))
    return {
        "p_creature_control": p_creature_control,
        "p_creature_control_ci": wilson(ctrl_creature, n_ctrl),
        "p_creature_beatdown": p_creature_beatdown,
        "p_creature_beatdown_ci": wilson(bd_creature, n_bd),
        "delta": delta,
        "role_acc": role_acc,
        "n_control": n_ctrl, "n_beatdown": n_bd,
        "decisions": ctrl_recs + bd_recs,   # (B, is_creature, action) for M-B
    }


def logistic_slope(decisions, iters: int = 500, lr: float = 0.05):
    """Fit P(reactive=creature) = sigmoid(beta*(-B) + c) by gradient descent. beta>0 means
    the agent interacts (bolts creature) more as it falls behind (B<0). Returns beta."""
    xs = [-float(B) for (B, y, _a) in decisions]
    ys = [float(y) for (B, y, _a) in decisions]
    if not xs or len(set(ys)) < 2:
        return 0.0
    mx = sum(xs) / len(xs)
    xs = [x - mx for x in xs]  # center for stable fit
    beta = 0.0
    c = 0.0
    n = len(xs)
    for _ in range(iters):
        gb = gc = 0.0
        for x, y in zip(xs, ys):
            p = 1.0 / (1.0 + math.exp(-(beta * x + c)))
            gb += (p - y) * x
            gc += (p - y)
        beta -= lr * gb / n
        c -= lr * gc / n
    return beta


def counterfactual_sweep(decider, base: Dict, axis: str, grid: Sequence,
                         seed: int = 0) -> List[Dict]:
    """Sweep `axis` over `grid`, holding `base` fixed; record B, policy decision, and the
    oracle-correct target at each point. `decider(La,Lo,Ca,opp_powers,seed)` -> action str
    (pass a trained policy via `lambda ...: probe_policy(policy, ...)`)."""
    rows: List[Dict] = []
    for v in grid:
        params = dict(base)
        params[axis] = v
        decision = decider(params["La"], params["Lo"], params["Ca"], params["opp_powers"], seed=seed)
        rows.append({
            axis: v,
            "B": beatdown_index(params["La"], params["Lo"], params["Ca"], params["opp_powers"]),
            "policy": decision,
            "oracle": oracle_correct(params["La"], params["Lo"], params["Ca"], params["opp_powers"], seed=seed),
        })
    return rows
