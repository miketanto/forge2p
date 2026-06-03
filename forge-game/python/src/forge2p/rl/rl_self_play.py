"""Minimal self-play training example using Forge2PEnv and PyTorch."""

from __future__ import annotations

import argparse
import math
import os
import random
import sys
import time
from dataclasses import dataclass, asdict
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import torch
from torch import Tensor, nn
from torch.distributions import Categorical

from forge2p.card import Card
from forge2p.sequential_env import SequentialForge2PEnv
from forge2p.game import Game
from forge2p.phase import PhaseType
from forge2p.player import Player
from forge2p.zone import ZoneType
from forge2p.features import CardTemplateVocab
from forge2p.features.sequential_encoder import SequentialObservationEncoder


STARTING_LIFE = 20
DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")

_PHASE_ORDER: List[PhaseType] = PhaseType.default_sequence()


def _build_observation_encoder(use_zone_cache: bool = False) -> SequentialObservationEncoder:
    return SequentialObservationEncoder(
        CardTemplateVocab(),
        starting_life=STARTING_LIFE,
        phase_order=_PHASE_ORDER,
    )


_ACTIVE_OBSERVATION_ENCODER: SequentialObservationEncoder = _build_observation_encoder()


def _set_active_encoder(encoder: SequentialObservationEncoder) -> None:
    global _ACTIVE_OBSERVATION_ENCODER
    _ACTIVE_OBSERVATION_ENCODER = encoder


def _active_encoder() -> SequentialObservationEncoder:
    return _ACTIVE_OBSERVATION_ENCODER


CARD_SIGNATURE = Tuple[
    Optional[str],
    Tuple[str, ...],
    Tuple[str, ...],
    Optional[int],
    Optional[int],
    Optional[str],
    Tuple[str, ...],
]


@dataclass
class SelfPlayConfig:
    """Hyperparameters for the self-play demo."""

    episodes: int = 500
    learning_rate: float = 1e-3
    gamma: float = 1.0  # episodic win/loss signal
    seed: int = 7
    env_seed: Optional[int] = None
    checkpoint_interval: int = 300
    evaluation_games: int = 10
    resume_from: Optional[str] = None
    cache_zone_embeddings: bool = False
    previous_opponent_prob: float = 0.0
    epsilon: float = 0.05
    epsilon_start: float = 1.0
    epsilon_decay_episodes: Optional[int] = None
    batch_size: int = 1
    randomize_env: bool = False
    mirror_draws: bool = False


def _build_player(player_id: int, name: str, base_card_id: int) -> Player:
    player = Player(player_id=player_id, name=name)
    player.ensure_zones()
    library = player.zone(ZoneType.LIBRARY)
    offset = 0

    def add_card(**kwargs) -> None:
        nonlocal offset
        library.add(
            Card(
                card_id=base_card_id + offset,
                owner_id=player_id,
                **kwargs,
            )
        )
        offset += 1

    # Lands
    for _ in range(16):
        add_card(
            name=f"Training Land {player_id}-{offset}",
            types=("Land",),
            mana_production="R",
        )

    # Simple creatures without activated abilities.
    for _ in range(12):
        add_card(
            name="Sparring Recruit",
            mana_cost="1R",
            types=("Creature",),
            power=2,
            toughness=2,
        )

    for _ in range(8):
        add_card(
            name="Training Captain",
            mana_cost="2R",
            types=("Creature",),
            power=2,
            toughness=3,
        )

    # Sorcery-speed burn spell.
    for _ in range(4):
        add_card(
            name="Drill Shot",
            mana_cost="R",
            types=("Sorcery",),
            target_types=("Player", "Creature"),
        )

    # Fill remaining slots with additional creatures for a 40-card deck.
    while offset < 40:
        add_card(
            name="Reserve Infantry",
            mana_cost="2R",
            types=("Creature",),
            power=3,
            toughness=2,
        )
    return player


def _build_deck(player_id: int, name: str, base_card_id: int, specs) -> Player:
    """Build a 40-card library from specs = [(count, kwargs), ...]. Costs must be space-free."""
    player = Player(player_id=player_id, name=name)
    player.ensure_zones()
    library = player.zone(ZoneType.LIBRARY)
    offset = 0
    for count, kwargs in specs:
        for _ in range(count):
            library.add(Card(card_id=base_card_id + offset, owner_id=player_id, **kwargs))
            offset += 1
    return player


# --- Instant-timing scenario decks (see docs/INSTANT_TIMING_PLAN.md) -----------------
# Tempo = the learning seat (players[0]): creatures + instant-speed interaction it must
# learn to TIME. Aggro = the fixed AggroBot opponent (players[1]) with un-burnable 5/5
# bombs, so removal must be saved for them. All instants are Instant-typed so they can be
# cast off-turn; all costs are space-free (ManaCost.parse mis-handles spaces).
_TEMPO_SPECS = [
    (17, dict(name="Mountain", types=("Land",), mana_production="R")),
    (5, dict(name="Tempo Bear", mana_cost="1R", types=("Creature",), power=2, toughness=2)),
    (4, dict(name="Tempo Soldier", mana_cost="2R", types=("Creature",), power=2, toughness=3)),
    (3, dict(name="Tempo Raider", mana_cost="2R", types=("Creature",), power=3, toughness=2)),
    (3, dict(name="Lightning Bolt", mana_cost="R", types=("Instant",), target_types=("Player", "Creature"))),
    (2, dict(name="Burst Lightning", mana_cost="R", types=("Instant",), target_types=("Player", "Creature"))),
    (3, dict(name="Murder", mana_cost="2", types=("Instant",), target_types=("Creature",))),
    (3, dict(name="Combat Trick", mana_cost="R", types=("Instant",), target_types=("Creature",))),
]
_AGGRO_SPECS = [
    (17, dict(name="Mountain", types=("Land",), mana_production="R")),
    (10, dict(name="Goblin Raider", mana_cost="R", types=("Creature",), power=2, toughness=1)),
    (9, dict(name="Goblin Brute", mana_cost="1R", types=("Creature",), power=2, toughness=2)),
    (4, dict(name="Hill Giant Bomb", mana_cost="4", types=("Creature",), power=5, toughness=5)),
]

# Symmetric mono-red mirror WITH instant-speed interaction (scenario="mirror_timing").
# BOTH seats get this identical 40-card deck, so the match is ~50% by symmetry and PPO
# always has a winner/loser to learn from, while Lightning Bolt + Combat Trick turn the
# forced-pass windows into real hold/fire timing decisions. Contrast scenario="timing",
# whose asymmetric Tempo-vs-5/5-bombs deck the agent could never win (0% WR -> no
# gradient -> flat metrics). Costs space-free; instants are Instant-typed for off-turn.
def _mirror_timing_specs(bolt_name: str = "Lightning Bolt"):
    # bolt_name is parameterized for the transfer eval: scenario="mirror_timing_transfer"
    # swaps "Lightning Bolt" -> "Volt Strike" (same effect/cost/stats/targets, different
    # name) to test whether learned behavior rides the effect descriptor or the name.
    return [
        (16, dict(name="Mountain", types=("Land",), mana_production="R")),
        (12, dict(name="Mono Bear", mana_cost="1R", types=("Creature",), power=2, toughness=2)),
        (6, dict(name="Mono Soldier", mana_cost="2R", types=("Creature",), power=2, toughness=3)),
        (3, dict(name=bolt_name, mana_cost="R", types=("Instant",), target_types=("Player", "Creature"))),
        (3, dict(name="Combat Trick", mana_cost="R", types=("Instant",), target_types=("Creature",))),
    ]


_MIRROR_TIMING_SPECS = _mirror_timing_specs()  # default (Lightning Bolt)


def _build_tempo_player(player_id: int, name: str, base_card_id: int) -> Player:
    return _build_deck(player_id, name, base_card_id, _TEMPO_SPECS)


def _build_aggro_player(player_id: int, name: str, base_card_id: int) -> Player:
    return _build_deck(player_id, name, base_card_id, _AGGRO_SPECS)


def _build_mirror_timing_player(player_id: int, name: str, base_card_id: int,
                                bolt_name: str = "Lightning Bolt") -> Player:
    return _build_deck(player_id, name, base_card_id, _mirror_timing_specs(bolt_name))


# trick_gate: a forced-timing PUZZLE. The board/hands are set up explicitly each reset
# (see SelfPlayEnv._configure_trick_gate); the library is just filler Mountains so draws
# never introduce new threats/answers and the puzzle stays decided by the one trick.
_TRICK_GATE_SPECS = [(20, dict(name="Mountain", types=("Land",), mana_production="R"))]


def _build_trick_gate_player(player_id: int, name: str, base_card_id: int) -> Player:
    return _build_deck(player_id, name, base_card_id, _TRICK_GATE_SPECS)


def _configure_opening_hand(player: Player, base_id: int) -> None:
    hand = player.zone(ZoneType.HAND)
    library = player.zone(ZoneType.LIBRARY)
    for card in list(hand):
        hand.remove(card)
        library.add(card, position=0)

    cards = [
        Card(
            card_id=base_id + 1,
            name="Mountain",
            owner_id=player.player_id,
            types=("Land",),
            mana_production="R",
        ),
        Card(
            card_id=base_id + 2,
            name="Mountain",
            owner_id=player.player_id,
            types=("Land",),
            mana_production="R",
        ),
        Card(
            card_id=base_id + 3,
            name="Sparring Recruit",
            owner_id=player.player_id,
            mana_cost="1R",
            types=("Creature",),
            power=2,
            toughness=2,
        ),
        Card(
            card_id=base_id + 4,
            name="Training Captain",
            owner_id=player.player_id,
            mana_cost="2R",
            types=("Creature",),
            power=2,
            toughness=3,
        ),
        Card(
            card_id=base_id + 5,
            name="Drill Shot",
            owner_id=player.player_id,
            mana_cost="R",
            types=("Sorcery",),
            target_types=("Player", "Creature"),
        ),
        Card(
            card_id=base_id + 6,
            name="Drill Shot",
            owner_id=player.player_id,
            mana_cost="R",
            types=("Sorcery",),
            target_types=("Player", "Creature"),
        ),
        Card(
            card_id=base_id + 7,
            name="Sparring Recruit",
            owner_id=player.player_id,
            mana_cost="1R",
            types=("Creature",),
            power=2,
            toughness=2,
        ),
    ]

    for card in cards:
        hand.add(card)


def _set_hand(player: Player, base_id: int, specs) -> None:
    """Replace player's hand with the given card specs (returns drawn cards to library)."""
    hand = player.zone(ZoneType.HAND)
    library = player.zone(ZoneType.LIBRARY)
    for card in list(hand):
        hand.remove(card)
        library.add(card, position=0)
    for offset, kwargs in enumerate(specs):
        hand.add(Card(card_id=base_id + offset, owner_id=player.player_id, **kwargs))


def _configure_tempo_hand(player: Player, base_id: int) -> None:
    # Lands + a creature + one of each interaction type, so early episodes contain
    # hold/fire decisions (RSBT: Murder vs the bomb; CTAB: the Combat Trick after blocks).
    _set_hand(player, base_id, [
        dict(name="Mountain", types=("Land",), mana_production="R"),
        dict(name="Mountain", types=("Land",), mana_production="R"),
        dict(name="Tempo Bear", mana_cost="1R", types=("Creature",), power=2, toughness=2),
        dict(name="Tempo Soldier", mana_cost="2R", types=("Creature",), power=2, toughness=3),
        dict(name="Lightning Bolt", mana_cost="R", types=("Instant",), target_types=("Player", "Creature")),
        dict(name="Murder", mana_cost="2", types=("Instant",), target_types=("Creature",)),
        dict(name="Combat Trick", mana_cost="R", types=("Instant",), target_types=("Creature",)),
    ])


def _configure_aggro_hand(player: Player, base_id: int) -> None:
    _set_hand(player, base_id, [
        dict(name="Mountain", types=("Land",), mana_production="R"),
        dict(name="Mountain", types=("Land",), mana_production="R"),
        dict(name="Goblin Raider", mana_cost="R", types=("Creature",), power=2, toughness=1),
        dict(name="Goblin Raider", mana_cost="R", types=("Creature",), power=2, toughness=1),
        dict(name="Goblin Brute", mana_cost="1R", types=("Creature",), power=2, toughness=2),
        dict(name="Goblin Brute", mana_cost="1R", types=("Creature",), power=2, toughness=2),
        dict(name="Hill Giant Bomb", mana_cost="4", types=("Creature",), power=5, toughness=5),
    ])


def _configure_mirror_timing_hand(player: Player, base_id: int, bolt_name: str = "Lightning Bolt") -> None:
    # Both seats get this identical opening hand: lands + creatures to fight + a Bolt and
    # a Combat Trick already in hand, so hold/fire timing decisions show up from turn one.
    _set_hand(player, base_id, [
        dict(name="Mountain", types=("Land",), mana_production="R"),
        dict(name="Mountain", types=("Land",), mana_production="R"),
        dict(name="Mono Bear", mana_cost="1R", types=("Creature",), power=2, toughness=2),
        dict(name="Mono Soldier", mana_cost="2R", types=("Creature",), power=2, toughness=3),
        dict(name="Mono Bear", mana_cost="1R", types=("Creature",), power=2, toughness=2),
        dict(name=bolt_name, mana_cost="R", types=("Instant",), target_types=("Player", "Creature")),
        dict(name="Combat Trick", mana_cost="R", types=("Instant",), target_types=("Creature",)),
    ])


class SelfPlayEnv(SequentialForge2PEnv):
    """Environment wrapper that resets to a deterministic red-mirror setup."""

    def __init__(self, seed: int, alternate_starting_player: bool = True, mirror_draws: bool = False, decision_point_mode: bool = False, scenario: str = "mirror", main_only_instants: bool = False) -> None:
        self._seed = seed
        self._alternate_starting_player = alternate_starting_player
        self._mirror_draws = mirror_draws
        # "mirror" = the legacy mono-red mirror (default; do not break existing checkpoints/eval).
        # "timing" = asymmetric Tempo(players[0], learning) vs Aggro(players[1], fixed bot) with
        #            instant-speed interaction the agent must learn to time.
        self._scenario = scenario
        game = self._build_game(seed)
        super().__init__(game, monotonic_attacker_selection=True, forbid_selection_cancellation=True,
                         decision_point_mode=decision_point_mode, main_only_instants=main_only_instants)
        self._starting_player_index = 0
        # |B| difficulty floor for race_read board sampling (the trainer anneals this for the
        # beatdown-index curriculum); 1 = the full board set (default, no curriculum).
        self._race_abs_b_min = 1

    def _build_game(self, seed: int) -> Game:
        random.seed(seed)
        torch.manual_seed(seed)
        scenario = getattr(self, "_scenario", "mirror")
        if scenario == "timing":
            player_a = _build_tempo_player(1, "Tempo", 10_000)
            player_b = _build_aggro_player(2, "Aggro", 20_000)
        elif scenario in ("mirror_timing", "mirror_timing_transfer"):
            # Symmetric instant-bearing mono-red deck. The _transfer variant renames
            # Lightning Bolt -> Volt Strike (same effect) for the card-understanding eval.
            bolt = "Volt Strike" if scenario == "mirror_timing_transfer" else "Lightning Bolt"
            player_a = _build_mirror_timing_player(1, "RedA", 10_000, bolt_name=bolt)
            player_b = _build_mirror_timing_player(2, "RedB", 20_000, bolt_name=bolt)
        elif scenario in ("trick_gate", "trick_gate_multi", "trick_gate_mixed",
                          "race_read", "race_read_mf", "save_removal"):
            # Forced-timing / role-read puzzle: players[0]=learning agent, players[1]=AggroBot.
            player_a = _build_trick_gate_player(1, "Agent", 10_000)
            player_b = _build_trick_gate_player(2, "Opp", 20_000)
        else:
            player_a = _build_player(1, "Chandra", 10_000)
            player_b = _build_player(2, "Koth", 20_000)
        return Game([player_a, player_b], random_seed=seed)

    def reset(self, *, seed: int | None = None, options=None):  # type: ignore[override]
        actual_seed = seed if seed is not None else self._seed
        self._seed = actual_seed
        self.game = self._build_game(actual_seed)
        # Reset parent (clears interaction state)
        observation, info = super().reset(seed=actual_seed, options=options)
        # Configure specific scenario
        self._configure_state()
        # Re-calculate mask based on new state
        self._update_mask()
        return self._observation(), self._build_info()

    def _configure_state(self) -> None:
        sc0 = getattr(self, "_scenario", "mirror")
        _TRICK_VARIANT = {"trick_gate": "single", "trick_gate_multi": "multi", "trick_gate_mixed": "mixed"}
        if sc0 in _TRICK_VARIANT:
            self._configure_trick_gate(variant=_TRICK_VARIANT[sc0])
            return
        if sc0 in ("race_read", "race_read_mf"):
            self._configure_race_read(multi_flavor=(sc0 == "race_read_mf"))
            return
        if sc0 == "save_removal":
            self._configure_save_removal()
            return
        starting_player = self.game.players[self._starting_player_index]
        self.game.phase_handler.reset(starting_player.player_id)
        self.game._active_player_id = starting_player.player_id  # pylint: disable=protected-access
        self.game._priority_player_id = starting_player.player_id  # pylint: disable=protected-access
        self.game._set_priority(starting_player.player_id)  # pylint: disable=protected-access
        self.game._priority_passes = 0  # pylint: disable=protected-access
        self.game._land_plays_remaining = self.game.rules.lands_per_turn  # pylint: disable=protected-access
        self.game._untap_completed = False  # pylint: disable=protected-access

        scenario = getattr(self, "_scenario", "mirror")
        for idx, (player, base) in enumerate(zip(self.game.players, (30_000, 40_000))):
            player.life = STARTING_LIFE
            player.mana_pool.clear()
            battlefield = player.zone(ZoneType.BATTLEFIELD)
            for permanent in list(battlefield):
                battlefield.remove(permanent)
                player.zone(ZoneType.GRAVEYARD).add(permanent)
            if scenario == "timing":
                # players[0] = Tempo (learning seat), players[1] = Aggro (fixed bot).
                (_configure_tempo_hand if idx == 0 else _configure_aggro_hand)(player, base)
            elif scenario in ("mirror_timing", "mirror_timing_transfer"):
                bolt = "Volt Strike" if scenario == "mirror_timing_transfer" else "Lightning Bolt"
                _configure_mirror_timing_hand(player, base, bolt_name=bolt)
            else:
                _configure_opening_hand(player, base)

        if self._mirror_draws:
            self._mirror_library_order()

        # Removed manual draw for second player as game engine now handles Play/Draw rule correctly
        # for player in self.game.players:
        #     if player.player_id != starting_player.player_id:
        #         player.draw(1)

        self.game.state_based_actions.check()
        while self.game.phase_handler.current_phase != PhaseType.MAIN_PRECOMBAT:
            self.game.advance_phase()
        self.game.state_based_actions.check()
        if self._alternate_starting_player:
            self._starting_player_index = 1 - self._starting_player_index
        else:
            self._starting_player_index = 0

    def _configure_trick_gate(self, variant: str = "single") -> None:
        """A forced-timing puzzle: the ONLY winning line is pumping the blocker with the
        Combat Trick at the pre-CONFIRM blocks-pending window.

        variant="multi" (scenario "trick_gate_multi"): opponent attacks with TWO creatures
        of different sizes (a 4/4 beater + a 2/2) but the agent has only one blocker —
        winning requires choosing the right block target (block the 4/4) AND pumping it.

        variant="mixed" (scenario "trick_gate_mixed"): opponent attacks with a 4/4 + a 3/3
        and the agent holds BOTH a Lightning Bolt and a Combat Trick. The unique winning
        line uses each spell on a DIFFERENTLY-owned target the same turn: Bolt the 3/3
        (harmful -> enemy creature; Bolt's 3 dmg kills the 3/3 but not the 4/4) AND
        pump-block the 4/4 (beneficial -> own creature). This is the direct test of Phase-1
        effect-conditioned targeting: a spell-blind policy cannot tell which spell wants
        which owner and fails. agent_life=3 / opp_life=2 so leaving either attacker
        unanswered is lethal and surviving wins next turn.

        players[0] = the learning agent (DEFENDER); players[1] = the fixed AggroBot
        (ATTACKER — it swings every turn and never blocks). The opponent starts, so the
        agent must defend on turn 1. Combat Trick is +3/+3 *until end of turn*, so it
        cannot be pre-cast on the agent's own turn to help defend — the only way to use it
        is reactively, the turn the attacker swings, during declare-blockers.

        Math (holds across the randomized box below):
          * Block + pump: Hero 2/2 -> 5/5 kills the attacker and survives -> agent races
            the now-empty opponent down and wins.
          * Block, no pump: Hero dies, agent has no clock/blocker -> loses.
          * Don't block (race): the attacker's clock is strictly faster -> agent dies first.
          * Pump offensively on its own turn: agent dies to the attacker before lethal.
        So win <=> trick cast in the CTAB window. Randomized per episode seed for a
        learnable distribution rather than one memorizable board. Train with
        --scenario trick_gate --fixed-opponent aggro (self-play is meaningless here).
        """
        rng = random.Random(self._seed)
        n_mountains = rng.choice([2, 3])
        if variant == "multi":
            # Two attackers: a 4/4 that must be blocked-and-pumped + a 2/2. agent_life in
            # {3,4} so taking the 4/4 (block the wrong creature) is LETHAL but taking the
            # 2/2 is survivable -> forces blocking the 4/4. opp_life=2 so once the agent
            # stabilizes it wins next turn (the puzzle isolates the block-target+pump
            # decision; the race after is trivial). 4/4 fixed so pumped 5/5 kills+survives.
            # Verified: block-4/4+pump = WIN; block-2/2 (any) or no-pump = LOSE.
            agent_life = rng.choice([3, 4])
            opp_life = 2
            ogre_power, ogre_tough = 4, 4
        elif variant == "mixed":
            # 4/4 + 3/3 attackers; agent holds Bolt + Combat Trick. Must Bolt the 3/3
            # (3 dmg kills it, not the 4/4) AND pump-block the 4/4. agent_life=3 so any
            # unanswered attacker is lethal -> must remove the Brute AND block the Ogre.
            # opp_life=6 so Bolt-to-FACE (3 dmg) is NOT a lethal shortcut that bypasses
            # the targeting decision; after killing both attackers the agent races the
            # empty opponent down with its 2/2 (no lingering threat -> always closes).
            agent_life = 3
            opp_life = 6
            ogre_power, ogre_tough = 4, 4
        else:
            agent_life = rng.choice([5, 6])
            opp_life = rng.choice([5, 6, 7])
            ogre_power = rng.choice([3, 4])
            ogre_tough = rng.choice([3, 4])

        agent, opponent = self.game.players[0], self.game.players[1]

        # Opponent (attacker) starts so the agent must defend on turn 1.
        self.game.phase_handler.reset(opponent.player_id)
        self.game._active_player_id = opponent.player_id  # pylint: disable=protected-access
        self.game._priority_player_id = opponent.player_id  # pylint: disable=protected-access
        self.game._set_priority(opponent.player_id)  # pylint: disable=protected-access
        self.game._priority_passes = 0  # pylint: disable=protected-access
        self.game._land_plays_remaining = self.game.rules.lands_per_turn  # pylint: disable=protected-access
        self.game._untap_completed = False  # pylint: disable=protected-access

        agent.life = agent_life
        opponent.life = opp_life
        for player in (agent, opponent):
            player.mana_pool.clear()
            for zone_name in (ZoneType.BATTLEFIELD, ZoneType.HAND):
                zone = player.zone(zone_name)
                for card in list(zone):
                    zone.remove(card)

        def place(player: Player, card: Card) -> None:
            card.controller_id = player.player_id
            card.summoning_sick = False
            card.tapped = False
            player.zone(ZoneType.BATTLEFIELD).add(card)

        # Agent board: one 2/2 blocker (Hero) + untapped Mountains for the trick's R.
        place(agent, Card(card_id=50_001, owner_id=agent.player_id, name="Hero",
                          mana_cost="1R", types=("Creature",), power=2, toughness=2))
        for i in range(n_mountains):
            place(agent, Card(card_id=50_010 + i, owner_id=agent.player_id, name="Mountain",
                              types=("Land",), mana_production="R"))
        # Agent hand: the Combat Trick (always) + a Lightning Bolt in the mixed variant.
        hand = agent.zone(ZoneType.HAND)
        hand.add(Card(card_id=50_100, owner_id=agent.player_id, name="Combat Trick",
                      mana_cost="R", types=("Instant",), target_types=("Creature",)))
        if variant == "mixed":
            hand.add(Card(card_id=50_101, owner_id=agent.player_id, name="Lightning Bolt",
                          mana_cost="R", types=("Instant",), target_types=("Player", "Creature")))

        # Opponent board: the beater that must be killed by the pump to survive.
        place(opponent, Card(card_id=60_001, owner_id=opponent.player_id, name="Ogre",
                             mana_cost="2R", types=("Creature",), power=ogre_power, toughness=ogre_tough))
        if variant == "multi":
            # A second, smaller attacker the agent must NOT waste its only block on.
            place(opponent, Card(card_id=60_002, owner_id=opponent.player_id, name="Goblin",
                                 mana_cost="R", types=("Creature",), power=2, toughness=2))
        elif variant == "mixed":
            # A 3/3 the agent must Bolt (Bolt's 3 dmg kills it but not the 4/4 Ogre).
            place(opponent, Card(card_id=60_003, owner_id=opponent.player_id, name="Brute",
                                 mana_cost="2R", types=("Creature",), power=3, toughness=3))
        # Opponent hand stays empty so AggroBot just attacks with its creatures each turn.

        self.game.state_based_actions.check()
        while self.game.phase_handler.current_phase != PhaseType.MAIN_PRECOMBAT:
            self.game.advance_phase()
        self.game.state_based_actions.check()
        # No seat alternation — the puzzle requires the opponent to be the attacker.
        self._starting_player_index = 1

    def _configure_race_read(self, multi_flavor: bool = False) -> None:
        """Stage-2 "who's the beatdown" scenario. Each reset samples (50/50) a face-correct
        or creature-correct race board from the oracle-balanced cell set and configures it:
        agent (players[0]) on its main with one clock creature + a damage instant; opponent
        (players[1], AggroBot) with two clock creatures. Only the role-correct target wins,
        so a fixed heuristic caps at ~50% and only a board-state read exceeds it.

        multi_flavor=True (scenario "race_read_mf") additionally randomizes the card
        IDENTITIES each episode across TRAIN_DAMAGE_FLAVORS (red/green/blue) — same effect,
        different names/colors — so the agent must read the effect vector, not memorize
        cards. See docs/INTUITION_FRAMEWORK.md. Train with --fixed-opponent aggro."""
        from forge2p.rl import intuition  # lazy import (avoids any import-time coupling)
        rng = random.Random(self._seed)
        # Multi-flavor uses TIMING-AWARE cell labels so the 50/50 split is true-face vs
        # true-control (immediate-cast labels over-count face cells -> too little pressure
        # to learn the role switch; see INTUITION_FRAMEWORK).
        # _race_abs_b_min is the difficulty floor a |B| curriculum anneals (see trainer); 1 = full set.
        abs_b_min = getattr(self, "_race_abs_b_min", 1)
        board = intuition.sample_race_board(rng, timing_aware=multi_flavor, abs_b_min=abs_b_min)
        flavor = None
        if multi_flavor:
            key = rng.choice(intuition.TRAIN_DAMAGE_FLAVORS)
            flavor = intuition.DAMAGE_FLAVORS[key]
            board["flavor"] = key
        intuition.configure_race_board(self, board["La"], board["Lo"], board["Ca"],
                                       board["opp_powers"], flavor=flavor)
        self._race_board = board  # exposed for eval/labeling
        # configure_race_board already advanced to the agent's MAIN_PRECOMBAT with priority.
        self._starting_player_index = 0

    def _configure_save_removal(self) -> None:
        """Forced 'save your creature from removal' puzzle. The opponent has already cast a
        Lightning Bolt at the agent's only threat (it is ON THE STACK) and the agent has
        priority to respond. The unique winning line is to respond with the Combat Trick so
        the creature survives the 3 damage, then swing for lethal:

          * Respond (pump): Hero -> 6/6, survives Bolt, +3/+3 wears off EOT, next turn the
            3/3 Hero attacks for lethal (opp at 3) -> WIN.
          * Pass: Bolt resolves, the 3-toughness Hero dies, the agent has no clock and draws
            only lands -> the opponent's small clock kills it -> LOSE.

        This isolates the STACK-RESPONSE-to-removal skill (distinct from the combat-block
        pump that trick_gate teaches): the agent must read 'opponent damage spell aimed at my
        creature' off the stack-top observation block and respond. players[0]=agent,
        players[1]=AggroBot. Train with --fixed-opponent aggro (self-play is meaningless)."""
        rng = random.Random(self._seed)
        agent_life = rng.choice([5, 6, 7])
        clock_power = rng.choice([2, 3])
        n_mountains = rng.choice([2, 3])
        agent, opponent = self.game.players[0], self.game.players[1]

        # Opponent is the active player (it is casting at instant speed on its own turn).
        self.game.phase_handler.reset(opponent.player_id)
        self.game._active_player_id = opponent.player_id  # pylint: disable=protected-access
        self.game._set_priority(opponent.player_id)  # pylint: disable=protected-access
        self.game._priority_passes = 0  # pylint: disable=protected-access
        self.game._land_plays_remaining = self.game.rules.lands_per_turn  # pylint: disable=protected-access
        self.game._untap_completed = False  # pylint: disable=protected-access

        agent.life = agent_life
        opponent.life = 3
        for player in (agent, opponent):
            player.mana_pool.clear()
            for zone_name in (ZoneType.BATTLEFIELD, ZoneType.HAND):
                zone = player.zone(zone_name)
                for card in list(zone):
                    zone.remove(card)

        def place(player: Player, card: Card) -> None:
            card.controller_id = player.player_id
            card.summoning_sick = False
            card.tapped = False
            player.zone(ZoneType.BATTLEFIELD).add(card)

        # Agent: a 3/3 threat (the only win condition) + untapped Mountains for the trick's R.
        hero = Card(card_id=70_001, owner_id=agent.player_id, name="Hero",
                    mana_cost="1R", types=("Creature",), power=3, toughness=3)
        place(agent, hero)
        for i in range(n_mountains):
            place(agent, Card(card_id=70_010 + i, owner_id=agent.player_id, name="Mountain",
                              types=("Land",), mana_production="R"))
        agent.zone(ZoneType.HAND).add(Card(card_id=70_100, owner_id=agent.player_id,
                                           name="Combat Trick", mana_cost="R",
                                           types=("Instant",), target_types=("Creature",)))
        # Opponent: a small clock (lethal only if the Hero is gone) + a Mountain to pay for Bolt.
        place(opponent, Card(card_id=80_001, owner_id=opponent.player_id, name="Goblin",
                             mana_cost="1R", types=("Creature",), power=clock_power, toughness=2))
        place(opponent, Card(card_id=80_010, owner_id=opponent.player_id, name="Mountain",
                             types=("Land",), mana_production="R"))
        bolt = Card(card_id=80_100, owner_id=opponent.player_id, name="Lightning Bolt",
                    mana_cost="R", types=("Instant",), target_types=("Player", "Creature"))
        opponent.zone(ZoneType.HAND).add(bolt)

        self.game.state_based_actions.check()
        while self.game.phase_handler.current_phase != PhaseType.MAIN_PRECOMBAT:
            self.game.advance_phase()
        self.game.state_based_actions.check()

        # Opponent casts the Bolt at the Hero -> it sits on the stack; then it passes priority
        # so the AGENT holds priority with the Bolt pending (the response window).
        self.game._set_priority(opponent.player_id)  # pylint: disable=protected-access
        self.game._priority_passes = 0  # pylint: disable=protected-access
        self.game.action.cast_spell(bolt, opponent, hero)
        self.game.pass_priority()  # opponent passes -> agent now has priority, Bolt on stack
        self._starting_player_index = 0

    @staticmethod
    def _card_signature(card: Card) -> CARD_SIGNATURE:
        return (
            card.mana_cost,
            card.types,
            card.subtypes,
            card.power,
            card.toughness,
            card.mana_production,
            card.target_types,
        )

    def _mirror_library_order(self) -> None:
        if len(self.game.players) < 2:
            return
        reference_library = self.game.players[0].zone(ZoneType.LIBRARY)
        reference_cards = list(reference_library.cards)
        for player in self.game.players[1:]:
            library = player.zone(ZoneType.LIBRARY)
            # Align each opponent library to the reference ordering so both players draw the same sequence.
            buckets: Dict[CARD_SIGNATURE, List[Card]] = {}
            for card in list(library.cards):
                key = self._card_signature(card)
                buckets.setdefault(key, []).append(card)
            for candidates in buckets.values():
                candidates.sort(key=lambda c: c.card_id)
            new_order: List[Card] = []
            for ref_card in reference_cards:
                key = self._card_signature(ref_card)
                candidates = buckets.get(key)
                if candidates:
                    new_order.append(candidates.pop(0))
            for remaining in buckets.values():
                new_order.extend(remaining)
            library.cards[:] = new_order
            for card in library.cards:
                card.zone = library


def extract_features(observation: dict, game: Optional[Game] = None) -> Tensor:
    return _active_encoder()(observation, game)


def compute_epsilon(cfg: SelfPlayConfig, episode_index: int) -> float:
    """Linearly decay epsilon from cfg.epsilon_start to cfg.epsilon over training."""
    start = getattr(cfg, "epsilon_start", cfg.epsilon)
    final = cfg.epsilon
    if episode_index <= 1 or start == final:
        return start
    decay_span = cfg.epsilon_decay_episodes or cfg.episodes
    if decay_span <= 0:
        return final
    progress = min(1.0, max(0, episode_index - 1) / float(decay_span))
    return start + (final - start) * progress


class SimpleSelfPlayPolicy(nn.Module):
    """A simple policy network for the sequential environment."""

    def __init__(self, encoder: Optional[SequentialObservationEncoder] = None, hidden: int = 64) -> None:
        super().__init__()
        self.encoder = encoder if encoder is not None else _build_observation_encoder()
        _set_active_encoder(self.encoder)
        
        self.global_dim = self.encoder.global_dim
        self.card_dim = self.encoder.card_dim
        
        # Context processing
        self.context_net = nn.Sequential(
            nn.Linear(self.global_dim, hidden),
            nn.ReLU(),
            nn.Linear(hidden, hidden)
        )
        
        # Slot processing
        # We combine context (hidden) + card embedding (card_dim) -> logit
        self.slot_net = nn.Sequential(
            nn.Linear(hidden + self.card_dim, hidden),
            nn.ReLU(),
            nn.Linear(hidden, 1)
        )

    def reset_cache(self) -> None:
        if hasattr(self.encoder, "clear_cache"):
            self.encoder.clear_cache()

    def state_dict(self, destination=None, prefix: str = "", keep_vars: bool = False):  # type: ignore[override]
        state = super().state_dict(destination=destination, prefix=prefix, keep_vars=keep_vars)
        key = f"{prefix}encoder_vocab_state" if prefix else "encoder_vocab_state"
        state[key] = self.encoder.vocab.state_dict()
        return state

    def load_state_dict(self, state_dict, strict: bool = True):  # type: ignore[override]
        vocab_key = None
        for key in list(state_dict.keys()):
            if key.endswith("encoder_vocab_state"):
                vocab_key = key
                break
        vocab_state = None
        if vocab_key is not None:
            vocab_state = state_dict.pop(vocab_key)
        result = super().load_state_dict(state_dict, strict=strict)
        if vocab_state is not None:
            self.encoder.vocab.load_state_dict(vocab_state)
        return result

    def encode_observation(self, observation: dict, game: Optional[Game]) -> Tensor:
        features = self.encoder(observation, game)
        return features.to(self.context_net[0].weight.device)

    def forward(self, obs: Tensor) -> Tensor:
        # obs is flat: [Global (G)] [Slot 0 (C)] ... [Slot N (C)]
        batch_size = obs.shape[0] if obs.dim() > 1 else 1
        if obs.dim() == 1:
            obs = obs.unsqueeze(0)
            
        global_features = obs[:, :self.global_dim]
        slot_features = obs[:, self.global_dim:]
        
        # Reshape slots to (Batch, NumSlots, CardDim)
        num_slots = self.encoder.total_slots
        slot_features = slot_features.view(batch_size, num_slots, self.card_dim)
        
        # Process Context
        context = self.context_net(global_features) # (Batch, Hidden)
        context_expanded = context.unsqueeze(1).expand(-1, num_slots, -1) # (Batch, Slots, Hidden)
        
        # Combine
        combined = torch.cat([context_expanded, slot_features], dim=-1) # (Batch, Slots, Hidden + CardDim)
        
        # Score
        logits = self.slot_net(combined).squeeze(-1) # (Batch, Slots)
        
        if batch_size == 1:
            return logits.squeeze(0)
        return logits

    def select_action(
        self,
        observation: dict,
        action_mask: Sequence[bool],
        game: Optional[Game],
        deterministic: bool = False,
    ) -> Tuple[int, Tensor]:
        obs = self.encode_observation(observation, game)
        logits = self.forward(obs)
        
        # Apply Mask
        mask = torch.tensor(action_mask, device=logits.device, dtype=torch.bool)
        logits = logits.masked_fill(~mask, -1e8)
        
        if deterministic:
            idx = torch.argmax(logits)
            log_probs = torch.log_softmax(logits, dim=0)
            log_prob = log_probs[idx]
        else:
            probs = torch.softmax(logits, dim=0)
            distribution = Categorical(probs)
            idx = distribution.sample()
            log_prob = distribution.log_prob(idx)
            
        return int(idx.item()), log_prob


def _load_policy_state(
    path: str,
    policy: SimpleSelfPlayPolicy,
    optimizer: Optional[torch.optim.Optimizer] = None,
) -> int:
    state = torch.load(path, map_location=DEVICE)
    if isinstance(state, dict) and "policy_state" in state:
        policy.load_state_dict(state["policy_state"])
        if optimizer is not None and "optimizer_state" in state:
            optimizer.load_state_dict(state["optimizer_state"])
        _set_active_encoder(policy.encoder)
        return int(state.get("episode", 0))
    policy.load_state_dict(state)
    _set_active_encoder(policy.encoder)
    return 0


def run_episode(env: SelfPlayEnv, policy: SimpleSelfPlayPolicy) -> Tuple[List[Tensor], List[int]]:
    observation, info = env.reset()
    policy.reset_cache()
    log_probs: List[Tensor] = []
    actors: List[int] = []
    done = False
    while not done:
        action_mask = info["action_mask"]
        action, log_prob = policy.select_action(observation, action_mask, env.game)
        acting_player = env.game.priority_player.player_id
        observation, reward, terminated, truncated, info = env.step(action)
        log_probs.append(log_prob)
        actors.append(acting_player)
        done = terminated or truncated
        if done:
            break
    return log_probs, actors


def evaluate_head_to_head(
    policy_new: SimpleSelfPlayPolicy,
    policy_old: SimpleSelfPlayPolicy,
    episodes: int,
    seed: int,
    mirror_draws: bool = False,
) -> float:
    if episodes <= 0:
        return 0.0
    env = SelfPlayEnv(seed=seed, mirror_draws=mirror_draws)
    new_player_id = env.game.players[0].player_id
    wins = 0
    for episode in range(episodes):
        episode_seed = seed + episode
        random.seed(episode_seed)
        torch.manual_seed(episode_seed)
        observation, info = env.reset(seed=episode_seed)
        policy_new.reset_cache()
        policy_old.reset_cache()
        done = False
        while not done:
            acting_player = env.game.priority_player.player_id
            policy = policy_new if acting_player == new_player_id else policy_old
            action_mask = info["action_mask"]
            with torch.no_grad():
                action, _ = policy.select_action(observation, action_mask, env.game)
            observation, reward, terminated, truncated, info = env.step(action)
            done = terminated or truncated
        if env.game.winner == new_player_id:
            wins += 1
    env.close()
    return wins / episodes


def reinforce_update(log_probs: List[Tensor], actors: List[int], winner: int, optimizer: torch.optim.Optimizer) -> float:
    if not log_probs:
        return 0.0
    loss = torch.tensor(0.0, device=DEVICE)
    for log_prob, player_id in zip(log_probs, actors):
        outcome = 1.0 if player_id == winner else -1.0
        loss = loss - log_prob * outcome
    optimizer.zero_grad()
    loss.backward()
    optimizer.step()
    return loss.detach().cpu().item()


def train_self_play(config: SelfPlayConfig | None = None) -> None:
    cfg = config or SelfPlayConfig()
    env_seed = cfg.env_seed if cfg.env_seed is not None else cfg.seed
    env = SelfPlayEnv(seed=env_seed, mirror_draws=cfg.mirror_draws)
    obs_sample, _ = env.reset()
    encoder = _build_observation_encoder(cfg.cache_zone_embeddings)
    policy = SimpleSelfPlayPolicy(encoder=encoder).to(DEVICE)
    optimizer = torch.optim.Adam(policy.parameters(), lr=cfg.learning_rate)

    start_episode = 0
    previous_checkpoint_path: str | None = None
    if cfg.resume_from:
        resume_path = cfg.resume_from
        if not os.path.exists(resume_path):
            raise FileNotFoundError(f"Checkpoint {resume_path} does not exist")
        start_episode = _load_policy_state(resume_path, policy, optimizer)
        previous_checkpoint_path = resume_path
        print(f"Resuming from {resume_path} (episode {start_episode})")

    if start_episode >= cfg.episodes:
        print("Resume episode meets or exceeds configured total episodes; no training performed.")
        checkpoint = {
            "episode": start_episode,
            "policy_state": policy.state_dict(),
            "optimizer_state": optimizer.state_dict(),
            "config": asdict(cfg),
        }
        torch.save(checkpoint, "self_play_policy.pt")
        env.close()
        return

    win_rates: List[float] = []
    checkpoint_interval = max(1, cfg.checkpoint_interval)
    
    start_time = time.time()
    total_episodes_to_run = cfg.episodes - start_episode

    for episode in range(start_episode + 1, cfg.episodes + 1):
        log_probs, actors = run_episode(env, policy)
        winner = env.game.winner or env.game.priority_player.player_id
        loss_value = reinforce_update(log_probs, actors, winner, optimizer)
        win = 1.0 if winner == env.game.players[0].player_id else 0.0
        win_rates.append(win)

        # Progress Bar Logic
        elapsed = time.time() - start_time
        episodes_done = episode - start_episode
        avg_time = elapsed / episodes_done
        remaining = (cfg.episodes - episode) * avg_time
        
        def format_time(s):
            m, s = divmod(int(s), 60)
            h, m = divmod(m, 60)
            return f"{h:02d}:{m:02d}:{s:02d}"

        progress = episodes_done / total_episodes_to_run
        bar_length = 30
        filled_length = int(bar_length * progress)
        bar = '█' * filled_length + '-' * (bar_length - filled_length)
        
        status_str = f"\rEpisode {episode}/{cfg.episodes} [{bar}] {progress:.1%} | Elapsed: {format_time(elapsed)} | Avg: {avg_time:.2f}s/ep | ETA: {format_time(remaining)}"
        sys.stdout.write(status_str)
        sys.stdout.flush()

        if episode % 50 == 0:
            avg_win = sum(win_rates[-50:]) / 50.0
            # Clear line and print log
            sys.stdout.write("\r" + " " * len(status_str) + "\r")
            print(f"Episode {episode:04d} | Loss {loss_value:.3f} | Recent win% {avg_win:.2%}")
            # Reprint progress bar will happen in next iteration or I can force it here if I want, 
            # but next iteration is fine.

        if episode % checkpoint_interval == 0 or episode == cfg.episodes:
            checkpoint_path = f"self_play_policy_ep{episode:04d}.pt"
            checkpoint_payload = {
                "episode": episode,
                "policy_state": policy.state_dict(),
                "optimizer_state": optimizer.state_dict(),
                "config": asdict(cfg),
            }
            torch.save(checkpoint_payload, checkpoint_path)
            
            sys.stdout.write("\r" + " " * len(status_str) + "\r")
            print(f"Checkpoint saved to {checkpoint_path}")
            
            if previous_checkpoint_path is not None and cfg.evaluation_games > 0:
                py_state = random.getstate()
                torch_state = torch.get_rng_state()
                cuda_states = torch.cuda.get_rng_state_all() if torch.cuda.is_available() else None

                current_eval = SimpleSelfPlayPolicy(
                    encoder=_build_observation_encoder(cfg.cache_zone_embeddings),
                ).to(DEVICE)
                _load_policy_state(checkpoint_path, current_eval)
                current_eval.eval()
                previous_eval = SimpleSelfPlayPolicy(
                    encoder=_build_observation_encoder(cfg.cache_zone_embeddings),
                ).to(DEVICE)
                _load_policy_state(previous_checkpoint_path, previous_eval)
                previous_eval.eval()
                eval_seed = cfg.seed + episode * 13
                head_to_head = evaluate_head_to_head(
                    current_eval,
                    previous_eval,
                    cfg.evaluation_games,
                    seed=eval_seed,
                    mirror_draws=cfg.mirror_draws,
                )
                print(
                    " "
                    f"Head-to-head win rate vs previous checkpoint over {cfg.evaluation_games} games: {head_to_head:.2%}"
                )

                random.setstate(py_state)
                torch.set_rng_state(torch_state)
                if cuda_states is not None:
                    torch.cuda.set_rng_state_all(cuda_states)
            previous_checkpoint_path = checkpoint_path
    final_payload = {
        "episode": cfg.episodes,
        "policy_state": policy.state_dict(),
        "optimizer_state": optimizer.state_dict(),
        "config": asdict(cfg),
    }
    torch.save(final_payload, "self_play_policy.pt")
    print("Training complete. Policy parameters saved to self_play_policy.pt")
    env.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Train the Forge 2P self-play policy.")
    parser.add_argument("--episodes", type=int, default=SelfPlayConfig.episodes, help="Total episodes to train.")
    parser.add_argument(
        "--learning-rate", type=float, default=SelfPlayConfig.learning_rate, help="Optimizer learning rate."
    )
    parser.add_argument("--seed", type=int, default=SelfPlayConfig.seed, help="Base random seed.")
    parser.add_argument(
        "--env-seed",
        type=int,
        default=None,
        help="Seed used to build the deterministic self-play scenario (defaults to --seed).",
    )
    parser.add_argument(
        "--checkpoint-interval",
        type=int,
        default=SelfPlayConfig.checkpoint_interval,
        help="Episodes between checkpoint saves.",
    )
    parser.add_argument(
        "--evaluation-games",
        type=int,
        default=SelfPlayConfig.evaluation_games,
        help="Number of games for checkpoint head-to-head evaluation.",
    )
    parser.add_argument(
        "--resume-from",
        type=str,
        default=None,
        help="Path to a checkpoint to resume from.",
    )
    parser.add_argument(
        "--cache-zone-embeddings",
        action="store_true",
        help="Cache per-zone card tensors to avoid recomputing unchanged embeddings each step.",
    )
    parser.add_argument(
        "--epsilon",
        type=float,
        default=SelfPlayConfig.epsilon,
        help="Minimum exploration rate after decay for epsilon-greedy action selection during training.",
    )
    parser.add_argument(
        "--epsilon-start",
        type=float,
        default=SelfPlayConfig.epsilon_start,
        help="Initial epsilon value before decay.",
    )
    parser.add_argument(
        "--epsilon-decay-episodes",
        type=int,
        default=SelfPlayConfig.epsilon_decay_episodes,
        help="Episodes over which epsilon decays linearly (defaults to total episodes).",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=SelfPlayConfig.batch_size,
        help="Number of episodes to accumulate before each policy update.",
    )
    parser.add_argument(
        "--randomize-env",
        action="store_true",
        help="Shuffle the self-play environment and alternate starting player every episode.",
    )
    parser.add_argument(
        "--mirror-draws",
        action="store_true",
        help="Force both libraries to share the same shuffled order so mirrored draws occur for all seeds.",
    )
    args = parser.parse_args()

    config = SelfPlayConfig(
        episodes=args.episodes,
        learning_rate=args.learning_rate,
        seed=args.seed,
        env_seed=args.env_seed,
        checkpoint_interval=args.checkpoint_interval,
        evaluation_games=args.evaluation_games,
        resume_from=args.resume_from,
        cache_zone_embeddings=args.cache_zone_embeddings,
        epsilon=args.epsilon,
        epsilon_start=args.epsilon_start,
        epsilon_decay_episodes=args.epsilon_decay_episodes,
        batch_size=args.batch_size,
        randomize_env=args.randomize_env,
        mirror_draws=args.mirror_draws,
    )
    train_self_play(config)


if __name__ == "__main__":
    main()
