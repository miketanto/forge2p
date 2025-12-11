import pytest
from forge.game.enums import ZoneType
from forge.game.card import Card
from forge.game.zone import Zone
from forge.game.player import Player
from forge.game.game import Game

def test_card_creation():
    card = Card(id=1, name="Test Card")
    assert card.id == 1
    assert card.name == "Test Card"

def test_zone_operations():
    zone = Zone(ZoneType.HAND)
    assert zone.type == ZoneType.HAND
    assert len(zone.cards) == 0

    card = Card(id=1, name="Test Card")
    zone.add_card(card)
    assert len(zone.cards) == 1
    assert zone.cards[0] == card

    zone.remove_card(card)
    assert len(zone.cards) == 0

def test_player_initialization():
    player = Player(name="Player 1")
    assert player.name == "Player 1"
    assert player.life == 20
    assert len(player.zones) == len(ZoneType)
    assert isinstance(player.zones[ZoneType.HAND], Zone)

def test_game_initialization():
    game = Game()
    assert len(game.players) == 0

    p1 = Player(name="Player 1")
    p2 = Player(name="Player 2")
    game.add_player(p1)
    game.add_player(p2)

    assert len(game.players) == 2
    assert game.players[0] == p1
    assert game.players[1] == p2

def test_player_actions():
    player = Player(name="Player 1")
    
    # Test set_life
    player.set_life(15)
    assert player.life == 15
    
    # Test draw_card
    card = Card(id=1, name="Test Card")
    player.zones[ZoneType.LIBRARY].add_card(card)
    assert len(player.zones[ZoneType.LIBRARY].cards) == 1
    assert len(player.zones[ZoneType.HAND].cards) == 0
    
    player.draw_card()
    assert len(player.zones[ZoneType.LIBRARY].cards) == 0
    assert len(player.zones[ZoneType.HAND].cards) == 1
    assert player.zones[ZoneType.HAND].cards[0] == card
