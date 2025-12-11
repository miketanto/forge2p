from typing import List
from forge.game.player import Player
from forge.game.phase_handler import PhaseHandler
from forge.game.game_action import GameAction
from forge.game.combat import Combat
from forge.game.zone import Zone
from forge.game.enums import ZoneType
from forge.game.stack import Stack

class Game:
    def __init__(self):
        self.players: List[Player] = []
        self.phase_handler = PhaseHandler(self)
        self.game_action = GameAction(self)
        self.combat = Combat()
        self.stack = Stack()

    def add_player(self, player: Player):
        self.players.append(player)

    def get_defending_player(self, active_player_index: int) -> Player:
        # Simple 2 player logic: if index is 0, defender is 1.
        return self.players[(active_player_index + 1) % len(self.players)]

    def resolve_stack(self):
        if not self.stack:
            return

        # LIFO - resolve top object
        stack_object = self.stack.top
        
        # Resolve
        stack_object.resolve(self)
        
        # If object is still on stack (e.g. not handled above), remove it to avoid infinite loop
        if stack_object in self.stack.items:
             self.stack.remove(stack_object)

    def next_step(self):
        self.phase_handler.next_phase()
        self.game_action.check_state_effects()

    def __repr__(self):
        return f"Game(players={len(self.players)})"
