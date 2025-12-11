from typing import TYPE_CHECKING, List, Optional
if TYPE_CHECKING:
    from forge.game.card import Card
    from forge.game.effect import Effect
    from forge.game.game import Game
    from forge.game.target import TargetSpec

class Ability:
    def __init__(self, source: 'Card', effects: List['Effect'], target_spec: Optional['TargetSpec'] = None, unless_cost: str = None):
        self.source = source
        self.effects = effects
        self.target_spec = target_spec
        self.targets = [] # For stack
        self.unless_cost = unless_cost

    def resolve(self, game: 'Game'):
        if self.unless_cost:
            # Logic to ask player to pay
            # For now, assume "pay if able" policy for the opponent
            if self.targets:
                # Determine controller of the target
                # Assuming single target
                target = self.targets[0]
                controller = None
                
                # Avoid circular import
                from forge.game.card import Card
                from forge.game.player import Player
                
                if isinstance(target, Card):
                    controller = target.owner
                elif isinstance(target, Player):
                    controller = target
                    
                if controller:
                    if controller.can_pay_mana(self.unless_cost):
                        controller.pay_mana(self.unless_cost)
                        # If paid, the effect is prevented (countered)
                        return

        for effect in self.effects:
            # For abilities, targets are stored in self.targets
            # But some effects might need targets even if target_spec is None (e.g. implicit target like "you")
            # However, Effect.resolve takes targets list.
            effect.resolve(game, self.source, targets=self.targets)
            
    def __repr__(self):
        return f"Ability(source={self.source.name})"

class ActivatedAbility(Ability):
    def __init__(self, source: 'Card', effects: List['Effect'], cost: str, tap_cost: bool = False, sacrifice_cost: bool = False, sorcery_speed: bool = False, target_spec: Optional['TargetSpec'] = None, unless_cost: str = None):
        super().__init__(source, effects, target_spec, unless_cost)
        self.mana_cost = cost
        self.tap_cost = tap_cost
        self.sacrifice_cost = sacrifice_cost
        self.sorcery_speed = sorcery_speed

    def __repr__(self):
        return f"ActivatedAbility(source={self.source.name}, cost={self.mana_cost}, tap={self.tap_cost})"

