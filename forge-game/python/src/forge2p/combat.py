"""Combat system for the simplified engine."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List

from .card import Card
from .player import Player
from .zone import ZoneType


@dataclass
class CombatGroup:
    attacker: Card
    defender: Player
    blockers: List[Card] = field(default_factory=list)
    damage_assignment_order: List[int] = field(default_factory=list)

    def assign_blocker(self, blocker: Card) -> None:
        if blocker not in self.blockers:
            self.blockers.append(blocker)
        if blocker.card_id not in self.damage_assignment_order:
            self.damage_assignment_order.append(blocker.card_id)

    def clear_blockers(self) -> None:
        self.blockers.clear()
        self.damage_assignment_order.clear()


class CombatState:
    """Holds declared attackers/blockers and resolves combat damage."""

    def __init__(self) -> None:
        self._attackers: Dict[int, CombatGroup] = {}

    def clear(self) -> None:
        self._attackers.clear()

    def declare_attacker(self, attacker: Card, defender: Player) -> None:
        self._attackers[attacker.card_id] = CombatGroup(attacker=attacker, defender=defender)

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
            if attacker.zone is None or attacker.zone.zone_type != ZoneType.BATTLEFIELD:
                continue
            attacker_power = max(attacker.power or 0, 0)
            was_blocked = len(group.blockers) > 0
            order = self._resolve_blocker_order(group)
            if not order:
                if not was_blocked and attacker_power > 0:
                    group.defender.lose_life(attacker_power)
                continue

            remaining_damage = attacker_power
            for blocker in order:
                if remaining_damage <= 0:
                    break
                if blocker.zone is None or blocker.zone.zone_type != ZoneType.BATTLEFIELD:
                    continue
                toughness = blocker.toughness or 0
                lethal_needed = max(0, toughness - blocker.damage_marked)
                if lethal_needed <= 0:
                    continue
                assign = min(remaining_damage, lethal_needed)
                blocker.mark_damage(assign)
                remaining_damage -= assign
                if assign < lethal_needed:
                    break

            total_blocker_power = sum(
                max(blocker.power or 0, 0)
                for blocker in order
                if blocker.zone is not None and blocker.zone.zone_type == ZoneType.BATTLEFIELD
            )
            if total_blocker_power > 0:
                attacker.mark_damage(total_blocker_power)

    def _resolve_blocker_order(self, group: CombatGroup) -> List[Card]:
        blockers = [blocker for blocker in group.blockers if blocker.zone and blocker.zone.zone_type == ZoneType.BATTLEFIELD]
        if not blockers:
            return []
        mapping = {blocker.card_id: blocker for blocker in blockers}
        ordered: List[Card] = []
        for card_id in group.damage_assignment_order:
            blocker = mapping.get(card_id)
            if blocker is not None and blocker not in ordered:
                ordered.append(blocker)
        for blocker in blockers:
            if blocker not in ordered:
                ordered.append(blocker)
        group.damage_assignment_order = [blocker.card_id for blocker in ordered]
        return ordered

    def remove_dead(self) -> List[Card]:
        fallen: List[Card] = []
        for attacker_id, group in list(self._attackers.items()):
            all_participants = [group.attacker, *group.blockers]
            for participant in all_participants:
                if participant.lethal_damage_received():
                    fallen.append(participant)
            # group.attacker.reset_damage() # Damage persists until cleanup
            # for blocker in group.blockers:
            #     blocker.reset_damage()
            group.clear_blockers()
            if group.attacker in fallen:
                self._attackers.pop(attacker_id, None)
        return fallen
