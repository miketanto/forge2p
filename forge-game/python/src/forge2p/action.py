"""Game action helper methods."""

from __future__ import annotations

from typing import Dict, Iterable, List, Optional, TYPE_CHECKING

from .card import Card
from .combat import CombatState
from .events import Event, EventType
from .game_action_util import (
    ActivatedAbilityContext,
    PermanentContext,
    SpellContext,
    apply_enter_the_battlefield,
    apply_spell_effect,
    build_triggered_abilities,
    deal_damage,
    get_activated_ability,
    get_enchantment_effect,
    get_enter_the_battlefield_effect,
)
from .mana import ManaCost
from .player import Player
from .replacement import ReplacementEffect, ReplacementHandler
from .trigger import Trigger, TriggerHandler
from .zone import MagicStack, Zone, ZoneType

if TYPE_CHECKING:  # pragma: no cover - typing helper
    from .game import Game


class GameAction:
    """Encapsulates commonly invoked state mutations."""

    def __init__(
        self,
        game: "Game",
        stack: MagicStack,
        replacement_handler: ReplacementHandler,
        trigger_handler: TriggerHandler,
        combat_state: CombatState,
    ) -> None:
        self._game = game
        self.stack = stack
        self.replacement_handler = replacement_handler
        self.trigger_handler = trigger_handler
        self.combat_state = combat_state
        self._pending_targets: Dict[int, object] = {}
        self._permanent_triggers: Dict[int, List[Trigger]] = {}
        self._permanent_replacements: Dict[int, List[ReplacementEffect]] = {}
        self._permanent_static_effects: Dict[int, object] = {}
        self._flashback_cards: set[int] = set()  # card IDs cast with flashback

    # ------------------------------------------------------------------
    # Zone Changes

    def change_zone(self, card: Card, destination: Zone, *, cause: Optional[str] = None) -> Card:
        previous_zone = card.zone
        # Check for zone redirect replacements BEFORE moving
        destination = self._check_zone_redirect(card, previous_zone, destination, cause)
        leaving_battlefield = (
            previous_zone is not None and previous_zone.zone_type == ZoneType.BATTLEFIELD
        )
        if leaving_battlefield:
            # Detach auras/equipment and remove static effects immediately,
            # but DEFER trigger unregistration so LTB triggers can fire.
            self._unregister_permanent_static_effect(card.card_id)
            self._detach_auras(card)
        card.move_to(destination)
        controller_id_for_event = card.controller_id or card.owner_id
        event = Event(
            EventType.CARD_MOVED,
            {
                "card_id": card.card_id,
                "from": previous_zone.zone_type.name if previous_zone else None,
                "to": destination.zone_type.name,
                "cause": cause,
                "controller_id": controller_id_for_event,
                "card_types": tuple(card.types) if card.types else (),
            },
        )
        final_event = self.replacement_handler.apply(event)
        self.trigger_handler.dispatch(final_event)

        # Sprint 2 — W1: Fine-grained events after CARD_MOVED
        if leaving_battlefield:
            controller_id = card.controller_id or card.owner_id
            # CREATURE_DIES: battlefield → graveyard for creatures
            if destination.zone_type == ZoneType.GRAVEYARD and card.is_creature():
                self.trigger_handler.dispatch(Event(
                    EventType.CREATURE_DIES,
                    {"card_id": card.card_id, "card_name": card.name, "controller_id": controller_id},
                ))
                # Sprint 2 — W3: Track creature deaths for Morbid
                self._game.creature_died_this_turn = True
            # PERMANENT_LEAVES: any permanent leaving battlefield
            self.trigger_handler.dispatch(Event(
                EventType.PERMANENT_LEAVES,
                {"card_id": card.card_id, "card_name": card.name, "controller_id": controller_id,
                 "destination": destination.zone_type.name},
            ))
            # Now safe to unregister triggers and replacements (after LTB events have fired)
            self._unregister_permanent_triggers(card.card_id)
            self._unregister_permanent_replacements(card.card_id)

        if destination.zone_type == ZoneType.BATTLEFIELD:
            if card.enters_tapped:
                card.tap()
            # Apply self-referencing replacement effects from card_script R: lines
            self._apply_card_script_replacements(card)
            controller_id = card.controller_id or card.owner_id
            # CREATURE_ENTERS: creature entering battlefield
            if card.is_creature() and controller_id is not None:
                self.trigger_handler.dispatch(Event(
                    EventType.CREATURE_ENTERS,
                    {"card_id": card.card_id, "card_name": card.name, "controller_id": controller_id},
                ))
            if controller_id is not None:
                controller = self._game.player(controller_id)
                context = PermanentContext(game=self._game, permanent=card, controller=controller)
                # Stack-based ETB: push onto stack instead of executing immediately
                if self._game._stack_abilities_enabled:
                    etb_handler = get_enter_the_battlefield_effect(card.name)
                    if etb_handler is not None:
                        from .zone import StackObject
                        # Capture context for deferred execution
                        captured_ctx = context
                        captured_handler = etb_handler
                        def _etb_effect(event, _ctx=captured_ctx, _h=captured_handler):
                            _h(_ctx)
                        so = StackObject(
                            object_type="triggered",
                            source_card=card,
                            controller_id=controller_id,
                            effect_fn=_etb_effect,
                            description=f"{card.name} enters the battlefield",
                        )
                        self.stack.push_ability(so)
                else:
                    if apply_enter_the_battlefield(context):
                        self._game.state_based_actions.check()
                triggers = build_triggered_abilities(context)
                if triggers:
                    self._register_permanent_triggers(card.card_id, triggers)
                # Register card_script T: line triggers
                self._register_card_script_triggers(card, controller)
                if card.is_enchantment() or card.is_artifact() or get_enchantment_effect(card.name) is not None:
                    self._register_permanent_static_effect(card, controller)
        return card

    def draw_cards(self, player: Player, count: int = 1) -> List[Card]:
        drawn = player.draw(count)
        for card in drawn:
            self.trigger_handler.dispatch(
                Event(
                    EventType.CARD_MOVED,
                    {
                        "card_id": card.card_id,
                        "from": ZoneType.LIBRARY.name,
                        "to": ZoneType.HAND.name,
                        "cause": "draw",
                    },
                )
            )
        if len(drawn) < count:
            opponents = self._game.opponents(player.player_id)
            if opponents:
                self._game.finish(opponents[0].player_id)
            else:
                self._game.finish(player.player_id)
        self._game.state_based_actions.check()
        return drawn

    # ------------------------------------------------------------------
    # Casting & Resolving

    def cast_spell(self, card: Card, controller: Player, target: Optional[object] = None) -> None:
        hand = controller.zone(ZoneType.HAND)
        if card not in hand.cards:
            raise ValueError("Spell must be in hand to cast")

        self._pending_targets.pop(card.card_id, None)
        valid_targets = self._game.valid_targets(card, controller_id=controller.player_id)
        if card.target_types:
            if target is None:
                raise ValueError(f"{card.name} requires a target")
            if target not in valid_targets:
                raise ValueError("Invalid target for spell")
            self._pending_targets[card.card_id] = target
        elif target is not None:
            raise ValueError("Spell does not accept a target")

        cost = ManaCost.parse(card.mana_cost)

        # X costs: auto-maximize X value based on available mana
        card.x_value = 0
        if cost.x_count > 0:
            # Calculate available mana (pool + untapped lands)
            available = controller.mana_pool.total_mana()
            battlefield = controller.zone(ZoneType.BATTLEFIELD)
            for perm in battlefield:
                if perm.produces_mana() and not perm.tapped:
                    available += len(perm.mana_production or "")
            # Subtract non-X portion of cost
            non_x_cost = cost.generic + sum(cost.colored.values())
            remaining = max(0, available - non_x_cost)
            card.x_value = remaining // cost.x_count
            # Build effective cost with X resolved
            cost = ManaCost(
                generic=cost.generic + card.x_value * cost.x_count,
                colored=dict(cost.colored),
            )

        # Kicker: auto-kick if player can afford base + kicker
        card.was_kicked = False
        if card.kicker_cost:
            kicker = ManaCost.parse(card.kicker_cost)
            combined = ManaCost(
                generic=cost.generic + kicker.generic,
                colored={},
            )
            for sym in set(list(cost.colored.keys()) + list(kicker.colored.keys())):
                combined.colored[sym] = cost.colored.get(sym, 0) + kicker.colored.get(sym, 0)

            # Try to pay combined cost (base + kicker)
            if controller.pay_cost(combined):
                card.was_kicked = True
            elif self._auto_pay_cost(controller, combined) and controller.pay_cost(combined):
                card.was_kicked = True
            else:
                # Fall back to base cost only
                if not controller.pay_cost(cost):
                    if not self._auto_pay_cost(controller, cost):
                        raise ValueError(f"Player {controller.player_id} cannot pay cost {cost} for {card.name}")
                    if not controller.pay_cost(cost):
                        raise ValueError(f"Player {controller.player_id} cannot pay cost {cost} for {card.name}")
        else:
            if not controller.pay_cost(cost):
                if not self._auto_pay_cost(controller, cost):
                    raise ValueError(f"Player {controller.player_id} cannot pay cost {cost} for {card.name}")
                if not controller.pay_cost(cost):
                    raise ValueError(f"Player {controller.player_id} cannot pay cost {cost} for {card.name}")

        card.controller_id = controller.player_id
        self.change_zone(card, self._game.stack_zone, cause="cast")
        self.trigger_handler.dispatch(
            Event(EventType.CARD_CAST, {"card_id": card.card_id, "controller": controller.player_id})
        )
        # Sprint 2 — W1: NONCREATURE_CAST event
        if not card.is_creature():
            self.trigger_handler.dispatch(Event(
                EventType.NONCREATURE_CAST,
                {"card_id": card.card_id, "card_name": card.name,
                 "controller_id": controller.player_id, "card_types": list(card.types)},
            ))
        self._game._register_action(controller.player_id)

    def cast_spell_flashback(self, card: Card, controller: Player, target: Optional[object] = None) -> None:
        """Cast a spell from the graveyard using its flashback cost."""
        if card.flashback_cost is None:
            raise ValueError(f"{card.name} does not have flashback")
        graveyard = controller.zone(ZoneType.GRAVEYARD)
        if card not in graveyard.cards:
            raise ValueError("Card must be in graveyard to cast with flashback")

        self._pending_targets.pop(card.card_id, None)
        valid_targets = self._game.valid_targets(card, controller_id=controller.player_id)
        if card.target_types:
            if target is None:
                raise ValueError(f"{card.name} requires a target")
            if target not in valid_targets:
                raise ValueError("Invalid target for spell")
            self._pending_targets[card.card_id] = target
        elif target is not None:
            raise ValueError("Spell does not accept a target")

        cost = ManaCost.parse(card.flashback_cost)
        if not controller.pay_cost(cost):
            if not self._auto_pay_cost(controller, cost):
                raise ValueError(f"Cannot pay flashback cost {card.flashback_cost} for {card.name}")
            if not controller.pay_cost(cost):
                raise ValueError(f"Cannot pay flashback cost {card.flashback_cost} for {card.name}")

        card.controller_id = controller.player_id
        self._flashback_cards.add(card.card_id)
        self.change_zone(card, self._game.stack_zone, cause="cast-flashback")
        self.trigger_handler.dispatch(
            Event(EventType.CARD_CAST, {"card_id": card.card_id, "controller": controller.player_id})
        )
        self._game._register_action(controller.player_id)

    def play_land(self, card: Card, controller: Player) -> None:
        if not self._game.can_play_land():
            raise ValueError("No available land plays this turn")
        if not card.is_land():
            raise ValueError("Card is not a land")
        hand = controller.zone(ZoneType.HAND)
        if card not in hand.cards:
            raise ValueError("Land must be in hand to play")
        card.controller_id = controller.player_id
        self.change_zone(card, controller.zone(ZoneType.BATTLEFIELD), cause="play-land")
        card.summoning_sick = False
        self._game.register_land_play()
        # Sprint 2 — W1: LAND_PLAYED event
        self.trigger_handler.dispatch(Event(
            EventType.LAND_PLAYED,
            {"card_id": card.card_id, "card_name": card.name, "controller_id": controller.player_id},
        ))
        self._game._register_action(controller.player_id)
        self._game.state_based_actions.check()

    def discard_card(self, card: Card, controller: Player) -> None:
        hand = controller.zone(ZoneType.HAND)
        if card not in hand.cards:
            raise ValueError("Card must be in hand to discard")
        destination = controller.zone(ZoneType.GRAVEYARD)
        self.change_zone(card, destination, cause="discard")
        self._game._register_action(controller.player_id)
        self._game.state_based_actions.check()

    def tap_for_mana(self, card: Card, controller: Player) -> None:
        if card.zone is None or card.zone.zone_type != ZoneType.BATTLEFIELD:
            raise ValueError("Card must be on the battlefield to tap for mana")
        if card.controller_id != controller.player_id:
            raise ValueError("Cannot tap a card you do not control")
        if card.tapped:
            raise ValueError("Card is already tapped")
        if not card.produces_mana():
            raise ValueError("Card has no mana ability")
        card.tap()
        for symbol in card.mana_production or "":
            controller.add_mana(symbol, 1)
        self._game._register_action(controller.player_id)

    def resolve_top_of_stack(self) -> Optional[Card]:
        if len(self.stack) == 0:
            return None
        from .zone import StackObject
        stack_obj = self.stack.pop()

        # Handle activated / triggered abilities
        if stack_obj.object_type in ("activated", "triggered"):
            if stack_obj.effect_fn is not None:
                if stack_obj.object_type == "triggered":
                    # Triggered abilities: pass event (or None for ETB effects)
                    stack_obj.effect_fn(stack_obj.event)
                else:
                    from .game_action_util import ActivatedAbilityContext
                    ctx = ActivatedAbilityContext(
                        game=self._game,
                        source=stack_obj.source_card,
                        controller=self._game.player(stack_obj.controller_id),
                    )
                    stack_obj.effect_fn(ctx, stack_obj.target)
            self._game.state_based_actions.check()
            return None

        # Spell resolution (object_type == "spell")
        card = stack_obj.source_card
        destination: Zone
        controller = self._game.player(card.controller_id or card.owner_id)
        if card.is_creature():
            destination = controller.zone(ZoneType.BATTLEFIELD)
            card.summoning_sick = True
            if card.has_keyword("HASTE"):
                card.summoning_sick = False
            self.change_zone(card, destination, cause="resolve-permanent")
        elif card.is_enchantment() or card.is_artifact():
            destination = controller.zone(ZoneType.BATTLEFIELD)
            card.summoning_sick = False
            # Handle Aura attachment
            if card.is_aura():
                target = self._pending_targets.pop(card.card_id, None)
                if target is not None and isinstance(target, Card):
                    card.attached_to = target.card_id
                    target.attachments.append(card.card_id)
            self.change_zone(card, destination, cause="resolve-permanent")
        else:
            target = self._pending_targets.pop(card.card_id, None)
            # Ward: counter spell if targeting opponent's ward creature
            warded = (
                isinstance(target, Card)
                and target.has_keyword("WARD")
                and target.controller_id != (card.controller_id or card.owner_id)
            )
            if not warded:
                self._resolve_spell_effect(card, target)
            # Flashback spells go to exile after resolving
            if card.card_id in self._flashback_cards:
                self._flashback_cards.discard(card.card_id)
                destination = controller.zone(ZoneType.EXILE)
                self.change_zone(card, destination, cause="resolve-spell-flashback")
            else:
                destination = controller.zone(ZoneType.GRAVEYARD)
                self.change_zone(card, destination, cause="resolve-spell")
        self._game.state_based_actions.check()
        return card

    def activate_ability(
        self,
        card: Card,
        ability_key: str,
        controller: Player,
        target: Optional[object] = None,
    ) -> None:
        template = get_activated_ability(card, ability_key)
        if template is None:
            raise ValueError(f"No ability '{ability_key}' registered for {card.name}")
        if card.zone is None or card.zone.zone_type != ZoneType.BATTLEFIELD:
            raise ValueError("Activated abilities require the permanent to be on the battlefield")
        if card.controller_id not in {None, controller.player_id}:
            raise ValueError("Cannot activate abilities of permanents you do not control")
        if template.cost_tap:
            if card.tapped:
                raise ValueError("Permanent is already tapped")
            if card.is_creature() and card.summoning_sick and not template.is_mana_ability:
                raise ValueError("Creatures with summoning sickness cannot use this ability")
        if template.mana_cost:
            cost = ManaCost.parse(template.mana_cost)
            if not controller.pay_cost(cost):
                if not self._auto_pay_cost(controller, cost):
                    raise ValueError("Unable to pay activated ability cost")
                if not controller.pay_cost(cost):
                    raise ValueError("Unable to pay activated ability cost")
        if template.cost_tap:
            card.tap()
        context = ActivatedAbilityContext(game=self._game, source=card, controller=controller)
        if template.target_type is not None and target is None and not template.target_optional:
            raise ValueError("Ability requires a target")

        # Stack-based abilities: non-mana abilities go on the stack
        if self._game._stack_abilities_enabled and not template.is_mana_ability:
            from .zone import StackObject
            so = StackObject(
                object_type="activated",
                source_card=card,
                controller_id=controller.player_id,
                target=target,
                effect_fn=template.effect,
                description=template.description,
                ability_key=ability_key,
            )
            self.stack.push_ability(so)
            self._game._register_action(controller.player_id)
            return

        template.effect(context, target)
        self._game.state_based_actions.check()
        self._game._register_action(controller.player_id)

    def _register_permanent_triggers(self, card_id: int, triggers: List[Trigger]) -> None:
        if card_id in self._permanent_triggers:
            self._unregister_permanent_triggers(card_id)
        self._permanent_triggers[card_id] = triggers
        for trigger in triggers:
            self.trigger_handler.register(trigger)

    def _unregister_permanent_triggers(self, card_id: int) -> None:
        triggers = self._permanent_triggers.pop(card_id, [])
        for trigger in triggers:
            self.trigger_handler.unregister(trigger)

    def _check_zone_redirect(
        self, card: Card, previous_zone: Optional[Zone], destination: Zone, cause: Optional[str]
    ) -> Zone:
        """Check if any replacement effects redirect this zone change.

        Returns the (possibly redirected) destination zone.
        """
        # Build a pre-move event to check against replacement effects
        controller_id_for_event = card.controller_id or card.owner_id
        event = Event(
            EventType.CARD_MOVED,
            {
                "card_id": card.card_id,
                "from": previous_zone.zone_type.name if previous_zone else None,
                "to": destination.zone_type.name,
                "cause": cause,
                "controller_id": controller_id_for_event,
                "card_types": tuple(card.types) if card.types else (),
            },
        )
        final_event = self.replacement_handler.apply(event)

        # Check if the destination was redirected
        new_dest = final_event.payload.get("to", "")
        if new_dest and new_dest != destination.zone_type.name:
            # Resolve the new destination zone
            try:
                new_zone_type = ZoneType[new_dest]
            except KeyError:
                return destination
            # Find the zone on the card's owner/controller
            owner_id = card.controller_id or card.owner_id
            owner = self._game.player(owner_id)
            return owner.zone(new_zone_type)

        return destination

    def _apply_card_script_replacements(self, card: Card) -> None:
        """Apply self-referencing replacement effects from card_script R: lines.

        Called when a card enters the battlefield. Handles ETB tapped and similar
        self-referencing replacements immediately, and registers all replacement
        effects for future events.
        """
        if card.card_script is None:
            return
        replacements = getattr(card.card_script, 'replacements', ())
        if not replacements:
            return

        from .card_script.replacement_parser import build_replacement_from_parsed

        registered: List[ReplacementEffect] = []
        event = Event(
            EventType.CARD_MOVED,
            {"card_id": card.card_id, "from": "HAND", "to": "BATTLEFIELD"},
        )
        for parsed_repl in replacements:
            effect = build_replacement_from_parsed(parsed_repl, card, game=self._game)
            # Apply self-referencing effects immediately (e.g., ETB tapped)
            if effect.predicate(event):
                effect.handler(event)
            # Register for future events
            self.replacement_handler.add(effect)
            registered.append(effect)

        if registered:
            self._permanent_replacements[card.card_id] = registered

    def _unregister_permanent_replacements(self, card_id: int) -> None:
        """Remove registered replacement effects for a permanent leaving the battlefield."""
        effects = self._permanent_replacements.pop(card_id, [])
        for effect in effects:
            self.replacement_handler.remove(effect)

    def _register_card_script_triggers(self, card: Card, controller: Player) -> None:
        """Register T: line triggers from card_script with the trigger handler.

        Uses AbilityEngine as the effect resolver for DB$ ability strings.
        For self-referencing ETB triggers (ValidCard$ Card.Self), uses CARD_MOVED
        event type so triggers fire for any permanent type (not just creatures).
        """
        if card.card_script is None:
            return
        script_triggers = getattr(card.card_script, 'triggers', ())
        if not script_triggers:
            return

        from .card_script.trigger_parser import (
            ParsedTrigger as TriggerParsedTrigger,
            map_trigger_mode,
            build_trigger_condition,
            build_trigger_effect,
        )
        from .card_script.ability_engine import build_default_engine

        engine = build_default_engine()
        svars = getattr(card.card_script, 'svars', {})

        def effect_resolver(db_string, source_card, game, event):
            engine.resolve_svar(db_string, game, controller, source_card)

        registered: List[Trigger] = []
        self_etb_triggers: List[Trigger] = []

        for pt in script_triggers:
            # Convert parser.ParsedTrigger to trigger_parser format
            full_params = dict(pt.params)
            full_params["Mode"] = pt.mode
            full_params["Execute"] = pt.execute
            if pt.description:
                full_params["TriggerDescription"] = pt.description
            tp = TriggerParsedTrigger(params=full_params)

            event_type = map_trigger_mode(tp)
            # For self-referencing ETB triggers, use CARD_MOVED so it fires
            # for any permanent type (lands, enchantments, artifacts), not just creatures
            valid_card = full_params.get("ValidCard", "")
            is_self_etb = (
                pt.mode == "ChangesZone"
                and full_params.get("Destination", "").lower() == "battlefield"
                and ("Card.Self" in valid_card or "Self" in valid_card.split("."))
            )
            if is_self_etb:
                event_type = EventType.CARD_MOVED

            condition = build_trigger_condition(tp, card)
            effect = build_trigger_effect(tp, svars, card, self._game,
                                          effect_resolver=effect_resolver)
            description = pt.description or ""
            trigger = Trigger(event_type, condition, effect, description)
            self.trigger_handler.register(trigger)
            registered.append(trigger)

            if is_self_etb:
                self_etb_triggers.append(trigger)

        if registered:
            # Merge with any existing triggers for this card
            existing = self._permanent_triggers.get(card.card_id, [])
            self._permanent_triggers[card.card_id] = existing + registered

        # Fire self-referencing ETB triggers immediately (they missed the
        # CARD_MOVED event that was dispatched before registration)
        if self_etb_triggers:
            etb_event = Event(
                EventType.CARD_MOVED,
                {
                    "card_id": card.card_id,
                    "card_name": card.name,
                    "from": "HAND",
                    "to": "BATTLEFIELD",
                    "controller_id": card.controller_id or card.owner_id,
                },
            )
            for trigger in self_etb_triggers:
                if trigger.condition(etb_event):
                    trigger.effect(etb_event)

    def _register_permanent_static_effect(self, card: Card, controller: Player) -> None:
        from .static_effects import BoundStaticEffect
        effect_fn = get_enchantment_effect(card.name)
        if effect_fn is None:
            return
        game = self._game
        bound = BoundStaticEffect(
            apply_fn=lambda: effect_fn(game, card, controller),
            description=f"{card.name} continuous effect",
        )
        self._permanent_static_effects[card.card_id] = bound
        game.static_effects.add(bound)

    def _unregister_permanent_static_effect(self, card_id: int) -> None:
        effect = self._permanent_static_effects.pop(card_id, None)
        if effect is not None:
            try:
                self._game.static_effects.remove(effect)
            except ValueError:
                pass

    def _detach_auras(self, card: Card) -> None:
        """When a permanent leaves the battlefield, handle its attachments.

        Auras go to graveyard. Equipment stays on battlefield unattached.
        """
        for attachment_id in list(card.attachments):
            attachment = self._game.find_card(attachment_id)
            if attachment is None:
                continue
            attachment.attached_to = None
            if attachment.is_aura():
                owner = self._game.player(attachment.owner_id)
                graveyard = owner.zone(ZoneType.GRAVEYARD)
                if attachment.zone is not None and attachment.zone.zone_type == ZoneType.BATTLEFIELD:
                    self.change_zone(attachment, graveyard, cause="aura-detach")
            # Equipment stays on battlefield - just unattach (already done above)
        card.attachments.clear()
        # If this card itself is an attachment, clean up refs on its host
        if card.attached_to is not None:
            host = self._game.find_card(card.attached_to)
            if host is not None and card.card_id in host.attachments:
                host.attachments.remove(card.card_id)
            card.attached_to = None

    # ------------------------------------------------------------------
    # Combat Support

    def declare_attackers(self, controller: Player, defender: Player, attackers: Iterable[Card]) -> None:
        attacker_list = list(attackers)
        for attacker in attacker_list:
            if attacker.controller_id != controller.player_id:
                raise ValueError("Cannot attack with a card you do not control")
            if not attacker.can_attack():
                raise ValueError(f"{attacker.name} cannot attack")
            if not attacker.has_keyword("VIGILANCE"):
                attacker.tap()
            self.combat_state.declare_attacker(attacker, defender)
            # Sprint 2 — W1: ATTACK_DECLARED event
            self.trigger_handler.dispatch(Event(
                EventType.ATTACK_DECLARED,
                {"card_id": attacker.card_id, "card_name": attacker.name,
                 "controller_id": controller.player_id, "defending_player_id": defender.player_id},
            ))
        if attacker_list:
            self._game.set_attacked_this_turn(controller.player_id)
        self._game._register_action(controller.player_id)

    def declare_blocker(self, defender: Player, attacker_card: Card, blocker: Card) -> None:
        if blocker.controller_id != defender.player_id:
            raise ValueError("Blocker must be controlled by defending player")
        if not blocker.can_block():
            raise ValueError(f"{blocker.name} cannot block")
        if not blocker.can_block_attacker(attacker_card):
            raise ValueError(f"{blocker.name} cannot block {attacker_card.name} (Flying)")
        self.combat_state.declare_blocker(attacker_card.card_id, blocker)
        self._game._register_action(defender.player_id)

    def assign_combat_damage(self) -> None:
        # Snapshot life totals to detect combat damage to players
        defender_life_before = {}
        for group in self.combat_state.groups():
            pid = group.defender.player_id
            if pid not in defender_life_before:
                defender_life_before[pid] = group.defender.life

        self.combat_state.assign_combat_damage()

        # Sprint 2 — W1: COMBAT_DAMAGE_DEALT for each attacker that hit a player
        for group in self.combat_state.groups():
            attacker = group.attacker
            defender = group.defender
            before = defender_life_before.get(defender.player_id, defender.life)
            dealt = before - defender.life
            # Reset the "before" for this defender to current life for multi-attacker tracking
            defender_life_before[defender.player_id] = defender.life
            if dealt > 0:
                self.trigger_handler.dispatch(Event(
                    EventType.COMBAT_DAMAGE_DEALT,
                    {"source_id": attacker.card_id, "source_name": attacker.name,
                     "player_id": defender.player_id, "amount": dealt},
                ))

        # Lifelink: gain life equal to damage dealt (approximated as power)
        for group in self.combat_state.groups():
            attacker = group.attacker
            if not attacker.has_keyword("LIFELINK"):
                continue
            cid = attacker.controller_id or attacker.owner_id
            controller = self._game.player(cid)
            attacker_power = max(attacker.power or 0, 0)
            if attacker_power > 0:
                controller.gain_life(attacker_power)

    def cleanup_combat(self) -> None:
        fallen = self.combat_state.remove_dead()
        for card in fallen:
            owner = self._game.player(card.owner_id)
            graveyard = owner.zone(ZoneType.GRAVEYARD)
            self.change_zone(card, graveyard, cause="combat-lethal")
        self._game.state_based_actions.check()

    def _resolve_spell_effect(self, card: Card, target: Optional[object]) -> None:
        controller_id = card.controller_id or card.owner_id
        if controller_id is None:
            raise ValueError("Spell resolution requires a controller")
        controller = self._game.player(controller_id)
        context = SpellContext(game=self._game, source=card, controller=controller)
        applied = apply_spell_effect(context, target)
        if applied:
            return
        if card.name == "Drill Shot" and target is not None:
            deal_damage(target, 3, source_id=card.card_id, game=self._game)
        elif card.name == "Shock" and target is not None:
            deal_damage(target, 2, source_id=card.card_id, game=self._game)
        elif card.name == "Battlegrowth" and isinstance(target, Card):
            target.add_counters("P1P1", 1)
        elif card.name == "Divination":
            self.draw_cards(controller, 2)

    def _auto_pay_cost(self, controller: Player, cost: ManaCost) -> bool:
        pool_snapshot = dict(controller.mana_pool.as_dict())
        colored_deficits: Dict[str, int] = {}
        for symbol, amount in cost.colored.items():
            sym = symbol.upper()
            available = pool_snapshot.get(sym, 0)
            if available >= amount:
                pool_snapshot[sym] = available - amount
            else:
                colored_deficits[sym] = amount - available
                pool_snapshot[sym] = 0

        generic_needed = cost.generic
        remaining_pool_generic = sum(pool_snapshot.values())
        if remaining_pool_generic >= generic_needed:
            generic_needed = 0
        else:
            generic_needed -= remaining_pool_generic

        battlefield = controller.zone(ZoneType.BATTLEFIELD)
        mana_units: List[tuple[Card, str]] = []
        for card in battlefield:
            if card.produces_mana() and not card.tapped:
                for symbol in card.mana_production or "":
                    mana_units.append((card, symbol.upper()))

        tapped_cards: Dict[int, Card] = {}

        def allocate_unit(match_symbol: str | None = None) -> bool:
            for idx, (source_card, produced) in enumerate(mana_units):
                if match_symbol is not None and produced != match_symbol:
                    continue
                mana_units.pop(idx)
                tapped_cards[source_card.card_id] = source_card
                return True
            return False

        for symbol, deficit in colored_deficits.items():
            for _ in range(deficit):
                if not allocate_unit(symbol):
                    return False

        if generic_needed > 0:
            if len(mana_units) < generic_needed:
                return False
            for _ in range(generic_needed):
                card, _ = mana_units.pop(0)
                tapped_cards[card.card_id] = card

        for card in tapped_cards.values():
            card.tap()
            for symbol in card.mana_production or "":
                controller.add_mana(symbol, 1)

        return True

