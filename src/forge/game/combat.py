from typing import List, Dict, Optional
from forge.game.card import Card

class Combat:
    def __init__(self):
        self.attackers: List[Card] = []
        self.blockers: Dict[Card, List[Card]] = {} # Attacker -> List[Blockers]
        self.damage_assignment_order: Dict[Card, List[Card]] = {} # Attacker -> Ordered Blockers

    def declare_attacker(self, creature: Card):
        if creature not in self.attackers:
            self.attackers.append(creature)

    def can_block(self, attacker: Card, blocker: Card) -> bool:
        # Flying
        if "Flying" in attacker.keywords:
            if "Flying" not in blocker.keywords and "Reach" not in blocker.keywords:
                return False
        return True

    def declare_blocker(self, blocker: Card, attacker: Card):
        if not self.can_block(attacker, blocker):
            return False

        if attacker in self.attackers:
            if attacker not in self.blockers:
                self.blockers[attacker] = []
            self.blockers[attacker].append(blocker)
            
            # Default order: order declared
            if attacker not in self.damage_assignment_order:
                self.damage_assignment_order[attacker] = []
            self.damage_assignment_order[attacker].append(blocker)
            return True
        return False

    def order_blockers(self, attacker: Card, blockers: List[Card]):
        if attacker in self.blockers:
            # Verify all blockers are actually blocking this attacker
            current_blockers = set(self.blockers[attacker])
            new_blockers = set(blockers)
            
            if current_blockers == new_blockers:
                self.damage_assignment_order[attacker] = blockers

    def reset(self):
        self.attackers = []
        self.blockers = {}
        self.damage_assignment_order = {}
