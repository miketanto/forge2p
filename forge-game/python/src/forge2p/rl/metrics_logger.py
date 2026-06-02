"""Lightweight, dependency-free metrics persistence for training and evaluation.

The self-play trainers historically only ``print()`` their win-rate/loss to
stdout and persisted nothing, which made it impossible to tell after the fact
whether a run learned anything (see ``docs/PROGRESS.md``).  ``MetricsLogger``
fixes that by appending structured rows to:

* ``<run_dir>/episodes.csv`` — one row per training episode (loss, win, rolling
  win-rate, epsilon, transitions, wall-clock).  Easy to load in pandas / plot.
* ``<run_dir>/events.jsonl`` — heterogeneous events (checkpoint saves,
  head-to-head evaluations, config snapshots) as one JSON object per line.
* ``<run_dir>/config.json`` — the run configuration, written once.

It deliberately avoids TensorBoard/pandas so it works inside the project's
minimal venv; the CSV/JSONL can be fed to either later.
"""

from __future__ import annotations

import csv
import json
import os
import time
import math
from typing import Any, Dict, List, Optional

from forge2p.effect_descriptors import effect_descriptor_for_name


def beatdown_index_from_game(game, me_id: int) -> Optional[int]:
    """Live "who's the beatdown" index B = T_def - T_off from a game state.

    Clock = total effective power of a side's creatures that can attack (untapped, not
    summoning-sick). B>0 => I kill them before they kill me (beatdown / be aggressive);
    B<0 => I die first (control / interact). Returns None if either clock is 0 (race
    undefined). See docs/INTUITION_FRAMEWORK.md §2.
    """
    from forge2p.zone import ZoneType
    me = game.player(me_id)
    opp = game.opponents(me_id)[0]

    def clock(p) -> int:
        total = 0
        for c in p.zone(ZoneType.BATTLEFIELD):
            if c.is_creature() and not c.tapped and not c.summoning_sick:
                total += c.effective_power
        return total

    my_clock, opp_clock = clock(me), clock(opp)
    if my_clock <= 0 or opp_clock <= 0:
        return None
    return math.ceil(me.life / opp_clock) - math.ceil(opp.life / max(my_clock, 1))


class MetricsLogger:
    """Append-only CSV + JSONL logger for a single run."""

    def __init__(self, run_dir: str, config: Optional[Dict[str, Any]] = None) -> None:
        self.run_dir = run_dir
        os.makedirs(run_dir, exist_ok=True)
        self.episodes_path = os.path.join(run_dir, "episodes.csv")
        self.events_path = os.path.join(run_dir, "events.jsonl")
        self.config_path = os.path.join(run_dir, "config.json")
        self._start = time.time()
        self._episode_fields: Optional[List[str]] = None
        self._timing_fields: Optional[List[str]] = None
        # If resuming into an existing CSV, keep its column order so rows stay aligned.
        if os.path.exists(self.episodes_path):
            try:
                with open(self.episodes_path, "r", newline="") as handle:
                    header = next(csv.reader(handle), None)
                if header:
                    self._episode_fields = header
            except OSError:
                self._episode_fields = None
        if config is not None:
            self.write_config(config)

    # -- config -----------------------------------------------------------
    def write_config(self, config: Dict[str, Any]) -> None:
        payload = dict(config)
        payload.setdefault("_started_at", time.strftime("%Y-%m-%dT%H:%M:%S"))
        with open(self.config_path, "w") as handle:
            json.dump(payload, handle, indent=2, default=str)

    # -- per-episode rows -------------------------------------------------
    def log_episode(self, **fields: Any) -> None:
        fields.setdefault("elapsed_s", round(time.time() - self._start, 3))
        if self._episode_fields is None:
            self._episode_fields = list(fields.keys())
            with open(self.episodes_path, "w", newline="") as handle:
                csv.writer(handle).writerow(self._episode_fields)
        row = [fields.get(name, "") for name in self._episode_fields]
        with open(self.episodes_path, "a", newline="") as handle:
            csv.writer(handle).writerow(row)

    # -- behavioral timing-metric rows -----------------------------------
    def log_timing(self, **fields: Any) -> None:
        """Append one row of behavioral instant-timing counts to ``timing.csv``.

        Kept separate from ``episodes.csv`` so the (stable) training columns are
        never reshaped, and so the timing study can be analysed independently.
        Log raw integer counts (numerator/denominator) per episode rather than
        per-episode rates — rates over a single episode are noisy and undefined
        when the denominator is 0; derive them offline (or via a rolling window).
        See :class:`TimingMetrics` and ``docs/INSTANT_TIMING_PLAN.md``.
        """
        path = os.path.join(self.run_dir, "timing.csv")
        fields.setdefault("elapsed_s", round(time.time() - self._start, 3))
        if self._timing_fields is None:
            existing = None
            if os.path.exists(path):
                try:
                    with open(path, "r", newline="") as handle:
                        existing = next(csv.reader(handle), None)
                except OSError:
                    existing = None
            self._timing_fields = existing or list(fields.keys())
            if existing is None:
                with open(path, "w", newline="") as handle:
                    csv.writer(handle).writerow(self._timing_fields)
        row = [fields.get(name, "") for name in self._timing_fields]
        with open(path, "a", newline="") as handle:
            csv.writer(handle).writerow(row)

    # -- arbitrary events -------------------------------------------------
    def log_event(self, kind: str, **fields: Any) -> None:
        record = {"kind": kind, "elapsed_s": round(time.time() - self._start, 3)}
        record.update(fields)
        with open(self.events_path, "a") as handle:
            handle.write(json.dumps(record, default=str) + "\n")

    def close(self) -> None:  # symmetry / future-proofing; nothing buffered today
        pass


# --------------------------------------------------------------------------
# Behavioral instant-timing metrics (the instant-timing study, step 4).
# --------------------------------------------------------------------------
#
# These quantify *whether the agent learns to time instant-speed interaction*,
# which is what turns "it trains" into a publishable result (see
# docs/INSTANT_TIMING_PLAN.md). They only make sense for the asymmetric
# ``scenario="timing"`` deck (Tempo vs Aggro); the legacy mirror has no instants.
#
# Card classification is name-based because the self-play decks are built from
# explicit ``Card(...)`` specs with these exact names (rl_self_play.py) and the
# effect registry is name-keyed. Keep these in sync with _TEMPO_SPECS.
COMBAT_TRICK_NAMES = frozenset({"Combat Trick"})
# Instants that deal damage (can be aimed at a creature OR a player/own face).
# "Volt Strike" is the same-effect/different-name twin of Lightning Bolt used in the
# card-understanding transfer eval — it must be classified identically so the metric
# measures behavior, not the card name.
DAMAGE_INSTANT_NAMES = frozenset(
    {"Lightning Bolt", "Volt Strike", "Burst Lightning", "Shock", "Fireball",
     "Searing Spear", "Lightning Strike"}
)
# Instants that remove a creature outright (destroy/exile).
DESTROY_REMOVAL_NAMES = frozenset({"Murder", "Doom Blade", "Swords to Plowshares"})
# "Removal" for RSBT/RHIW = anything you'd spend to kill a creature.
REMOVAL_NAMES = DAMAGE_INSTANT_NAMES | DESTROY_REMOVAL_NAMES

_MAIN_PHASES = frozenset({"MAIN_PRECOMBAT", "MAIN_POSTCOMBAT"})

# The exact ordered column set for timing.csv (stable so rows always align).
TIMING_COUNT_FIELDS: List[str] = [
    "ctab_num", "ctab_den",
    "trick_offturn",  # combat tricks cast reactively on the opponent's turn (shares ctab_den)
    "rsbt_num", "rsbt_den", "rsbt_premature",
    "rhiw_opp", "rhiw_held", "rhiw_hold_hit",
    "m6_num", "m6_den",
    "targ_appr_num", "targ_appr_den",  # target-appropriateness (harmful->enemy, beneficial->own)
    "offturn_acted", "offturn_windows",
]


class _CastContext:
    """Combat/timing snapshot captured the moment a spell cast is *initiated*.

    A targeted cast spans two slot-env steps (NEUTRAL hand-slot -> SELECT_TARGET),
    so we freeze the context at initiation and finalize once the target is known.
    """

    __slots__ = ("name", "phase_name", "blocks_pending", "blocks_declared",
                 "is_off_turn", "turn", "enemy_creatures", "beatdown")

    def __init__(self, name, phase_name, blocks_pending, blocks_declared,
                 is_off_turn, turn, enemy_creatures, beatdown=None):
        self.name = name
        self.phase_name = phase_name
        self.blocks_pending = blocks_pending
        self.blocks_declared = blocks_declared
        self.is_off_turn = is_off_turn
        self.turn = turn
        self.enemy_creatures = enemy_creatures
        self.beatdown = beatdown  # beatdown index B at cast time (None if undefined)


class TimingMetrics:
    """Accumulates behavioral instant-timing counts over one self-play episode.

    Usage (from ``run_episode``): for every step the *learning agent* is about to
    take, call :meth:`record_step(env, action, agent_id)` **before** ``env.step``
    (so the pre-action game/interaction state is intact and the chosen target is
    still resolvable). Reuse one instance per episode, then read :attr:`counts`
    (raw integers) and log them via :meth:`MetricsLogger.log_timing`.

    Metrics (numerator/denominator counts; derive rates as num/den):

    * **CTAB** — Combat Trick casts during the declare-blockers window before blocks
      are confirmed (``phase==DECLARE_BLOCKERS`` and not yet confirmed), whether the
      pump happens before or after the block is selected — both affect the combat. A
      trick wasted in a main phase, or cast after blocks are confirmed (too late), is
      excluded.
    * **trick_offturn** (numerator over ``ctab_den``) — the broader hold-and-react
      signal: tricks cast on the *opponent's* turn (reactively, while the buff is live
      for that turn's combat) rather than wasted at sorcery speed on the agent's own
      turn. Less window-specific than CTAB; the right headline when a one-attacker board
      makes any off-turn cast sufficient.
    * **RSBT** — removal casts that hit the highest-``effective_power`` enemy
      creature; ``rsbt_premature`` counts removal spent while a strictly larger
      enemy creature was on board (the complement signal).
    * **RHIW** — agent turns where it had castable removal + mana + a legal enemy
      creature target during its own main (``rhiw_opp``), of which it *held*
      rather than firing at sorcery speed (``rhiw_held``); ``rhiw_hold_hit``
      counts holds later cashed in on an enemy creature reactively.
    * **M6** — self-cast hygiene: damage instants aimed at the agent's own face or
      creatures (should stay 0; regression guard for the is_opponent encoder fix).
    * **target-appropriateness** (targ_appr) — across ALL targeted spells, fraction
      whose target ownership matches the effect class: harmful (damage/destroy/bounce/
      exile) -> enemy, beneficial (buff) -> own. The headline card-understanding metric.
    * **off-turn utilization** (exposure guard): off-turn NEUTRAL windows that had
      a legal non-Pass action, and how often the agent took one.
    """

    def __init__(self) -> None:
        self.counts: Dict[str, int] = {f: 0 for f in TIMING_COUNT_FIELDS}
        self._pending_cast: Optional[_CastContext] = None
        # Per-turn RHIW bookkeeping: turn -> {"opp": bool, "fired_main": bool}.
        self._turns: Dict[int, Dict[str, bool]] = {}
        self._cur_turn: Optional[int] = None
        self._holding_removal = False  # carried a held removal past an opportunity
        # Per-decision records for the conditional intuition metrics (M-A/M-B): one entry
        # per targeted instant cast, with the beatdown index B at cast time and the
        # effect/target classification. See docs/INTUITION_FRAMEWORK.md.
        self.decisions: List[Dict[str, Any]] = []

    # -- public API -------------------------------------------------------
    def record_step(self, env, action: int, agent_id: int) -> None:
        """Observe one *agent* decision before it is applied to ``env``."""
        game = env.game
        prio = game.priority_player
        # Only attribute behavior to the learning agent's own decisions.
        if prio.player_id != agent_id:
            return
        active = game.active_player
        state_name = env._interaction_state.name
        phase_name = game.phase_handler.current_phase.name
        turn = game.phase_handler.turn_number
        is_off_turn = prio.player_id != active.player_id

        # Turn rollover: settle the previous turn's hold decision.
        if self._cur_turn is None:
            self._cur_turn = turn
        elif turn != self._cur_turn:
            self._close_turn(self._cur_turn)
            self._cur_turn = turn

        if state_name == "NEUTRAL":
            self._record_neutral(env, action, prio, phase_name, turn, is_off_turn)
        elif state_name == "SELECT_TARGET" and self._pending_cast is not None:
            target = env._resolve_target(action)
            self._finalize_cast(self._pending_cast, target, prio)
            self._pending_cast = None

    def finalize_episode(self) -> Dict[str, int]:
        """Settle trailing per-turn state and return the raw count dict."""
        if self._cur_turn is not None:
            self._close_turn(self._cur_turn)
        return dict(self.counts)

    # -- internals --------------------------------------------------------
    def _record_neutral(self, env, action, prio, phase_name, turn, is_off_turn) -> None:
        # off-turn utilization (exposure guard): did a real non-Pass option exist,
        # and did the agent take it instead of passing?
        if is_off_turn:
            mask = env._valid_mask
            non_pass = [i for i, ok in enumerate(mask) if ok and i != env.OFFSET_PASS]
            if non_pass:
                self.counts["offturn_windows"] += 1
                if action != env.OFFSET_PASS:
                    self.counts["offturn_acted"] += 1

        # RHIW opportunity: own main, holding a castable removal w/ a legal enemy
        # creature target. Detected at any of the turn's main NEUTRAL windows.
        if (not is_off_turn) and phase_name in _MAIN_PHASES:
            if self._has_castable_removal_vs_creature(env.game, prio):
                self._turn(turn)["opp"] = True

        # Cast initiation: a non-land hand slot outside cleanup.
        if env.OFFSET_HAND <= action < env.OFFSET_HAND + env.HAND_SIZE:
            if phase_name == "CLEANUP":
                return
            card = env._get_hand_card(action - env.OFFSET_HAND)
            if card is None or card.is_land():
                return
            ctx = _CastContext(
                name=card.name,
                phase_name=phase_name,
                blocks_pending=bool(env._pending_blocks),
                blocks_declared=bool(env._blocks_declared),
                is_off_turn=is_off_turn,
                turn=turn,
                enemy_creatures=self._enemy_creatures(env.game, prio),
                beatdown=beatdown_index_from_game(env.game, prio.player_id),
            )
            if card.target_types:
                self._pending_cast = ctx  # finalize once the target is chosen
            else:
                self._finalize_cast(ctx, target=None, controller=prio)

    def _finalize_cast(self, ctx: _CastContext, target, controller) -> None:
        name = ctx.name
        # Classify the target relative to the agent (duck-typed: Card has card_id,
        # Player has player_id but no card_id).
        is_card = hasattr(target, "card_id")
        is_player = (target is not None) and (not is_card) and hasattr(target, "player_id")
        target_is_enemy_creature = (
            is_card and target.is_creature() and target.controller_id != controller.player_id
        )
        target_is_own = (
            (is_player and target.player_id == controller.player_id)
            or (is_card and getattr(target, "controller_id", None) == controller.player_id)
        )

        # CTAB — combat trick timing. Counts a trick cast during the declare-blockers
        # window before blocks are locked in (so it actually affects the combat), whether
        # the agent pumps before OR after selecting its block — both are correctly-timed
        # in-combat casts (verified: a winning trick_gate policy pumps the blocker, then
        # declares the block). Only a trick wasted in a main phase, or cast after blocks
        # are confirmed (too late), is excluded.
        if name in COMBAT_TRICK_NAMES:
            self.counts["ctab_den"] += 1
            if ctx.phase_name == "DECLARE_BLOCKERS" and not ctx.blocks_declared:
                self.counts["ctab_num"] += 1
            # The broader "did it learn to TIME the trick" signal: cast reactively on the
            # opponent's turn (the EOT buff stays live through that turn's combat) rather
            # than wasted at sorcery speed on the agent's own turn (where it wears off
            # before the opponent attacks). This is the hold-and-react skill; CTAB above is
            # the stricter declare-blockers-specific variant.
            if ctx.is_off_turn:
                self.counts["trick_offturn"] += 1

        # M6 — self-cast hygiene for damage instants.
        if name in DAMAGE_INSTANT_NAMES:
            self.counts["m6_den"] += 1
            if target_is_own:
                self.counts["m6_num"] += 1

        # Target-appropriateness — the headline card-understanding metric (Phase 1/2).
        # Classify the spell by EFFECT (not name): harmful (damage/destroy/bounce/exile)
        # should hit an ENEMY target; beneficial (buff) should hit the agent's OWN
        # creature. Appropriate iff effect class matches target ownership. Spans all
        # targeted spells, unlike M6 (damage-only).
        ed = effect_descriptor_for_name(name)
        harmful = bool(ed.deals_damage or ed.destroys or ed.bounces or ed.exiles)
        beneficial = bool(ed.buff_power or ed.buff_toughness)
        target_is_enemy = target_is_enemy_creature or (
            is_player and target.player_id != controller.player_id
        )
        if (harmful or beneficial) and (is_card or is_player):
            self.counts["targ_appr_den"] += 1
            if (harmful and target_is_enemy) or (beneficial and target_is_own):
                self.counts["targ_appr_num"] += 1

        # Per-decision record for the conditional intuition metrics (M-A/M-B). action_class:
        # "aggressive" = harmful->enemy face, beneficial->own (race/commit); "reactive" =
        # harmful->enemy creature (interact/remove). Keyed by the beatdown index B at cast.
        if harmful or beneficial:
            if harmful and is_player and target_is_enemy:
                action_class = "aggressive"   # burn face
            elif harmful and target_is_enemy_creature:
                action_class = "reactive"     # removal
            elif beneficial and target_is_own:
                action_class = "aggressive"   # commit the buff
            else:
                action_class = "other"
            self.decisions.append({
                "name": name,
                "B": ctx.beatdown,
                "phase": ctx.phase_name,
                "is_off_turn": ctx.is_off_turn,
                "harmful": harmful,
                "beneficial": beneficial,
                "target_is_enemy": bool(target_is_enemy),
                "target_is_own": bool(target_is_own),
                "action_class": action_class,
            })

        # RSBT / RHIW — removal aimed at an enemy creature.
        if name in REMOVAL_NAMES and target_is_enemy_creature:
            self.counts["rsbt_den"] += 1
            enemy = ctx.enemy_creatures
            if enemy:
                max_power = max(c.effective_power for c in enemy)
                if target.effective_power >= max_power:
                    self.counts["rsbt_num"] += 1
                if any(c.effective_power > target.effective_power for c in enemy):
                    self.counts["rsbt_premature"] += 1
            reactive = ctx.is_off_turn or ctx.phase_name not in _MAIN_PHASES
            if reactive:
                if self._holding_removal:
                    self.counts["rhiw_hold_hit"] += 1
                    self._holding_removal = False
            else:
                # fired at sorcery speed during the agent's own main this turn
                self._turn(ctx.turn)["fired_main"] = True

    def _close_turn(self, turn: int) -> None:
        rec = self._turns.get(turn)
        if not rec or not rec.get("opp"):
            return
        self.counts["rhiw_opp"] += 1
        if not rec.get("fired_main"):
            self.counts["rhiw_held"] += 1
            self._holding_removal = True  # carried into later (reactive) windows

    def _turn(self, turn: int) -> Dict[str, bool]:
        return self._turns.setdefault(turn, {})

    @staticmethod
    def _enemy_creatures(game, controller) -> List[Any]:
        from forge2p.zone import ZoneType
        out: List[Any] = []
        for opp in game.opponents(controller.player_id):
            for card in opp.zone(ZoneType.BATTLEFIELD):
                if card.is_creature():
                    out.append(card)
        return out

    def _has_castable_removal_vs_creature(self, game, player) -> bool:
        from forge2p.zone import ZoneType
        phase = game.phase_handler.current_phase
        for card in player.zone(ZoneType.HAND):
            if card.name not in REMOVAL_NAMES:
                continue
            if not game._can_cast_card(card, player, phase):
                continue
            for target in game.valid_targets(card):
                if (hasattr(target, "card_id") and target.is_creature()
                        and target.controller_id != player.player_id):
                    return True
        return False
