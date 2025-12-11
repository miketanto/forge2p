from typing import Set, Optional, List, TYPE_CHECKING

if TYPE_CHECKING:
    from forge.game.effect import Effect
    from forge.game.target import TargetSpec
    from forge.game.ability import ActivatedAbility

class Card:
    def __init__(self, id: int, name: str, mana_cost: str = "", types: Set[str] = None, 
                 power: int = 0, toughness: int = 0, oracle_text: str = "", owner = None,
                 effects: List['Effect'] = None, target_spec: 'TargetSpec' = None,
                 etb_effects: List['Effect'] = None, etb_target_spec: 'TargetSpec' = None,
                 on_cast_effects: List['Effect'] = None, on_cast_target_spec: 'TargetSpec' = None,
                 ltb_effects: List['Effect'] = None, ltb_target_spec: 'TargetSpec' = None,
                 dies_effects: List['Effect'] = None, dies_target_spec: 'TargetSpec' = None,
                 activated_abilities: List['ActivatedAbility'] = None,
                 keywords: Set[str] = None,
                 unless_cost: str = None):
        self.id = id
        self.name = name
        self.mana_cost = mana_cost
        self.types = types if types else set()
        self.power = power
        self.toughness = toughness
        self.damage = 0
        self.received_deathtouch_damage = False
        self.oracle_text = oracle_text
        self.owner = owner
        self.is_tapped = False
        self.effects = effects if effects else []
        self.target_spec = target_spec
        self.targets = [] # Store chosen targets here when on stack
        
        self.etb_effects = etb_effects if etb_effects else []
        self.etb_target_spec = etb_target_spec
        self.on_cast_effects = on_cast_effects if on_cast_effects else []
        self.on_cast_target_spec = on_cast_target_spec
        self.ltb_effects = ltb_effects if ltb_effects else []
        self.ltb_target_spec = ltb_target_spec
        self.dies_effects = dies_effects if dies_effects else []
        self.dies_target_spec = dies_target_spec
        self.activated_abilities = activated_abilities if activated_abilities else []
        self.keywords = keywords if keywords else set()
        self.unless_cost = unless_cost

    def tap(self):
        self.is_tapped = True

    def untap(self):
        self.is_tapped = False

    def __repr__(self):
        return f"Card(name='{self.name}', types={self.types}, cost='{self.mana_cost}', p/t={self.power}/{self.toughness})"
