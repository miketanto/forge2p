"""Combat system for the simplified engine."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional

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
        # Sprint 2 — W1: callback for damage events
        # Signature: (source_card: Card, target: Card|Player, amount: int, is_combat: bool)
        self._damage_callback: Optional[Callable] = None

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

    def validate_blocks(self) -> List[str]:
        """Validate block declarations. Returns list of error strings (empty = valid)."""
        errors: List[str] = []
        for group in self._attackers.values():
            attacker = group.attacker
            if attacker.has_keyword("MENACE") and 0 < len(group.blockers) < 2:
                errors.append(
                    f"{attacker.name} has Menace and requires at least 2 blockers"
                )
        return errors

    def groups(self) -> List[CombatGroup]:
        return list(self._attackers.values())

    def _has_first_strike_participants(self) -> bool:
        """Check if any combat participant has first strike or double strike."""
        for group in self._attackers.values():
            if group.attacker.has_keyword("FIRST_STRIKE") or group.attacker.has_keyword("DOUBLE_STRIKE"):
                return True
            for blocker in group.blockers:
                if blocker.has_keyword("FIRST_STRIKE") or blocker.has_keyword("DOUBLE_STRIKE"):
                    return True
        return False

    def assign_first_strike_damage(self) -> None:
        """First-strike damage step: only first/double strikers deal damage."""
        self._assign_damage_step(first_strike_only=True)

    def assign_regular_damage(self) -> None:
        """Regular damage step: non-first-strikers deal damage, plus double strikers again."""
        self._assign_damage_step(first_strike_only=False)

    def assign_combat_damage(self) -> None:
        """Full combat damage (both steps combined for when no first/double strike exists)."""
        if self._has_first_strike_participants():
            self.assign_first_strike_damage()
            self.assign_regular_damage()
        else:
            self._assign_damage_step(first_strike_only=False)

    def _creature_deals_damage_this_step(self, creature: Card, first_strike_only: bool) -> bool:
        """Determine if a creature deals damage in the current step."""
        has_fs = creature.has_keyword("FIRST_STRIKE")
        has_ds = creature.has_keyword("DOUBLE_STRIKE")
        if first_strike_only:
            return has_fs or has_ds
        else:
            # Regular step: creatures without first strike, plus double strikers
            return not has_fs or has_ds

    def _lethal_for_blocker(self, attacker: Card, blocker: Card) -> int:
        """How much damage the attacker needs to assign to be lethal to blocker."""
        if attacker.has_keyword("DEATHTOUCH"):
            already = blocker.damage_marked
            return 0 if already > 0 else 1
        toughness = blocker.effective_toughness
        return max(0, toughness - blocker.damage_marked)

    def _assign_damage_step(self, first_strike_only: bool) -> None:
        for group in self._attackers.values():
            attacker = group.attacker
            if attacker.zone is None or attacker.zone.zone_type != ZoneType.BATTLEFIELD:
                continue

            attacker_power = attacker.effective_power
            attacker_deals = self._creature_deals_damage_this_step(attacker, first_strike_only)
            was_blocked = len(group.blockers) > 0
            order = self._resolve_blocker_order(group)

            # Attacker damage to blockers / player
            if attacker_deals:
                if not order:
                    if not was_blocked and attacker_power > 0:
                        group.defender.lose_life(attacker_power)
                        if self._damage_callback:
                            self._damage_callback(attacker, group.defender, attacker_power, True)
                else:
                    remaining_damage = attacker_power
                    for blocker in order:
                        if remaining_damage <= 0:
                            break
                        if blocker.zone is None or blocker.zone.zone_type != ZoneType.BATTLEFIELD:
                            continue
                        lethal_needed = self._lethal_for_blocker(attacker, blocker)
                        if lethal_needed <= 0:
                            continue
                        assign = min(remaining_damage, lethal_needed)
                        blocker.mark_damage(assign)
                        if self._damage_callback:
                            self._damage_callback(attacker, blocker, assign, True)
                        if attacker.has_keyword("DEATHTOUCH"):
                            blocker.deathtouch_damage = True
                        remaining_damage -= assign
                        if assign < lethal_needed:
                            break

                    # Trample: excess damage to defending player
                    if remaining_damage > 0 and attacker.has_keyword("TRAMPLE"):
                        group.defender.lose_life(remaining_damage)
                        if self._damage_callback:
                            self._damage_callback(attacker, group.defender, remaining_damage, True)

            # Blocker damage to attacker
            for blocker in (order if order else []):
                if blocker.zone is None or blocker.zone.zone_type != ZoneType.BATTLEFIELD:
                    continue
                if self._creature_deals_damage_this_step(blocker, first_strike_only):
                    blocker_power = blocker.effective_power
                    if blocker_power > 0:
                        attacker.mark_damage(blocker_power)
                        if self._damage_callback:
                            self._damage_callback(blocker, attacker, blocker_power, True)
                        if blocker.has_keyword("DEATHTOUCH"):
                            attacker.deathtouch_damage = True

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
