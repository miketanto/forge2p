from typing import Dict
from forge.game.enums import ZoneType
from forge.game.zone import Zone

class Player:
    def __init__(self, name: str, life: int = 20):
        self.name = name
        self.life = life
        self.zones: Dict[ZoneType, Zone] = {
            zone_type: Zone(zone_type) for zone_type in ZoneType
        }
        self.mana_pool = {"W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0}

    def __repr__(self):
        return f"Player(name='{self.name}', life={self.life})"

    def add_mana(self, color: str, amount: int):
        if color in self.mana_pool:
            self.mana_pool[color] += amount

    def _parse_mana_cost(self, cost: str) -> Dict[str, int]:
        parsed = {"W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0, "Generic": 0}
        if not cost:
            return parsed
            
        i = 0
        while i < len(cost):
            char = cost[i]
            if char.isdigit():
                num_str = char
                i += 1
                while i < len(cost) and cost[i].isdigit():
                    num_str += cost[i]
                    i += 1
                parsed["Generic"] += int(num_str)
                continue 
            elif char in parsed:
                parsed[char] += 1
            i += 1
        return parsed

    def can_pay_mana(self, cost: str) -> bool:
        parsed_cost = self._parse_mana_cost(cost)
        
        # Check colored mana
        temp_pool = self.mana_pool.copy()
        
        for color in ["W", "U", "B", "R", "G", "C"]:
            required = parsed_cost[color]
            if temp_pool[color] < required:
                return False
            temp_pool[color] -= required
            
        # Check generic mana
        generic_needed = parsed_cost["Generic"]
        total_remaining = sum(temp_pool.values())
        
        return total_remaining >= generic_needed

    def pay_mana(self, cost: str) -> bool:
        if not self.can_pay_mana(cost):
            return False
            
        parsed_cost = self._parse_mana_cost(cost)
        
        # Pay colored mana
        for color in ["W", "U", "B", "R", "G", "C"]:
            required = parsed_cost[color]
            self.mana_pool[color] -= required
            
        # Pay generic mana
        generic_needed = parsed_cost["Generic"]
        if generic_needed > 0:
            # Prioritize Colorless mana for generic costs
            for color in ["C", "W", "U", "B", "R", "G"]:
                while generic_needed > 0 and self.mana_pool[color] > 0:
                    self.mana_pool[color] -= 1
                    generic_needed -= 1
                    
        return True

    def set_life(self, amount: int):
        self.life = amount

    def draw_card(self):
        library = self.zones[ZoneType.LIBRARY]
        hand = self.zones[ZoneType.HAND]
        if library.cards:
            card = library.cards[0]
            library.remove_card(card)
            hand.add_card(card)
