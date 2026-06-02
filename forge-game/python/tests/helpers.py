"""Shared test helpers for the Forge2P Python port."""

from __future__ import annotations

from forge2p.card import Card
from forge2p.game import Game
from forge2p.phase import PhaseType
from forge2p.player import Player
from forge2p.rules import GameRules
from forge2p.zone import ZoneType


def build_player(pid: int, name: str) -> Player:
    player = Player(player_id=pid, name=name)
    player.ensure_zones()
    library = player.zone(ZoneType.LIBRARY)
    for idx in range(40):
        card = Card(card_id=pid * 100 + idx, name=f"Card {idx}", owner_id=pid, mana_cost="2")
        library.add(card)
    return player


def build_game() -> Game:
    game = Game(players=[build_player(1, "P1"), build_player(2, "P2")], rules=GameRules())
    game.start()
    return game


def advance_to_phase(game: Game, target: PhaseType) -> None:
    while game.phase_handler.current_phase != target:
        game.advance_phase()


def build_game_with_stack() -> Game:
    """Build a game with stack-based abilities enabled."""
    game = Game(players=[build_player(1, "P1"), build_player(2, "P2")], rules=GameRules())
    game.enable_stack_abilities()
    game.start()
    return game
