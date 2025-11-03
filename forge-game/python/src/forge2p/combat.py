"""Combat system for the simplified engine."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from .card import Card
from .zone import ZoneType


@dataclass
class CombatGroup:
    attacker: Card
    blockers: List[Card] = field(default_factory=list)
    was_blocked: bool = False

    def assign_blocker(self, blocker: Card) -> None:
        if blocker not in self.blockers:
            self.blockers.append(blocker)
        self.was_blocked = True

    def clear_blockers(self) -> None:
        self.blockers.clear()


class CombatState:
    """Holds declared attackers/blockers and resolves combat damage."""

    def __init__(self) -> None:
        self._attackers: Dict[int, CombatGroup] = {}

    def clear(self) -> None:
        self._attackers.clear()

    def declare_attacker(self, attacker: Card) -> None:
        self._attackers[attacker.card_id] = CombatGroup(attacker=attacker)

    def attackers(self) -> List[Card]:
        return [group.attacker for group in self._attackers.values()]

    def declare_blocker(self, attacker_id: int, blocker: Card) -> None:
        group = self._attackers.get(attacker_id)
        if group is not None:
            group.assign_blocker(blocker)

    def is_blocker_assigned(self, blocker: Card) -> bool:
        for group in self._attackers.values():
            if blocker in group.blockers:
                return True
        return False

    def groups(self) -> List[CombatGroup]:
        return list(self._attackers.values())

    def assign_combat_damage(self) -> None:
        for group in self._attackers.values():
            attacker = group.attacker
            if not group.blockers:
                continue
            attacker_damage = attacker.power or 0
            for blocker in group.blockers:
                if blocker.zone is None or blocker.zone.zone_type != ZoneType.BATTLEFIELD:
                    continue
                blocker.mark_damage(attacker_damage)
            total_blocker_power = sum(
                blocker.power or 0
                for blocker in group.blockers
                if blocker.zone is not None and blocker.zone.zone_type == ZoneType.BATTLEFIELD
            )
            attacker.mark_damage(total_blocker_power)

    def remove_dead(self) -> List[Card]:
        fallen: List[Card] = []
        for attacker_id, group in list(self._attackers.items()):
            all_participants = [group.attacker, *group.blockers]
            for participant in all_participants:
                if participant.lethal_damage_received():
                    fallen.append(participant)
            group.attacker.reset_damage()
            for blocker in group.blockers:
                blocker.reset_damage()
            group.clear_blockers()
            group.was_blocked = False
            if group.attacker in fallen:
                self._attackers.pop(attacker_id, None)
        return fallen
