"""A simple, correct aggro heuristic for the mono-red training deck.

The existing `ScriptedControlBot` is a *control* bot that holds removal for
power>=4 threats (which never exist — the deck tops out at 3 power) and only
attacks "when safe", so it loses ~100% to a random opponent in this aggressive
mirror. `AggroBot` is the opposite and the right baseline for this deck: play a
land, dump creatures, attack with everything, and throw Drill Shot at the
opponent's face for reach. It is deliberately tiny and beats random handily,
which makes it a usable fixed eval baseline *and* a good demonstrator for
behavior cloning (`imitation/bc_from_scripted.py`).

Implements the same `act(...)` 6-tuple interface as the trainer's policy and the
other bots, and reads the env's interaction state via the `env` handle.
"""

from __future__ import annotations

from typing import Optional, Sequence, Tuple

import torch
from torch import Tensor

from forge2p.sequential_env import SequentialForge2PEnv, InteractionState
from forge2p.phase import PhaseType


class AggroBot:
    def __init__(self, env: SequentialForge2PEnv):
        self.env = env

    def initial_state(self, batch_size: int = 1, device: Optional[torch.device] = None) -> Tuple[Tensor, Tensor]:
        return torch.zeros(1), torch.zeros(1)

    def act(self, observation, action_mask, game, state, acting_player, epsilon: float = 0.0, deterministic: bool = False):
        legal = [i for i, m in enumerate(action_mask) if m]
        idx = self._choose(legal, game) if legal else 0
        return idx, idx, torch.tensor(0.0), torch.tensor(0.0), state, torch.zeros(1)

    def _choose(self, legal, game) -> int:
        env = self.env
        st = env._interaction_state

        # --- Multi-step interactions ---
        if st == InteractionState.SELECT_TARGET:
            # Aggro: burn face if allowed, else hit the first available creature.
            if env.OFFSET_OPP_PLAYER in legal:
                return env.OFFSET_OPP_PLAYER
            for a in legal:
                if env.OFFSET_OPP_BOARD <= a < env.OFFSET_OPP_BOARD + env.OPP_BOARD_SIZE:
                    return a
            return legal[0]
        if st in (InteractionState.SELECT_ATTACKER_TO_BLOCK, InteractionState.ORDER_BLOCKERS):
            return legal[0]
        if st != InteractionState.NEUTRAL:
            return legal[0]

        phase = game.phase_handler.current_phase

        # --- Declare attackers: attack with everything, then confirm ---
        if phase == PhaseType.DECLARE_ATTACKERS:
            for a in legal:
                if env.OFFSET_MY_BOARD <= a < env.OFFSET_MY_BOARD + env.BOARD_SIZE:
                    return a  # select an attacker (monotonic selection makes this converge)
            if env.OFFSET_CONFIRM in legal:
                return env.OFFSET_CONFIRM

        # --- Declare blockers (we are defending): race, don't block ---
        if phase == PhaseType.DECLARE_BLOCKERS and env.OFFSET_CONFIRM in legal:
            return env.OFFSET_CONFIRM

        # --- Main phases: land, then dump spells (creatures + Drill Shot) ---
        land_slot = None
        spell_slot = None
        for a in legal:
            if env.OFFSET_HAND <= a < env.OFFSET_HAND + env.HAND_SIZE:
                card = env._get_hand_card(a - env.OFFSET_HAND)
                if card is None:
                    continue
                if card.is_land():
                    land_slot = a if land_slot is None else land_slot
                elif spell_slot is None:
                    spell_slot = a
        if land_slot is not None:
            return land_slot
        if spell_slot is not None:
            return spell_slot

        if env.OFFSET_CONFIRM in legal:
            return env.OFFSET_CONFIRM
        if env.OFFSET_PASS in legal:
            return env.OFFSET_PASS
        return legal[0]
