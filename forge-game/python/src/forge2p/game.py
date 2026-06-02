"""Core game orchestration."""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from itertools import combinations
from typing import Dict, Iterable, List, Optional, Sequence, Union

from .action import GameAction
from .card import Card
from .combat import CombatState
from .events import Event, EventType, PhaseChanged, TurnChanged
from .game_action_util import (
    ActivatedAbilityContext,
    activated_ability_available,
    activated_ability_targets,
    activated_abilities_for_card,
    can_generate_cost,
)
from .mana import ManaCost, ManaPool
from .phase import PhaseHandler, PhaseType
from .player import Player
from .replacement import ReplacementHandler
from .rules import GameRules
from .state_based import StateBasedActions
from .static_effects import StaticEffects
from .trigger import TriggerHandler
from .zone import CostPaymentStack, MagicStack, ZoneType


@dataclass
class Game:
    Target = Union[Card, Player]

    """Minimal two-player game manager."""

    players: Sequence[Player]
    rules: GameRules = field(default_factory=GameRules)
    random_seed: Optional[int] = None
    card_database: Optional[object] = None  # CardDatabase instance (optional)

    def __post_init__(self) -> None:
        if len(self.players) != 2:
            raise ValueError("Minimal port currently supports exactly two players")

        self._rng = random.Random(self.random_seed)
        self._player_by_id: Dict[int, Player] = {p.player_id: p for p in self.players}
        for player in self.players:
            player.ensure_zones()
            player.life = self.rules.starting_life

        self.static_effects = StaticEffects()
        self.trigger_handler = TriggerHandler()
        self.replacement_handler = ReplacementHandler()

        # Sprint 2 — W1: wire life events to trigger handler
        def _life_event_cb(player: Player, kind: str, amount: int) -> None:
            from .events import Event, EventType
            if kind == "gain":
                # Apply life gain replacement effects (e.g., Angel of Vitality +1)
                pre_event = Event(
                    EventType.LIFE_GAINED,
                    {"player_id": player.player_id, "amount": amount},
                )
                replaced = self.replacement_handler.apply(pre_event)
                new_amount = replaced.payload.get("amount", amount)
                # Adjust life if replacement modified the amount
                if new_amount != amount:
                    player.life += (new_amount - amount)
                self.trigger_handler.dispatch(Event(
                    EventType.LIFE_GAINED,
                    {"player_id": player.player_id, "amount": new_amount,
                     "new_total": player.life},
                ))
            else:
                self.trigger_handler.dispatch(Event(
                    EventType.LIFE_LOST,
                    {"player_id": player.player_id, "amount": amount, "new_total": player.life},
                ))
        for player in self.players:
            player._life_event_callback = _life_event_cb
        self.stack = MagicStack()
        self.stack_zone = self.stack
        self.cost_payment_stack = CostPaymentStack()
        self.combat = CombatState()

        # Sprint 2 — W1: wire combat damage events to trigger handler
        def _combat_damage_cb(source: Card, target: object, amount: int, is_combat: bool) -> None:
            if isinstance(target, Player):
                target_id = target.player_id
                target_type = "player"
            elif isinstance(target, Card):
                target_id = target.card_id
                target_type = "creature"
            else:
                return
            self.trigger_handler.dispatch(Event(
                EventType.DAMAGE_DEALT,
                {"source_id": source.card_id, "target_id": target_id,
                 "target_type": target_type, "amount": amount, "is_combat": is_combat},
            ))
        self.combat._damage_callback = _combat_damage_cb

        self.state_based_actions = StateBasedActions(self)
        self.action = GameAction(self, self.stack, self.replacement_handler, self.trigger_handler, self.combat)

        starting_player_id = self.players[0].player_id
        self.phase_handler = PhaseHandler(starting_player_id)
        self._active_player_id = starting_player_id
        self._started = False
        self._pending_events: List[Event] = []
        self._game_over = False
        self._winner_id: Optional[int] = None
        self._defending_player_id: Optional[int] = None
        self._land_plays_remaining = self.rules.lands_per_turn
        self._priority_passes = 0
        self._priority_player_id = starting_player_id
        self._untap_completed = False
        self._attacked_this_turn: Dict[int, bool] = {p.player_id: False for p in self.players}
        self._set_priority(starting_player_id)
        self.creature_died_this_turn: bool = False
        self._card_id_counter = 0
        # Manual combat damage assignment
        self._damage_assignment_pending: bool = False
        self._damage_assignment_queue: List[int] = []
        # Stack-based abilities toggle
        self._stack_abilities_enabled: bool = False
        # Trigger ordering state (for choosing order of simultaneous triggers)
        self._trigger_ordering_pending: List["PendingTrigger"] = []
        self._trigger_ordering_remaining_groups: List[List["PendingTrigger"]] = []

    def enable_stack_abilities(self) -> None:
        """Enable stack-based resolution for activated and triggered abilities."""
        self._stack_abilities_enabled = True
        self.trigger_handler._use_stack = True

    def _push_pending_trigger(self, pt: "PendingTrigger") -> None:
        """Push a single PendingTrigger onto the stack as a StackObject."""
        from .zone import StackObject
        ap_id = self._active_player_id
        source_card_id = pt.trigger.source_card_id
        source_card = self.find_card(source_card_id) if source_card_id else None
        controller_id = pt.trigger.controller_id or ap_id
        so = StackObject(
            object_type="triggered",
            source_card=source_card or Card(card_id=0, name="Unknown", owner_id=controller_id),
            controller_id=controller_id,
            effect_fn=pt.trigger.effect,
            description=pt.trigger.description,
            event=pt.event,
        )
        self.stack.push_ability(so)

    def _flush_pending_triggers(self) -> None:
        """Drain pending triggers and push them onto the stack as StackObjects.

        When a controller has 2+ simultaneous triggers, enter trigger ordering
        mode so the player can choose the stack order.  Single triggers and
        groups that have already been ordered are pushed automatically.
        """
        pending = self.trigger_handler.drain_pending()
        if not pending:
            return
        # APNAP ordering: active player's triggers first, then opponent's
        ap_id = self._active_player_id
        ap_triggers = [pt for pt in pending if pt.trigger.controller_id == ap_id]
        nap_triggers = [pt for pt in pending if pt.trigger.controller_id != ap_id]
        groups = []
        if ap_triggers:
            groups.append(ap_triggers)
        if nap_triggers:
            groups.append(nap_triggers)
        self._process_trigger_groups(groups)

    def _process_trigger_groups(self, groups: List[List["PendingTrigger"]]) -> None:
        """Process trigger groups, entering ordering mode if needed."""
        while groups:
            group = groups.pop(0)
            if len(group) == 1:
                self._push_pending_trigger(group[0])
            else:
                # Player must choose order — store state and return
                self._trigger_ordering_pending = group
                self._trigger_ordering_remaining_groups = groups
                return

    def select_trigger_order(self, index: int) -> None:
        """Player selects which pending trigger to put on the stack next."""
        if not self._trigger_ordering_pending or index >= len(self._trigger_ordering_pending):
            raise ValueError(f"Invalid trigger order index {index}")
        pt = self._trigger_ordering_pending.pop(index)
        self._push_pending_trigger(pt)
        if len(self._trigger_ordering_pending) == 1:
            # Auto-push the last one
            self._push_pending_trigger(self._trigger_ordering_pending.pop(0))
        if not self._trigger_ordering_pending:
            # Process remaining controller groups
            remaining = self._trigger_ordering_remaining_groups
            self._trigger_ordering_remaining_groups = []
            self._process_trigger_groups(remaining)

    def resolve_all(self) -> None:
        """Flush triggers and resolve the entire stack (for tests)."""
        for _ in range(100):
            self._flush_pending_triggers()
            if len(self.stack) == 0:
                break
            self.action.resolve_top_of_stack()
            self.state_based_actions.check()

    def player_attacked_this_turn(self, player_id: int) -> bool:
        return self._attacked_this_turn.get(player_id, False)

    def set_attacked_this_turn(self, player_id: int) -> None:
        self._attacked_this_turn[player_id] = True

    @property
    def active_player(self) -> Player:
        return self._player_by_id[self._active_player_id]

    @property
    def priority_player(self) -> Player:
        return self.player(self._priority_player_id)

    def opponents(self, player_id: int) -> List[Player]:
        return [p for p in self.players if p.player_id != player_id]

    def player(self, player_id: int) -> Player:
        return self._player_by_id[player_id]

    def create_card_from_db(self, name: str, owner_id: int) -> Card:
        """Create a Card using the attached CardDatabase.

        Raises RuntimeError if no CardDatabase is set.
        Raises KeyError if the card name is not found.
        """
        if self.card_database is None:
            raise RuntimeError("No CardDatabase attached to this Game")
        # Generate a unique card_id
        card_id = self._next_card_id()
        return self.card_database.create_card(name, card_id, owner_id)  # type: ignore[union-attr]

    def _next_card_id(self) -> int:
        """Generate the next unique card_id."""
        self._card_id_counter += 1
        return self._card_id_counter

    def valid_targets(self, card: Card, controller_id: Optional[int] = None) -> List[Target]:
        if not card.target_types:
            return []
        targets: List[Game.Target] = []
        seen: set[tuple[str, int]] = set()
        normalized = {type_name.upper() for type_name in card.target_types}
        if "PLAYER" in normalized:
            for player in self.players:
                key = ("player", player.player_id)
                if key not in seen:
                    targets.append(player)
                    seen.add(key)
        if "CREATURE" in normalized:
            for player in self.players:
                battlefield = player.zone(ZoneType.BATTLEFIELD)
                for permanent in battlefield:
                    if permanent.is_creature():
                        # Hexproof: opponents can't target
                        if (
                            permanent.has_keyword("HEXPROOF")
                            and controller_id is not None
                            and permanent.controller_id != controller_id
                        ):
                            continue
                        key = ("card", permanent.card_id)
                        if key not in seen:
                            targets.append(permanent)
                            seen.add(key)
        return targets

    def format_target(self, target: Target) -> str:
        if isinstance(target, Player):
            return f"player:{target.player_id}"
        if isinstance(target, Card):
            return f"card:{target.card_id}"
        raise ValueError("Unsupported target type")

    def resolve_target_spec(self, spec: str) -> Target:
        prefix, value = spec.split(":", 1)
        if prefix == "player":
            return self.player(int(value))
        if prefix == "card":
            card = self.find_card(int(value))
            if card is None:
                raise ValueError(f"Unknown card target id {value}")
            return card
        raise ValueError(f"Unknown target spec {spec}")

    def start(self) -> None:
        if self._started:
            return
        for player in self.players:
            self._shuffle_library(player)
            player.draw(self.rules.starting_hand_size)
        second_player_id = self.next_player_id(self._active_player_id)
        self.player(second_player_id).draw(1)
        self._started = True
        self._priority_passes = 0
        self._set_priority(self._active_player_id)
        self._land_plays_remaining = self.rules.lands_per_turn
        self._queue_event(Event(EventType.GAME_STARTED, {"active_player": self._active_player_id}))
        self.state_based_actions.check()
        self._drain_events()

    def _shuffle_library(self, player: Player) -> None:
        library_cards = list(player.zone(ZoneType.LIBRARY).cards)
        self._rng.shuffle(library_cards)
        player.zone(ZoneType.LIBRARY).cards[:] = library_cards

    def next_player_id(self, player_id: int) -> int:
        opponents = self.opponents(player_id)
        if not opponents:
            return player_id
        return opponents[0].player_id

    def advance_phase(self) -> PhaseType:
        next_player_id = self.next_player_id(self._active_player_id)
        previous_phase = self.phase_handler.current_phase
        previous_active = self._active_player_id
        phase_state = self.phase_handler.advance_phase(next_player_id)
        self._active_player_id = phase_state.active_player_id

        if previous_phase != phase_state.phase:
            self._queue_event(PhaseChanged(previous_phase.name, phase_state.phase.name))
        if previous_phase == PhaseType.CLEANUP:
            self._queue_event(TurnChanged(previous_active, self._active_player_id))
        self._priority_passes = 0
        if phase_state.phase == PhaseType.UNTAP:
            self._untap_completed = False
        self._drain_mana_pools()
        self._on_phase_start(phase_state.phase)
        self.static_effects.apply_all()
        self.state_based_actions.check()
        self._drain_events()
        if self._stack_abilities_enabled:
            self._flush_pending_triggers()
        return phase_state.phase

    def pass_priority(self) -> None:
        self._priority_passes += 1
        if self._priority_passes >= len(self.players):
            self._priority_passes = 0
            if len(self.stack) > 0:
                self.action.resolve_top_of_stack()
                # Flush any newly-queued triggers onto the stack
                if self._stack_abilities_enabled:
                    self._flush_pending_triggers()
                self._set_priority(self._active_player_id)
            else:
                # Flush before advancing phase (triggers from phase events)
                if self._stack_abilities_enabled:
                    self._flush_pending_triggers()
                    if len(self.stack) > 0:
                        self._set_priority(self._active_player_id)
                        return
                self.advance_phase()
            return
        next_player_id = self.next_player_id(self._priority_player_id)
        self._set_priority(next_player_id)

    def _queue_event(self, event: Event) -> None:
        replaced = self.replacement_handler.apply(event)
        self._pending_events.append(replaced)

    def _drain_events(self) -> None:
        while self._pending_events:
            event = self._pending_events.pop(0)
            self.trigger_handler.dispatch(event)

    def _on_phase_start(self, phase: PhaseType) -> None:
        self._set_priority(self._active_player_id)
        if phase == PhaseType.UNTAP:
            self.active_player.untap_step()
            self._land_plays_remaining = self.rules.lands_per_turn
            self._untap_completed = True
        elif phase in {PhaseType.UPKEEP, PhaseType.DRAW, PhaseType.MAIN_PRECOMBAT, PhaseType.MAIN_POSTCOMBAT}:
            self._ensure_untap_ready()

        if phase == PhaseType.UPKEEP:
            self.active_player.upkeep_step()
        elif phase == PhaseType.DRAW:
            # Play/Draw Rule: Starting player skips draw on the very first turn
            if self.phase_handler.turn_number > 1:
                self.action.draw_cards(self.active_player, 1)
        elif phase == PhaseType.BEGIN_COMBAT:
            self._defending_player_id = self.next_player_id(self._active_player_id)
            self.combat.clear()
        elif phase == PhaseType.DECLARE_BLOCKERS:
            if self._defending_player_id is not None:
                self._set_priority(self._defending_player_id)
        elif phase == PhaseType.COMBAT_DAMAGE:
            needs = self.combat.needs_manual_assignment()
            if needs:
                self._damage_assignment_pending = True
                self._damage_assignment_queue = list(needs)
                # Priority goes to the attacking player
                self._set_priority(self._active_player_id)
            else:
                self._resolve_combat_damage()
        elif phase in {PhaseType.END, PhaseType.CLEANUP}:
            self.active_player.end_step()
            if phase == PhaseType.CLEANUP:
                self.combat.clear()
                self._defending_player_id = None
                self._cleanup_temporary_effects()
                self._reset_damage_on_all_permanents()
                self._reset_attacked_this_turn()
                self.creature_died_this_turn = False

    def _reset_attacked_this_turn(self) -> None:
        for pid in self._attacked_this_turn:
            self._attacked_this_turn[pid] = False

    def _cleanup_temporary_effects(self) -> None:
        for player in self.players:
            for card in player.zone(ZoneType.BATTLEFIELD):
                card.cleanup_temporary_effects()

    def _reset_damage_on_all_permanents(self) -> None:
        for player in self.players:
            for card in player.zone(ZoneType.BATTLEFIELD):
                card.reset_damage()

    def _ensure_untap_ready(self) -> None:
        if not self._untap_completed:
            self.active_player.untap_step()
            self._land_plays_remaining = self.rules.lands_per_turn
            self._untap_completed = True

    def _drain_mana_pools(self) -> None:
        for player in self.players:
            player.clear_mana_pool()

    def serialize(self) -> dict[str, object]:
        return {
            "active_player": self._active_player_id,
            "priority_player": self._priority_player_id,
            "phase": self.phase_handler.current_phase.name,
            "turn": self.phase_handler.turn_number,
            "players": {
                player.player_id: {
                    "life": player.life,
                    "zones": {z.name: zone.serialize() for z, zone in player.zones.items()},
                    "mana_pool": player.mana_pool.as_dict(),
                }
                for player in self.players
            },
            "stack": self.stack.serialize(),
            "combat": {
                "attackers": [group.attacker.card_id for group in self.combat.groups()],
            },
        }

    def legal_actions(self) -> List[str]:
        actions: List[str] = []
        priority_player = self.priority_player
        hand = priority_player.zone(ZoneType.HAND)
        battlefield = priority_player.zone(ZoneType.BATTLEFIELD)
        phase = self.phase_handler.current_phase

        # Trigger ordering — must choose order before anything else
        if self._trigger_ordering_pending:
            return [f"order-trigger:{i}" for i in range(len(self._trigger_ordering_pending))]

        # Manual damage assignment — must assign before anything else
        if self._damage_assignment_pending and phase == PhaseType.COMBAT_DAMAGE and self._damage_assignment_queue:
            current_attacker_id = self._damage_assignment_queue[0]
            return self._generate_damage_assignments(current_attacker_id)

        if (
            phase == PhaseType.CLEANUP
            and priority_player.player_id == self._active_player_id
            and len(hand) > self.rules.max_hand_size
        ):
            return [f"discard:{card.card_id}" for card in hand]

        if phase in {PhaseType.MAIN_PRECOMBAT, PhaseType.MAIN_POSTCOMBAT} and (
            priority_player.player_id == self._active_player_id
        ) and len(self.stack) == 0:
            if self._land_plays_remaining > 0:
                for card in hand:
                    if card.is_land():
                        actions.append(f"play-land:{card.card_id}")

        for card in hand:
            if not self._can_cast_card(card, priority_player, phase):
                continue
            targets = self.valid_targets(card, controller_id=priority_player.player_id)
            if card.target_types:
                for target in targets:
                    actions.append(f"cast:{card.card_id}->{self.format_target(target)}")
            else:
                actions.append(f"cast:{card.card_id}")

        # Flashback: castable from graveyard
        graveyard = priority_player.zone(ZoneType.GRAVEYARD)
        for card in graveyard:
            if card.flashback_cost is None:
                continue
            if not self._can_cast_flashback(card, priority_player, phase):
                continue
            targets = self.valid_targets(card, controller_id=priority_player.player_id)
            if card.target_types:
                for target in targets:
                    actions.append(f"flashback:{card.card_id}->{self.format_target(target)}")
            else:
                actions.append(f"flashback:{card.card_id}")

        for permanent in battlefield:
            context = ActivatedAbilityContext(game=self, source=permanent, controller=priority_player)
            for ability in activated_abilities_for_card(permanent):
                if not activated_ability_available(context, ability):
                    continue
                targets = activated_ability_targets(context, ability)
                if ability.target_type is None:
                    actions.append(f"activate:{permanent.card_id}:{ability.key}")
                    continue
                if not targets and not ability.target_optional:
                    continue
                for target in targets:
                    actions.append(
                        f"activate:{permanent.card_id}:{ability.key}->{self.format_target(target)}"
                    )
                if ability.target_optional:
                    actions.append(f"activate:{permanent.card_id}:{ability.key}")

        if phase == PhaseType.DECLARE_ATTACKERS and priority_player.player_id == self._active_player_id:
            # Only offer attack actions if no attackers have been declared yet.
            # Once attackers are declared, players get priority for responses
            # (instants, abilities) but cannot add more attackers.
            if not self.combat.groups():
                attackers = [card for card in battlefield if card.can_attack()]
                actions.extend(self._generate_attack_actions(attackers))

        if (
            phase == PhaseType.DECLARE_BLOCKERS
            and self._defending_player_id is not None
            and self._priority_player_id == self._defending_player_id
        ):
            blockers = [
                card
                for card in battlefield
                if card.can_block() and not self.combat.is_blocker_assigned(card)
            ]
            actions.extend(self._generate_block_actions(blockers))

        actions.append("pass")
        return list(dict.fromkeys(actions))

    def declare_attackers(self, attacker_ids: Iterable[int]) -> None:
        if self.phase_handler.current_phase != PhaseType.DECLARE_ATTACKERS:
            raise ValueError("Not in declare attackers phase")
        if self._priority_player_id != self._active_player_id:
            raise ValueError("Active player does not have priority to declare attackers")
        attackers = [self.find_card(card_id) for card_id in attacker_ids]
        if any(card is None for card in attackers):
            raise ValueError("Unknown attacker id")
        filtered = [card for card in attackers if card is not None]
        if self._defending_player_id is None:
            raise ValueError("No defending player set")
        defender = self.player(self._defending_player_id)
        self.action.declare_attackers(self.active_player, defender, filtered)
        self.state_based_actions.check()

    def declare_blocker(self, attacker_id: int, blocker_id: int) -> None:
        if self.phase_handler.current_phase != PhaseType.DECLARE_BLOCKERS:
            raise ValueError("Not in declare blockers phase")
        if self._defending_player_id is None or self._priority_player_id != self._defending_player_id:
            raise ValueError("Defending player does not have priority to declare blockers")
        attacker = self.find_card(attacker_id)
        blocker = self.find_card(blocker_id)
        if attacker is None or blocker is None:
            raise ValueError("Unknown attacker or blocker")
        if self._defending_player_id is None:
            raise ValueError("No defending player set")
        if self.combat.is_blocker_assigned(blocker):
            raise ValueError("Blocker already assigned")
        defender = self.player(self._defending_player_id)
        self.action.declare_blocker(defender, attacker, blocker)
        self.state_based_actions.check()

    def declare_blocks(self, assignments: Dict[int, List[int]]) -> None:
        if self.phase_handler.current_phase != PhaseType.DECLARE_BLOCKERS:
            raise ValueError("Not in declare blockers phase")
        if self._defending_player_id is None or self._priority_player_id != self._defending_player_id:
            raise ValueError("Defending player does not have priority to declare blockers")
        used_blockers: set[int] = set()
        for attacker_id, blocker_ids in assignments.items():
            for blocker_id in blocker_ids:
                if blocker_id in used_blockers:
                    raise ValueError("Blocker already assigned")
                blocker_card = self.find_card(blocker_id)
                if blocker_card is None:
                    raise ValueError("Unknown blocker id")
                if self.combat.is_blocker_assigned(blocker_card):
                    raise ValueError("Blocker already assigned")
                self.declare_blocker(attacker_id, blocker_id)
                used_blockers.add(blocker_id)

    def _resolve_combat_damage(self) -> None:
        self.action.assign_combat_damage()
        self.action.cleanup_combat()
        self.state_based_actions.check()

    def assign_damage(self, attacker_id: int, assignments: Dict[int, int]) -> None:
        """Accept a manual damage assignment for an attacker."""
        errors = self.combat.validate_damage_assignment(attacker_id, assignments)
        if errors:
            raise ValueError("; ".join(errors))
        self.combat.set_damage_assignment(attacker_id, assignments)
        if attacker_id in self._damage_assignment_queue:
            self._damage_assignment_queue.remove(attacker_id)
        if not self._damage_assignment_queue:
            self._damage_assignment_pending = False
            self._resolve_combat_damage()

    def _generate_damage_assignments(self, attacker_id: int) -> List[str]:
        """Generate all valid assign-damage: action strings for an attacker."""
        group = self.combat._attackers.get(attacker_id)
        if group is None:
            return []
        attacker = group.attacker
        power = attacker.effective_power
        has_trample = attacker.has_keyword("TRAMPLE")

        living_blockers = [
            b for b in group.blockers
            if b.zone is not None and b.zone.zone_type.name == "BATTLEFIELD"
        ]
        if not living_blockers:
            return []

        actions: List[str] = []

        if has_trample:
            # Each blocker must receive at least lethal damage
            min_per_blocker = []
            for b in living_blockers:
                lethal = self.combat._lethal_for_blocker(attacker, b)
                min_per_blocker.append(max(0, lethal))
            min_total = sum(min_per_blocker)
            if min_total > power:
                # Can't satisfy lethal for all — just assign power spread
                min_per_blocker = [0] * len(living_blockers)
                min_total = 0
            remaining = power - min_total
            # Targets: blockers + player
            n_targets = len(living_blockers) + 1  # +1 for player
            distributions = self._integer_partitions(remaining, n_targets)
            for dist in distributions:
                assignment_parts = []
                for i, b in enumerate(living_blockers):
                    amt = min_per_blocker[i] + dist[i]
                    if amt > 0:
                        assignment_parts.append(f"{b.card_id}:{amt}")
                player_amt = dist[-1]
                if player_amt > 0:
                    assignment_parts.append(f"player:{group.defender.player_id}:{player_amt}")
                action_str = f"assign-damage:{attacker_id}->" + ",".join(assignment_parts)
                actions.append(action_str)
                if len(actions) >= 200:
                    break
        else:
            # No trample: distribute power among blockers, each >= 0
            n_targets = len(living_blockers)
            distributions = self._integer_partitions(power, n_targets)
            for dist in distributions:
                assignment_parts = []
                for i, b in enumerate(living_blockers):
                    if dist[i] > 0:
                        assignment_parts.append(f"{b.card_id}:{dist[i]}")
                if not assignment_parts:
                    # All zero — skip (power is 0 case)
                    assignment_parts.append(f"{living_blockers[0].card_id}:0")
                action_str = f"assign-damage:{attacker_id}->" + ",".join(assignment_parts)
                actions.append(action_str)
                if len(actions) >= 200:
                    break

        return list(dict.fromkeys(actions))  # deduplicate preserving order

    @staticmethod
    def _integer_partitions(total: int, num_buckets: int) -> List[List[int]]:
        """Generate all ways to distribute `total` into `num_buckets` non-negative integers."""
        if num_buckets <= 0:
            return [[]] if total == 0 else []
        if num_buckets == 1:
            return [[total]]
        results: List[List[int]] = []

        def _backtrack(remaining: int, buckets_left: int, current: List[int]) -> None:
            if len(results) >= 200:
                return
            if buckets_left == 1:
                results.append(current + [remaining])
                return
            for i in range(remaining + 1):
                _backtrack(remaining - i, buckets_left - 1, current + [i])

        _backtrack(total, num_buckets, [])
        return results

    def find_card(self, card_id: int) -> Optional[Card]:
        for player in self.players:
            for zone in player.zones.values():
                for card in zone:
                    if card.card_id == card_id:
                        return card
        for card in self.stack_zone:
            if card.card_id == card_id:
                return card
        return None

    def finish(self, winner_player_id: int) -> None:
        if self._game_over:
            return
        self._game_over = True
        self._winner_id = winner_player_id
        self._queue_event(Event(EventType.GAME_FINISHED, {"winner": winner_player_id}))
        self._drain_events()

    @property
    def winner(self) -> Optional[int]:
        return self._winner_id

    def _generate_attack_actions(self, attackers: List[Card]) -> List[str]:
        actions: List[str] = []
        if not attackers:
            return actions
        if len(attackers) <= 3:
            for count in range(1, len(attackers) + 1):
                for subset in combinations(attackers, count):
                    ids = ",".join(str(card.card_id) for card in subset)
                    actions.append(f"attack:{ids}")
        else:
            for card in attackers:
                actions.append(f"attack:{card.card_id}")
            ids = ",".join(str(card.card_id) for card in attackers)
            actions.append(f"attack:{ids}")
        return actions

    def _generate_block_actions(self, blockers: List[Card]) -> List[str]:
        actions: List[str] = []
        groups = [group for group in self.combat.groups() if not group.blockers]
        if not groups or not blockers:
            return actions

        max_blockers_per_attacker = min(5, len(blockers))

        def backtrack(idx: int, available: List[Card], assignment: Dict[int, List[Card]]) -> None:
            if idx == len(groups):
                if assignment:
                    parts = []
                    for attacker_id, blockers_list in assignment.items():
                        ids = ",".join(str(card.card_id) for card in blockers_list)
                        parts.append(f"{attacker_id}->{ids}")
                    actions.append("block:" + ";".join(parts))
                return

            group = groups[idx]
            attacker = group.attacker

            # Option to skip blocking this attacker
            backtrack(idx + 1, available, assignment)

            for count in range(1, min(max_blockers_per_attacker, len(available)) + 1):
                for subset in combinations(available, count):
                    assignment[attacker.card_id] = list(subset)
                    remaining = [c for c in available if c not in subset]
                    backtrack(idx + 1, remaining, assignment)
                    assignment.pop(attacker.card_id, None)

        backtrack(0, blockers, {})
        return actions

    def can_play_land(self) -> bool:
        return self._land_plays_remaining > 0

    def register_land_play(self) -> None:
        if self._land_plays_remaining <= 0:
            raise ValueError("No remaining land plays this turn")
        self._land_plays_remaining -= 1

    def _set_priority(self, player_id: int) -> None:
        self._priority_player_id = player_id
        for player in self.players:
            if player.player_id == player_id:
                player.grant_priority()
            else:
                player.reset_priority()

    def _register_action(self, player_id: int) -> None:
        self._priority_passes = 0
        self._set_priority(player_id)

    def _can_cast_card(
        self, card: Card, player: Player, phase: PhaseType, mana_pool: Optional[ManaPool] = None
    ) -> bool:
        if card.is_land():
            return False
        cost = ManaCost.parse(card.mana_cost)
        # For X costs, check only the non-X portion (X=0 is legal)
        if cost.x_count > 0:
            cost = ManaCost(generic=cost.generic, colored=dict(cost.colored))
        pool = mana_pool if mana_pool is not None else player.mana_pool
        if not pool.can_pay(cost):
            if not can_generate_cost(player, cost):
                return False
        if card.is_type("Instant") or card.has_keyword("FLASH"):
            return True

        if player.player_id != self._active_player_id:
            return False
        if phase in {PhaseType.MAIN_PRECOMBAT, PhaseType.MAIN_POSTCOMBAT} and len(self.stack) == 0:
            return True
        return False

    def _can_cast_flashback(self, card: Card, player: Player, phase: PhaseType) -> bool:
        """Check if a card in the graveyard can be cast with flashback."""
        if card.flashback_cost is None:
            return False
        cost = ManaCost.parse(card.flashback_cost)
        if not player.mana_pool.can_pay(cost):
            if not can_generate_cost(player, cost):
                return False
        # Instants/Flash can be cast anytime
        if card.is_type("Instant") or card.has_keyword("FLASH"):
            return True
        # Sorceries: only during main phases with empty stack by active player
        if player.player_id != self._active_player_id:
            return False
        if phase in {PhaseType.MAIN_PRECOMBAT, PhaseType.MAIN_POSTCOMBAT} and len(self.stack) == 0:
            return True
        return False


@dataclass
class GameContext:
    """Simple wrapper bundling active game data for agents."""

    game: Game

    def observation(self) -> dict[str, object]:
        return self.game.serialize()
