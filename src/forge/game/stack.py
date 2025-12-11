from typing import Union, Optional, List, TYPE_CHECKING
from forge.game.enums import ZoneType

if TYPE_CHECKING:
    from forge.game.card import Card
    from forge.game.game import Game
    from forge.game.ability import Ability

class StackObject:
    def __init__(self, source: Union['Card', object]):
        self.source = source
        
    def resolve(self, game: 'Game'):
        raise NotImplementedError("Subclasses must implement resolve")

    def __repr__(self):
        return f"StackObject(source={self.source})"

class SpellStackObject(StackObject):
    def __init__(self, card: 'Card'):
        super().__init__(card)
        self.card = card

    def resolve(self, game: 'Game'):
        card = self.card
        # Apply effects
        if "Land" in card.types:
             # Lands shouldn't be on stack
             pass
        elif "Creature" in card.types or "Artifact" in card.types or "Enchantment" in card.types:
            # Permanent spell -> Battlefield
            owner = card.owner
            if owner:
                game.game_action.change_zone(card, game.stack, owner.zones[ZoneType.BATTLEFIELD])
        elif "Instant" in card.types or "Sorcery" in card.types:
            # Instant/Sorcery -> Graveyard (Effect happens here)
            
            # Check if targets are still legal
            targets_valid = True
            if card.target_spec and card.targets:
                for target in card.targets:
                    if not card.target_spec.is_valid(target, game, card):
                        targets_valid = False
                        break
            
            if targets_valid:
                # Check unless_cost
                should_resolve = True
                if card.unless_cost:
                    # Logic to ask player to pay
                    # For now, assume "pay if able" policy for the opponent
                    if card.targets:
                        # Determine controller of the target
                        # Assuming single target
                        target = card.targets[0]
                        controller = None
                        
                        # Avoid circular import
                        from forge.game.card import Card
                        from forge.game.player import Player
                        
                        if isinstance(target, Card):
                            controller = target.owner
                        elif isinstance(target, Player):
                            controller = target
                            
                        if controller:
                            if controller.can_pay_mana(card.unless_cost):
                                controller.pay_mana(card.unless_cost)
                                # If paid, the effect is prevented (countered)
                                should_resolve = False

                if should_resolve:
                    for effect in card.effects:
                        effect.resolve(game, card, targets=card.targets)
                
            owner = card.owner
            if owner:
                game.game_action.change_zone(card, game.stack, owner.zones[ZoneType.GRAVEYARD])

class AbilityStackObject(StackObject):
    def __init__(self, ability: 'Ability'):
        super().__init__(ability)
        self.ability = ability

    def resolve(self, game: 'Game'):
        self.ability.resolve(game)

class Stack:
    def __init__(self):
        self.items: List[StackObject] = []
        self.type = ZoneType.STACK

    def push(self, item: StackObject):
        self.items.append(item)

    def pop(self) -> Optional[StackObject]:
        if not self.items:
            return None
        return self.items.pop()

    @property
    def top(self) -> Optional[StackObject]:
        if not self.items:
            return None
        return self.items[-1]

    def remove(self, item: StackObject):
        if item in self.items:
            self.items.remove(item)
            
    def remove_card(self, card: 'Card'):
        # For compatibility with GameAction.change_zone
        for item in self.items:
            if isinstance(item, SpellStackObject) and item.card == card:
                self.items.remove(item)
                return

    def add_card(self, card: 'Card'):
        # For compatibility with GameAction.change_zone
        self.push(SpellStackObject(card))

    @property
    def cards(self):
        # For compatibility with GameAction.change_zone
        return [item.card for item in self.items if isinstance(item, SpellStackObject)]

    def __len__(self):
        return len(self.items)
        
    def __iter__(self):
        return iter(self.items)
        
    @property
    def top(self):
        return self.items[-1] if self.items else None
