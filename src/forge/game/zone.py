from typing import List
from forge.game.card import Card
from forge.game.enums import ZoneType

class Zone:
    def __init__(self, type: ZoneType):
        self.type = type
        self.cards: List[Card] = []

    def add_card(self, card: Card):
        self.cards.append(card)

    def remove_card(self, card: Card):
        self.cards.remove(card)

    def __repr__(self):
        return f"Zone(type={self.type}, cards={len(self.cards)})"
