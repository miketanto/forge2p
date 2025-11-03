"""Game action helper methods."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from .card import Card
from .events import Event, EventType
from .player import Player
from .replacement import ReplacementHandler
from .trigger import TriggerHandler
from .zone import MagicStack, Zone, ZoneType


@dataclass
class GameAction:
    """Encapsulates commonly invoked state mutations."""

    stack: MagicStack
    replacement_handler: ReplacementHandler
    trigger_handler: TriggerHandler

    def change_zone(self, card: Card, destination: Zone, *, cause: Optional[str] = None) -> Card:
        previous_zone = card.zone
        card.move_to(destination)
        event = Event(
            EventType.CARD_MOVED,
            {
                "card_id": card.card_id,
                "from": previous_zone.zone_type.name if previous_zone else None,
                "to": destination.zone_type.name,
                "cause": cause,
            },
        )
        final_event = self.replacement_handler.apply(event)
        self.trigger_handler.dispatch(final_event)
        return card

    def draw_cards(self, player: Player, count: int = 1) -> list[Card]:
        drawn = player.draw(count)
        for card in drawn:
            self.trigger_handler.dispatch(
                Event(
                    EventType.CARD_MOVED,
                    {
                        "card_id": card.card_id,
                        "from": ZoneType.LIBRARY.name,
                        "to": ZoneType.HAND.name,
                        "cause": "draw",
                    },
                )
            )
        return drawn

    def cast_spell(self, card: Card, controller: Player) -> None:
        card.controller_id = controller.player_id
        self.stack.push(card)
        self.trigger_handler.dispatch(
            Event(EventType.CARD_CAST, {"card_id": card.card_id, "controller": controller.player_id})
        )

    def resolve_top_of_stack(self) -> Optional[Card]:
        if len(self.stack) == 0:
            return None
        return self.stack.pop()
