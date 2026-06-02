"""State Reconstructor: convert ReplayGame turns into training samples.

Walks through a ReplayGame's turns and reconstructs the game state at the
start of each user turn as a TurnState snapshot, paired with the ground-truth
TurnActions the human player took.

Usage:
    game = next(parse_games(csv_path, mapper))
    samples = reconstruct_turns(game, factory)
    for s in samples:
        print(f"Turn {s.state.turn_number}: hand={[c.name for c in s.state.hand]}")
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional

from ..card import Card
from .card_factory import ReplayCardFactory
from .replay_parser import ReplayGame, ReplayTurn


@dataclass
class TurnState:
    """Reconstructed game state at the START of a user's turn."""

    turn_number: int
    user_life: int
    opp_life: int
    hand: List[Card] = field(default_factory=list)
    board_lands: List[Card] = field(default_factory=list)
    board_creatures: List[Card] = field(default_factory=list)
    board_non_creatures: List[Card] = field(default_factory=list)
    opp_creatures: List[Card] = field(default_factory=list)
    opp_lands_count: int = 0
    opp_hand_count: int = 0
    on_play: bool = False
    mana_available: int = 0  # estimated from land count


@dataclass
class TurnActions:
    """Ground truth: what the human player did this turn."""

    land_played: Optional[str] = None  # card name or None
    spells_cast: List[str] = field(default_factory=list)  # card names in cast order
    creatures_attacked: List[str] = field(default_factory=list)  # card names
    creatures_blocking: List[str] = field(default_factory=list)  # card names
    creatures_blocked: List[str] = field(default_factory=list)  # attackers that were blocked
    creatures_unblocked: List[str] = field(default_factory=list)  # attackers that got through
    ability_ids_activated: List[int] = field(default_factory=list)  # raw ability IDs used
    cards_discarded: List[str] = field(default_factory=list)  # cards discarded (cleanup/effects)
    oppo_creatures_killed: List[str] = field(default_factory=list)  # opp creatures we killed
    user_creatures_killed: List[str] = field(default_factory=list)  # our creatures that died
    mana_spent: float = 0.0  # total mana spent


@dataclass
class TurnSample:
    """One training sample = state + actions + outcome."""

    state: TurnState
    actions: TurnActions
    game_won: bool  # final outcome for reward shaping


def _names_to_cards(names: List[str], factory: ReplayCardFactory, owner_id: int = 0) -> List[Card]:
    """Convert a list of card names to Card objects."""
    return [factory.create_card(name, owner_id=owner_id) for name in names]


def _extract_actions(turn: ReplayTurn) -> TurnActions:
    """Extract the actions taken during a user turn."""
    land_played = turn.lands_played[0] if turn.lands_played else None

    spells_cast = turn.creatures_cast + turn.non_creatures_cast + turn.instants_sorceries_cast

    oppo_killed = list(turn.oppo_creatures_killed_combat) + list(turn.oppo_creatures_killed_non_combat)
    user_killed = list(turn.user_creatures_killed_combat) + list(turn.user_creatures_killed_non_combat)

    return TurnActions(
        land_played=land_played,
        spells_cast=spells_cast,
        creatures_attacked=list(turn.creatures_attacked),
        creatures_blocking=list(turn.creatures_blocking),
        creatures_blocked=list(turn.creatures_blocked),
        creatures_unblocked=list(turn.creatures_unblocked),
        ability_ids_activated=list(turn.user_ability_ids),
        cards_discarded=list(turn.cards_discarded),
        oppo_creatures_killed=oppo_killed,
        user_creatures_killed=user_killed,
        mana_spent=turn.user_mana_spent,
    )


def reconstruct_turns(
    game: ReplayGame, factory: ReplayCardFactory
) -> List[TurnSample]:
    """Extract all user-turn samples from a game.

    For each user turn, reconstructs the game state at the START of that turn
    using the previous turn's end-of-turn snapshot, then pairs it with the
    actions taken during that turn.

    For turn 1, the state is initialized from the opening hand.
    """
    samples: List[TurnSample] = []

    # Track the most recent end-of-turn state (from either player's turn)
    prev_user_hand: List[str] = list(game.opening_hand)
    prev_user_lands: List[str] = []
    prev_user_creatures: List[str] = []
    prev_user_non_creatures: List[str] = []
    prev_opp_creatures: List[str] = []
    prev_opp_lands: List[str] = []
    prev_opp_hand_count: int = 7
    prev_user_life: int = 20
    prev_opp_life: int = 20

    for turn in game.turns:
        if turn.is_user_turn:
            # Build state from the PREVIOUS turn's end-of-turn snapshot
            state = TurnState(
                turn_number=turn.turn_number,
                user_life=prev_user_life,
                opp_life=prev_opp_life,
                hand=_names_to_cards(prev_user_hand, factory, owner_id=0),
                board_lands=_names_to_cards(prev_user_lands, factory, owner_id=0),
                board_creatures=_names_to_cards(prev_user_creatures, factory, owner_id=0),
                board_non_creatures=_names_to_cards(prev_user_non_creatures, factory, owner_id=0),
                opp_creatures=_names_to_cards(prev_opp_creatures, factory, owner_id=1),
                opp_lands_count=len(prev_opp_lands),
                opp_hand_count=prev_opp_hand_count,
                on_play=game.on_play,
                mana_available=len(prev_user_lands),
            )

            actions = _extract_actions(turn)
            samples.append(TurnSample(state=state, actions=actions, game_won=game.won))

        # Update tracked state from this turn's end-of-turn data
        if turn.eot_user_hand:
            prev_user_hand = list(turn.eot_user_hand)
        elif turn.eot_user_hand_count == 0:
            prev_user_hand = []

        if turn.eot_user_lands:
            prev_user_lands = list(turn.eot_user_lands)
        if turn.eot_user_creatures:
            prev_user_creatures = list(turn.eot_user_creatures)
        elif not turn.eot_user_creatures:
            # Empty list means no creatures
            prev_user_creatures = []
        if turn.eot_user_non_creatures:
            prev_user_non_creatures = list(turn.eot_user_non_creatures)
        elif not turn.eot_user_non_creatures:
            prev_user_non_creatures = []
        if turn.eot_oppo_creatures:
            prev_opp_creatures = list(turn.eot_oppo_creatures)
        elif not turn.eot_oppo_creatures:
            prev_opp_creatures = []
        if turn.eot_oppo_lands:
            prev_opp_lands = list(turn.eot_oppo_lands)
        elif not turn.eot_oppo_lands:
            prev_opp_lands = []

        prev_opp_hand_count = turn.eot_oppo_hand_count
        prev_user_life = turn.eot_user_life
        prev_opp_life = turn.eot_oppo_life

    return samples
