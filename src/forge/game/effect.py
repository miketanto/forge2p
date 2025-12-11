from abc import ABC, abstractmethod
from typing import TYPE_CHECKING
from forge.game.enums import ZoneType

if TYPE_CHECKING:
    from forge.game.game import Game
    from forge.game.card import Card

class Effect(ABC):
    @abstractmethod
    def resolve(self, game: 'Game', source: 'Card', targets: list = None):
        pass

class DrawCardEffect(Effect):
    def __init__(self, amount: int):
        self.amount = amount

    def resolve(self, game: 'Game', source: 'Card', targets: list = None):
        # Draw cards for the controller of the source card
        player = source.owner
        if player:
            for _ in range(self.amount):
                player.draw_card()

class AddManaEffect(Effect):
    def __init__(self, mana: dict):
        self.mana = mana

    def resolve(self, game: 'Game', source: 'Card', targets: list = None):
        # Mana abilities usually add mana to the player who activated it.
        # If source is a card, it's the controller (owner for now).
        player = source.owner
        if player:
            for color, amount in self.mana.items():
                player.add_mana(color, amount)

class DamageEffect(Effect):
    def __init__(self, amount: int):
        self.amount = amount

    def resolve(self, game: 'Game', source: 'Card', targets: list = None):
        if not targets:
            return
        
        for target in targets:
            if hasattr(target, 'life'): # Player
                target.life -= self.amount
            elif hasattr(target, 'toughness'): # Creature (Card)
                target.damage += self.amount

class BuffEffect(Effect):
    def __init__(self, power: int, toughness: int):
        self.power = power
        self.toughness = toughness

    def resolve(self, game: 'Game', source: 'Card', targets: list = None):
        if not targets:
            return
            
        for target in targets:
            if hasattr(target, 'power') and hasattr(target, 'toughness'):
                target.power += self.power
                target.toughness += self.toughness

class CounterSpellEffect(Effect):
    def resolve(self, game: 'Game', source: 'Card', targets: list = None):
        if not targets:
            return
            
        for target in targets:
            # Remove from stack
            game.stack.remove_card(target)
            
            # Move to graveyard
            if hasattr(target, 'owner') and target.owner:
                # We need to access graveyard zone.
                # But we don't have easy access to Zone objects here unless we pass them or get from player.
                # target.owner.zones[ZoneType.GRAVEYARD]
                
                # We can use game.game_action.change_zone if we had access to game_action, but we have game.
                # But change_zone requires source zone.
                # Source is stack.
                
                dest_zone = target.owner.zones[ZoneType.GRAVEYARD]
                # We can manually move it since we already removed from stack.
                dest_zone.add_card(target)
                # Note: This is a permanent change for now, should be until end of turn
                # But for this phase, permanent is fine or we need a way to track temporary effects.
                # The plan says "Basic Effect System", so maybe permanent is okay for now?
                # Or I should add a TODO.

class CounterSpellEffect(Effect):
    def resolve(self, game: 'Game', source: 'Card', targets: list = None):
        if not targets:
            return
            
        for target in targets:
            # Target is a Card on the stack
            # We need to remove it from the stack and put it in graveyard
            if target in game.stack.cards:
                game.stack.remove_card(target)
                # Move to graveyard
                owner = target.owner
                if owner:
                    owner.zones[ZoneType.GRAVEYARD].add_card(target)

class GainLifeEffect(Effect):
    def __init__(self, amount: int):
        self.amount = amount

    def resolve(self, game: 'Game', source: 'Card', targets: list = None):
        player = source.owner
        if player:
            player.life += self.amount

class CreateTokenEffect(Effect):
    def __init__(self, token_name: str, power: int, toughness: int, colors: list, types: list):
        self.token_name = token_name
        self.power = power
        self.toughness = toughness
        self.colors = colors
        self.types = types

    def resolve(self, game: 'Game', source: 'Card', targets: list = None):
        player = source.owner
        if player:
            from forge.game.card import Card
            token = Card(
                id=-1, # Token ID
                name=self.token_name,
                mana_cost="",
                types=set(self.types),
                power=self.power,
                toughness=self.toughness,
                owner=player
            )
            player.zones[ZoneType.BATTLEFIELD].add_card(token)

