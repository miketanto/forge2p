"""State-based action checks for the simplified engine."""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, TYPE_CHECKING

from .card import Card
from .zone import ZoneType

if TYPE_CHECKING:  # pragma: no cover - circular typing helper
    from .game import Game


@dataclass
class StateBasedActions:
    """Applies state-based actions similar to MTG rules."""

    game: "Game"

    def check(self) -> None:
        self._annihilate_counters()
        self._handle_lethal_creatures()
        self._handle_token_cleanup()
        self._handle_player_state()

    def _annihilate_counters(self) -> None:
        """Rule 704.5r: remove matching pairs of +1/+1 and -1/-1 counters."""
        for player in self.game.players:
            battlefield = player.zone(ZoneType.BATTLEFIELD)
            for permanent in battlefield:
                p1p1 = permanent.counters.get("P1P1", 0)
                m1m1 = permanent.counters.get("M1M1", 0)
                if p1p1 > 0 and m1m1 > 0:
                    remove = min(p1p1, m1m1)
                    permanent.remove_counters("P1P1", remove)
                    permanent.remove_counters("M1M1", remove)

    def _handle_lethal_creatures(self) -> None:
        to_graveyard: List[Card] = []
        for player in self.game.players:
            battlefield = player.zone(ZoneType.BATTLEFIELD)
            for permanent in list(battlefield):
                if permanent.is_creature() and permanent.effective_toughness <= 0:
                    # Zero toughness kills even indestructible creatures
                    to_graveyard.append(permanent)
                elif permanent.lethal_damage_received() and not permanent.has_keyword("INDESTRUCTIBLE"):
                    to_graveyard.append(permanent)
        for card in to_graveyard:
            owner = self.game.player(card.owner_id)
            graveyard = owner.zone(ZoneType.GRAVEYARD)
            card.reset_damage()
            self.game.action.change_zone(card, graveyard, cause="state-based-lethal")

    def _handle_token_cleanup(self) -> None:
        """Tokens in non-battlefield zones cease to exist (MTG rule 704.5d)."""
        for player in self.game.players:
            for zone_type in (ZoneType.HAND, ZoneType.GRAVEYARD, ZoneType.LIBRARY, ZoneType.EXILE):
                zone = player.zone(zone_type)
                tokens = [card for card in zone if card.is_token]
                for token in tokens:
                    zone.remove(token)

    def _handle_player_state(self) -> None:
        defeated = [player for player in self.game.players if player.life <= 0]
        if defeated:
            winner = [player for player in self.game.players if player.life > 0]
            if len(winner) == 1:
                self.game.finish(winner[0].player_id)
