"""A competent control heuristic for the instant-timing "Tempo" deck.

`AggroBot` plays the aggro deck (dump creatures, attack, burn face). The Tempo
deck (vanilla creatures + Lightning Bolt / Burst Lightning / Murder / Combat
Trick) wins a *different* way: trade efficiently, kill the un-burnable 5/5 bombs
with Murder, block to stay alive, and snap a Combat Trick at the blocks-pending
window to win a fight. `TempoBot` encodes that line.

It exists for two reasons (mirroring AggroBot's role on the aggro deck):
  1. A fixed, competent yardstick to test whether the timing matchup is winnable
     at all (random/aggro-on-Tempo both go 0% — see docs/INSTANT_TIMING_PLAN.md).
  2. A demonstrator for behavior cloning, to warm-start PPO past the sparse-reward
     cold start that pins from-scratch training at 0% win-rate.

Same `act(...)` 6-tuple interface as the trainer policy and the other bots.
"""

from __future__ import annotations

from typing import Optional, Tuple

import torch
from torch import Tensor

from forge2p.card import Card
from forge2p.phase import PhaseType
from forge2p.player import Player
from forge2p.sequential_env import SequentialForge2PEnv, InteractionState
from forge2p.zone import ZoneType


# Power at/above which a creature is a "real threat" worth Murder (burn can't kill
# the deck's 5/5 bombs, so Murder must be saved for them).
BIG_THREAT_POWER = 4
DAMAGE_INSTANTS = frozenset({"Lightning Bolt", "Burst Lightning"})
DAMAGE_AMOUNT = {"Lightning Bolt": 3, "Burst Lightning": 2}


class TempoBot:
    def __init__(self, env: SequentialForge2PEnv):
        self.env = env

    def initial_state(self, batch_size: int = 1, device: Optional[torch.device] = None) -> Tuple[Tensor, Tensor]:
        return torch.zeros(1), torch.zeros(1)

    def act(self, observation, action_mask, game, state, acting_player,
            epsilon: float = 0.0, deterministic: bool = False):
        legal = [i for i, m in enumerate(action_mask) if m]
        idx = self._choose(legal, game) if legal else 0
        return idx, idx, torch.tensor(0.0), torch.tensor(0.0), state, torch.zeros(1)

    # -- helpers ---------------------------------------------------------------
    def _me(self, game) -> Player:
        return game.priority_player

    def _opp(self, game) -> Player:
        return game.opponents(game.priority_player.player_id)[0]

    def _enemy_creatures(self, game):
        return [c for c in self._opp(game).zone(ZoneType.BATTLEFIELD) if c.is_creature()]

    def _hand_slot(self, legal, game, predicate):
        env = self.env
        for a in legal:
            if env.OFFSET_HAND <= a < env.OFFSET_HAND + env.HAND_SIZE:
                card = env._get_hand_card(a - env.OFFSET_HAND)
                if card is not None and predicate(card):
                    return a
        return None

    # -- target selection ------------------------------------------------------
    def _choose_target(self, legal, game) -> int:
        env = self.env
        src = env._pending_source
        card = src[0] if isinstance(src, tuple) else src
        name = getattr(card, "name", "")

        opp_board_slots = [a for a in legal
                           if env.OFFSET_OPP_BOARD <= a < env.OFFSET_OPP_BOARD + env.OPP_BOARD_SIZE]
        my_board_slots = [a for a in legal
                          if env.OFFSET_MY_BOARD <= a < env.OFFSET_MY_BOARD + env.BOARD_SIZE]

        # Map an opp-board slot back to its creature so we can target by power.
        opp = self._opp(game)
        opp_board = sorted(opp.zone(ZoneType.BATTLEFIELD), key=lambda c: c.card_id)

        def slot_creature(a):
            idx = a - env.OFFSET_OPP_BOARD
            return opp_board[idx] if 0 <= idx < len(opp_board) else None

        if name == "Combat Trick":
            # Buff one of our own blockers/attackers (prefer the biggest so it wins
            # the most fights). Targets are our creatures (MY_BOARD).
            if my_board_slots:
                best = max(my_board_slots,
                           key=lambda a: self._my_creature_power(game, a))
                return best
            return legal[0]

        if name == "Murder":
            # Destroy the biggest enemy creature (the bombs burn can't touch).
            if opp_board_slots:
                return max(opp_board_slots, key=lambda a: (slot_creature(a).effective_power
                                                           if slot_creature(a) else -1))
            return legal[0]

        if name in DAMAGE_INSTANTS:
            dmg = DAMAGE_AMOUNT.get(name, 3)
            # Prefer a creature this burn can actually KILL (toughness <= dmg),
            # biggest such first; never waste it on the un-killable bombs.
            killable = [a for a in opp_board_slots
                        if slot_creature(a) and slot_creature(a).effective_toughness <= dmg]
            if killable:
                return max(killable, key=lambda a: slot_creature(a).effective_power)
            # No killable creature: send it at the opponent's face for reach.
            if env.OFFSET_OPP_PLAYER in legal:
                return env.OFFSET_OPP_PLAYER
            if opp_board_slots:
                return opp_board_slots[0]
            return legal[0]

        # Unknown spell: prefer enemy face/board, never our own stuff.
        if env.OFFSET_OPP_PLAYER in legal:
            return env.OFFSET_OPP_PLAYER
        if opp_board_slots:
            return opp_board_slots[0]
        return legal[0]

    def _my_creature_power(self, game, slot) -> int:
        env = self.env
        me = self._me(game)
        my_board = sorted(me.zone(ZoneType.BATTLEFIELD), key=lambda c: c.card_id)
        idx = slot - env.OFFSET_MY_BOARD
        return my_board[idx].effective_power if 0 <= idx < len(my_board) else -1

    # -- main decision ---------------------------------------------------------
    def _choose(self, legal, game) -> int:
        env = self.env
        st = env._interaction_state

        if st == InteractionState.SELECT_TARGET:
            return self._choose_target(legal, game)
        if st == InteractionState.SELECT_ATTACKER_TO_BLOCK:
            # Block the biggest attacker on offer (most damage / best trade).
            opp_slots = [a for a in legal
                         if env.OFFSET_OPP_BOARD <= a < env.OFFSET_OPP_BOARD + env.OPP_BOARD_SIZE]
            opp = self._opp(game)
            opp_board = sorted(opp.zone(ZoneType.BATTLEFIELD), key=lambda c: c.card_id)
            if opp_slots:
                return max(opp_slots, key=lambda a: (opp_board[a - env.OFFSET_OPP_BOARD].effective_power
                                                     if 0 <= a - env.OFFSET_OPP_BOARD < len(opp_board) else -1))
            return legal[0]
        if st == InteractionState.ORDER_BLOCKERS:
            return legal[0]
        if st != InteractionState.NEUTRAL:
            return legal[0]

        phase = game.phase_handler.current_phase
        me = self._me(game)
        is_my_turn = me.player_id == game.active_player.player_id

        # --- Removal on my own turn: kill the biggest enemy threat proactively ---
        # (Cast at sorcery speed in main; off-turn we react in DECLARE_BLOCKERS below.)
        enemies = self._enemy_creatures(game)
        biggest = max((c.effective_power for c in enemies), default=0)

        # --- Declare attackers: pressure with creatures that won't just die ---
        if phase == PhaseType.DECLARE_ATTACKERS and is_my_turn:
            # Attack with everything if the opponent has no creatures that profitably
            # block; otherwise still apply pressure (trades favor removal-backed Tempo).
            for a in legal:
                if env.OFFSET_MY_BOARD <= a < env.OFFSET_MY_BOARD + env.BOARD_SIZE:
                    return a
            if env.OFFSET_CONFIRM in legal:
                return env.OFFSET_CONFIRM

        # --- Declare blockers (defending): trick first, then block ---
        if phase == PhaseType.DECLARE_BLOCKERS and not is_my_turn:
            # CTAB: if blocks are already pending and we hold a Combat Trick, snap it
            # now (pre-CONFIRM) to win the fight.
            if env._pending_blocks:
                trick = self._hand_slot(legal, game, lambda c: c.name == "Combat Trick")
                if trick is not None:
                    return trick
            # Start a block with one of our creatures (the SELECT step picks whom).
            for a in legal:
                if env.OFFSET_MY_BOARD <= a < env.OFFSET_MY_BOARD + env.BOARD_SIZE:
                    return a
            if env.OFFSET_CONFIRM in legal:
                return env.OFFSET_CONFIRM

        # --- Main / priority windows: land, removal, develop ---
        # 1. Play a land.
        land = self._hand_slot(legal, game, lambda c: c.is_land())
        if land is not None and is_my_turn:
            return land

        # 2. Murder the biggest enemy threat (power >= 4: the un-burnable bombs).
        if biggest >= BIG_THREAT_POWER:
            murder = self._hand_slot(legal, game, lambda c: c.name == "Murder")
            if murder is not None:
                return murder

        # 3. Burn a creature this damage can kill (don't waste on bombs).
        for c in enemies:
            for nm, dmg in DAMAGE_AMOUNT.items():
                if c.effective_toughness <= dmg:
                    burn = self._hand_slot(legal, game, lambda card, nm=nm: card.name == nm)
                    if burn is not None:
                        return burn

        # 4. Develop a creature.
        creature = self._hand_slot(legal, game, lambda c: c.is_creature())
        if creature is not None and is_my_turn:
            return creature

        if env.OFFSET_CONFIRM in legal:
            return env.OFFSET_CONFIRM
        if env.OFFSET_PASS in legal:
            return env.OFFSET_PASS
        return legal[0]
