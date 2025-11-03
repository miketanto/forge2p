"""Quick smoke test to demonstrate game bootstrapping."""

from .card import Card
from .game import Game
from .player import Player
from .rules import GameRules
from .zone import ZoneType


def build_player(player_id: int, name: str) -> Player:
    player = Player(player_id=player_id, name=name)
    player.ensure_zones()
    for idx in range(40):
        card = Card(card_id=player_id * 1000 + idx, name=f"Card {idx}", owner_id=player_id)
        player.zone(ZoneType.LIBRARY).add(card)
    return player


def simple_game() -> Game:
    alice = build_player(1, "Alice")
    bob = build_player(2, "Bob")
    game = Game(players=[alice, bob], rules=GameRules())
    game.start()
    return game


if __name__ == "__main__":  # pragma: no cover
    game = simple_game()
    print(game.serialize())
