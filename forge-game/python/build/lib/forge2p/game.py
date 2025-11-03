"""Core game orchestration."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence
import random

from .action import GameAction
from .events import Event, EventType, PhaseChanged, TurnChanged
from .phase import PhaseHandler, PhaseType
from .player import Player
from .replacement import ReplacementHandler
from .rules import GameRules
from .static_effects import StaticEffects
from .trigger import TriggerHandler
from .zone import CostPaymentStack, MagicStack, ZoneType


@dataclass
class Game:
    """Minimal two-player game manager."""

    players: Sequence[Player]
    rules: GameRules = field(default_factory=GameRules)
    random_seed: Optional[int] = None

    def __post_init__(self) -> None:
        if len(self.players) != 2:
            raise ValueError("Minimal port currently supports exactly two players")

        self._rng = random.Random(self.random_seed)
        self._player_by_id: Dict[int, Player] = {p.player_id: p for p in self.players}
        for player in self.players:
            player.ensure_zones()
            player.life = self.rules.starting_life

        self.static_effects = StaticEffects()
        self.trigger_handler = TriggerHandler()
        self.replacement_handler = ReplacementHandler()
        self.stack = MagicStack()
        self.cost_payment_stack = CostPaymentStack()
        self.action = GameAction(self.stack, self.replacement_handler, self.trigger_handler)

        starting_player_id = self.players[0].player_id
        self.phase_handler = PhaseHandler(starting_player_id)
        self._active_player_id = starting_player_id
        self._started = False
        self._pending_events: List[Event] = []

    @property
    def active_player(self) -> Player:
        return self._player_by_id[self._active_player_id]

    def opponents(self, player_id: int) -> List[Player]:
        return [p for p in self.players if p.player_id != player_id]

    def player(self, player_id: int) -> Player:
        return self._player_by_id[player_id]

    def start(self) -> None:
        if self._started:
            return
        for player in self.players:
            self._shuffle_library(player)
            player.draw(self.rules.starting_hand_size)
        self._started = True
        self._queue_event(Event(EventType.GAME_STARTED, {"active_player": self._active_player_id}))
        self._drain_events()

    def _shuffle_library(self, player: Player) -> None:
        library_cards = list(player.zone(ZoneType.LIBRARY).cards)
        self._rng.shuffle(library_cards)
        player.zone(ZoneType.LIBRARY).cards[:] = library_cards

    def next_player_id(self, player_id: int) -> int:
        opponents = self.opponents(player_id)
        if not opponents:
            return player_id
        return opponents[0].player_id

    def advance_phase(self) -> PhaseType:
        next_player_id = self.next_player_id(self._active_player_id)
        previous_phase = self.phase_handler.current_phase
        previous_active = self._active_player_id
        phase_state = self.phase_handler.advance_phase(next_player_id)
        self._active_player_id = phase_state.active_player_id
        if previous_phase != phase_state.phase:
            self._queue_event(PhaseChanged(previous_phase.name, phase_state.phase.name))
        if previous_phase == PhaseType.CLEANUP:
            self._queue_event(TurnChanged(previous_active, self._active_player_id))
        self.static_effects.apply_all()
        self._drain_events()
        return phase_state.phase

    def pass_priority(self) -> None:
        self.active_player.reset_priority()
        opponent_id = self.next_player_id(self._active_player_id)
        self.player(opponent_id).grant_priority()

    def _queue_event(self, event: Event) -> None:
        replaced = self.replacement_handler.apply(event)
        self._pending_events.append(replaced)

    def _drain_events(self) -> None:
        while self._pending_events:
            event = self._pending_events.pop(0)
            self.trigger_handler.dispatch(event)

    def serialize(self) -> dict[str, object]:
        return {
            "active_player": self._active_player_id,
            "phase": self.phase_handler.current_phase.name,
            "turn": self.phase_handler.turn_number,
            "players": {
                player.player_id: {
                    "life": player.life,
                    "zones": {z.name: zone.serialize() for z, zone in player.zones.items()},
                }
                for player in self.players
            },
            "stack": self.stack.serialize(),
        }

    def legal_actions(self) -> List[str]:
        # Placeholder: real implementation must inspect rules and hand/spell abilities.
        actions: List[str] = []
        hand = self.active_player.zone(ZoneType.HAND)
        actions.extend(f"cast:{card.card_id}" for card in hand)
        actions.append("pass")
        return actions


@dataclass
class GameContext:
    """Simple wrapper bundling active game data for agents."""

    game: Game

    def observation(self) -> dict[str, object]:
        return self.game.serialize()
