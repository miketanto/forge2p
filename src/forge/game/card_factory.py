from typing import Dict, Any
from forge.game.card import Card
from forge.game.player import Player

class CardFactory:
    _card_definitions: Dict[str, Dict[str, Any]] = {
        "Grizzly Bears": {
            "mana_cost": "1G",
            "types": {"Creature"},
            "power": 2,
            "toughness": 2,
            "oracle_text": ""
        },
        "Forest": {
            "mana_cost": "",
            "types": {"Land", "Basic", "Forest"},
            "power": 0,
            "toughness": 0,
            "oracle_text": "{T}: Add {G}."
        },
        "Lightning Bolt": {
            "mana_cost": "R",
            "types": {"Instant"},
            "power": 0,
            "toughness": 0,
            "oracle_text": "Lightning Bolt deals 3 damage to any target."
        },
        "Counterspell": {
            "mana_cost": "UU",
            "types": {"Instant"},
            "power": 0,
            "toughness": 0,
            "oracle_text": "Counter target spell."
        }
    }
    
    _next_id = 1

    @staticmethod
    def create_card(name: str, owner: Player = None) -> Card:
        if name not in CardFactory._card_definitions:
            raise ValueError(f"Unknown card: {name}")
            
        def_data = CardFactory._card_definitions[name]
        card = Card(
            id=CardFactory._next_id,
            name=name,
            mana_cost=def_data["mana_cost"],
            types=def_data["types"].copy(), # Copy to avoid shared mutable state
            power=def_data["power"],
            toughness=def_data["toughness"],
            oracle_text=def_data["oracle_text"],
            owner=owner
        )
        CardFactory._next_id += 1
        
        # Attach effects/targets based on name (temporary solution)
        if name == "Lightning Bolt":
            from forge.game.effect import DamageEffect
            from forge.game.target import TargetAny
            card.effects.append(DamageEffect(3))
            card.target_spec = TargetAny()
        elif name == "Counterspell":
            from forge.game.effect import CounterSpellEffect
            from forge.game.target import TargetSpell
            card.effects.append(CounterSpellEffect())
            card.target_spec = TargetSpell()
            
        return card
