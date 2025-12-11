from abc import ABC, abstractmethod
from typing import List, TYPE_CHECKING, Union

if TYPE_CHECKING:
    from forge.game.game import Game
    from forge.game.card import Card
    from forge.game.player import Player

from forge.game.enums import ZoneType

class TargetSpec(ABC):
    @abstractmethod
    def is_valid(self, target, game: 'Game', source: 'Card') -> bool:
        pass

class TargetCreature(TargetSpec):
    def is_valid(self, target, game: 'Game', source: 'Card') -> bool:
        # Check if target is a Card and has Creature type
        if not hasattr(target, 'types'):
            return False
        if "Creature" not in target.types:
            return False
            
        # Check if it is on the battlefield
        for player in game.players:
            if target in player.zones[ZoneType.BATTLEFIELD].cards:
                return True
        return False

class TargetPlayer(TargetSpec):
    def is_valid(self, target, game: 'Game', source: 'Card') -> bool:
        # Check if target is a Player
        # We can check if it's in game.players
        return target in game.players

class TargetAny(TargetSpec):
    def is_valid(self, target, game: 'Game', source: 'Card') -> bool:
        return (hasattr(target, 'types') and "Creature" in target.types) or (target in game.players)

class TargetSpell(TargetSpec):
    def is_valid(self, target, game: 'Game', source: 'Card') -> bool:
        # Check if target is a Card
        if not hasattr(target, 'types'):
            return False
        # Check if it is on the stack
        return target in game.stack.cards
