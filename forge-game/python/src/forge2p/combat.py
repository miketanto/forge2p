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
        # Manual damage assignment: attacker_id -> {target_id: amount}
        # target_id is blocker card_id, or -1 for defending player (trample)
        self._pending_assignments: Dict[int, Dict[int, int]] = {}

    def clear(self) -> None:
        self._attackers.clear()
        self._pending_assignments.clear()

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

    # -- Manual Damage Assignment -----------------------------------------

    def needs_manual_assignment(self) -> List[int]:
        """Return attacker_ids of groups needing manual damage assignment.

        A group needs manual assignment when:
        - It has 2+ living blockers (no trample required), OR
        - It has trample and any living blockers
        """
        result: List[int] = []
        for att_id, group in self._attackers.items():
            attacker = group.attacker
            if attacker.zone is None or attacker.zone.zone_type != ZoneType.BATTLEFIELD:
                continue
            if attacker.effective_power <= 0:
                continue
            living_blockers = [
                b for b in group.blockers
                if b.zone is not None and b.zone.zone_type == ZoneType.BATTLEFIELD
            ]
            has_trample = attacker.has_keyword("TRAMPLE")
            if has_trample and len(living_blockers) >= 1:
                result.append(att_id)
            elif len(living_blockers) >= 2:
                result.append(att_id)
        return result

    def set_damage_assignment(self, attacker_id: int, assignments: Dict[int, int]) -> None:
        """Store a validated damage assignment for an attacker."""
        self._pending_assignments[attacker_id] = dict(assignments)

    def validate_damage_assignment(self, attacker_id: int, assignments: Dict[int, int]) -> List[str]:
        """Validate a damage assignment. Returns list of error strings (empty = valid)."""
        errors: List[str] = []
        group = self._attackers.get(attacker_id)
        if group is None:
            errors.append(f"No combat group for attacker {attacker_id}")
            return errors

        attacker = group.attacker
        power = attacker.effective_power
        has_trample = attacker.has_keyword("TRAMPLE")

        living_blockers = [
            b for b in group.blockers
            if b.zone is not None and b.zone.zone_type == ZoneType.BATTLEFIELD
        ]
        valid_blocker_ids = {b.card_id for b in living_blockers}

        total = sum(assignments.values())
        if total != power:
            errors.append(f"Total damage ({total}) must equal attacker power ({power})")

        player_damage = assignments.get(-1, 0)

        if not has_trample and player_damage > 0:
            errors.append("Cannot assign damage to player without trample")

        if has_trample:
            for blocker in living_blockers:
                assigned = assignments.get(blocker.card_id, 0)
                lethal = self._lethal_for_blocker(attacker, blocker)
                if assigned < lethal:
                    errors.append(
                        f"Trample: must assign at least {lethal} to {blocker.name} "
                        f"(assigned {assigned})"
                    )

        for target_id, amount in assignments.items():
            if amount < 0:
                errors.append(f"Damage amount cannot be negative ({amount})")
            if target_id == -1:
                continue  # player target, already validated
            if target_id not in valid_blocker_ids:
                errors.append(f"Target {target_id} is not a valid blocker in this group")

        return errors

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
                pending = self._pending_assignments.get(attacker.card_id)
                if pending is not None:
                    # Apply manual damage assignment
                    self._apply_manual_assignment(attacker, group, pending)
                elif not order:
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

    def _apply_manual_assignment(
        self, attacker: Card, group: CombatGroup, assignments: Dict[int, int]
    ) -> None:
        """Apply a manual damage assignment from pending assignments."""
        blocker_map = {
            b.card_id: b for b in group.blockers
            if b.zone is not None and b.zone.zone_type == ZoneType.BATTLEFIELD
        }
        for target_id, amount in assignments.items():
            if amount <= 0:
                continue
            if target_id == -1:
                # Damage to defending player (trample)
                group.defender.lose_life(amount)
                if self._damage_callback:
                    self._damage_callback(attacker, group.defender, amount, True)
            else:
                blocker = blocker_map.get(target_id)
                if blocker is not None:
                    blocker.mark_damage(amount)
                    if self._damage_callback:
                        self._damage_callback(attacker, blocker, amount, True)
                    if attacker.has_keyword("DEATHTOUCH"):
                        blocker.deathtouch_damage = True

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
