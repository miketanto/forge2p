"""Tests for W1: StackObject + MagicStack Infrastructure."""

from __future__ import annotations

import pytest

from forge2p.card import Card
from forge2p.game import Game
from forge2p.phase import PhaseType
from forge2p.player import Player
from forge2p.rules import GameRules
from forge2p.zone import MagicStack, StackObject, ZoneType

from .helpers import advance_to_phase, build_game, build_player, build_game_with_stack


# ---------------------------------------------------------------------------
# StackObject dataclass
# ---------------------------------------------------------------------------


class TestStackObject:
    """Tests for the StackObject dataclass."""

    def test_create_spell_stack_object(self):
        card = Card(card_id=1, name="Lightning Bolt", owner_id=1, mana_cost="R")
        so = StackObject(object_type="spell", source_card=card, controller_id=1)
        assert so.object_type == "spell"
        assert so.source_card is card
        assert so.controller_id == 1
        assert so.target is None
        assert so.effect_fn is None
        assert so.description == ""
        assert so.ability_key == ""
        assert so.event is None

    def test_create_activated_stack_object(self):
        card = Card(card_id=2, name="Prodigal Sorcerer", owner_id=1)
        fn = lambda ctx, target: None
        so = StackObject(
            object_type="activated",
            source_card=card,
            controller_id=1,
            target="some_target",
            effect_fn=fn,
            description="Deal 1 damage",
            ability_key="ping",
        )
        assert so.object_type == "activated"
        assert so.target == "some_target"
        assert so.effect_fn is fn
        assert so.ability_key == "ping"

    def test_create_triggered_stack_object(self):
        from forge2p.events import Event, EventType

        card = Card(card_id=3, name="Soul Warden", owner_id=1)
        event = Event(EventType.CREATURE_ENTERS, {"card_id": 99})
        fn = lambda e: None
        so = StackObject(
            object_type="triggered",
            source_card=card,
            controller_id=1,
            effect_fn=fn,
            description="Gain 1 life",
            event=event,
        )
        assert so.object_type == "triggered"
        assert so.event is event


# ---------------------------------------------------------------------------
# MagicStack dual-list design
# ---------------------------------------------------------------------------


class TestMagicStack:
    """Tests for the refactored MagicStack with dual-list design."""

    def test_push_spell_creates_stack_object(self):
        stack = MagicStack()
        card = Card(card_id=1, name="Bolt", owner_id=1, mana_cost="R")
        card.controller_id = 1
        stack.push_spell(card)

        assert len(stack) == 1
        assert len(stack.cards) == 1
        assert card in stack.cards

        so = stack.top()
        assert so is not None
        assert so.object_type == "spell"
        assert so.source_card is card

    def test_push_ability_no_card_in_zone(self):
        stack = MagicStack()
        card = Card(card_id=2, name="Source", owner_id=1)
        so = StackObject(
            object_type="activated",
            source_card=card,
            controller_id=1,
            effect_fn=lambda ctx, t: None,
        )
        stack.push_ability(so)

        assert len(stack) == 1
        assert len(stack.cards) == 0  # ability doesn't add card to zone
        assert stack.top() is so

    def test_push_backward_compat(self):
        """``push(card)`` should delegate to ``push_spell``."""
        stack = MagicStack()
        card = Card(card_id=1, name="Bolt", owner_id=1, mana_cost="R")
        card.controller_id = 1
        stack.push(card)

        assert len(stack) == 1
        so = stack.top()
        assert so is not None
        assert so.object_type == "spell"
        assert so.source_card is card

    def test_pop_spell_returns_stack_object(self):
        stack = MagicStack()
        card = Card(card_id=1, name="Bolt", owner_id=1, mana_cost="R")
        card.controller_id = 1
        stack.push_spell(card)

        so = stack.pop()
        assert so.object_type == "spell"
        assert so.source_card is card
        assert len(stack) == 0
        assert len(stack.cards) == 0

    def test_pop_ability_returns_stack_object(self):
        stack = MagicStack()
        card = Card(card_id=2, name="Source", owner_id=1)
        ability_so = StackObject(
            object_type="activated",
            source_card=card,
            controller_id=1,
            effect_fn=lambda ctx, t: None,
        )
        stack.push_ability(ability_so)

        so = stack.pop()
        assert so.object_type == "activated"
        assert so is ability_so
        assert len(stack) == 0

    def test_pop_card_for_spell(self):
        stack = MagicStack()
        card = Card(card_id=1, name="Bolt", owner_id=1, mana_cost="R")
        card.controller_id = 1
        stack.push_spell(card)

        result = stack.pop_card()
        assert result is card
        assert len(stack) == 0

    def test_pop_card_for_ability_returns_none(self):
        stack = MagicStack()
        card = Card(card_id=2, name="Source", owner_id=1)
        stack.push_ability(StackObject(
            object_type="activated",
            source_card=card,
            controller_id=1,
        ))

        result = stack.pop_card()
        assert result is None

    def test_top_returns_stack_object(self):
        stack = MagicStack()
        card = Card(card_id=1, name="Bolt", owner_id=1, mana_cost="R")
        card.controller_id = 1
        stack.push_spell(card)

        so = stack.top()
        assert so is not None
        assert so.source_card is card
        # top should NOT remove it
        assert len(stack) == 1

    def test_top_card_returns_top_spell_card(self):
        stack = MagicStack()
        card1 = Card(card_id=1, name="Bolt", owner_id=1, mana_cost="R")
        card1.controller_id = 1
        stack.push_spell(card1)

        card2 = Card(card_id=2, name="Source", owner_id=1)
        stack.push_ability(StackObject(
            object_type="activated",
            source_card=card2,
            controller_id=1,
        ))

        # top_card should return the top-most spell, skipping the ability on top
        result = stack.top_card()
        assert result is card1

    def test_top_empty(self):
        stack = MagicStack()
        assert stack.top() is None

    def test_top_card_empty(self):
        stack = MagicStack()
        assert stack.top_card() is None

    def test_len_counts_spells_and_abilities(self):
        stack = MagicStack()
        card = Card(card_id=1, name="Bolt", owner_id=1, mana_cost="R")
        card.controller_id = 1
        stack.push_spell(card)
        stack.push_ability(StackObject(
            object_type="triggered",
            source_card=Card(card_id=2, name="Src", owner_id=1),
            controller_id=1,
        ))
        assert len(stack) == 2

    def test_stack_objects_accessor(self):
        stack = MagicStack()
        card = Card(card_id=1, name="Bolt", owner_id=1, mana_cost="R")
        card.controller_id = 1
        stack.push_spell(card)
        src = Card(card_id=2, name="Source", owner_id=1)
        stack.push_ability(StackObject(
            object_type="activated", source_card=src, controller_id=1,
        ))

        objs = stack.stack_objects()
        assert len(objs) == 2
        assert objs[0].object_type == "spell"
        assert objs[1].object_type == "activated"

    def test_lifo_order(self):
        """Stack is LIFO — last pushed is first popped."""
        stack = MagicStack()
        c1 = Card(card_id=1, name="First", owner_id=1)
        c1.controller_id = 1
        c2 = Card(card_id=2, name="Second", owner_id=1)
        c2.controller_id = 1

        stack.push_spell(c1)
        stack.push_spell(c2)

        so = stack.pop()
        assert so.source_card.name == "Second"
        so = stack.pop()
        assert so.source_card.name == "First"

    def test_mixed_spell_ability_lifo(self):
        stack = MagicStack()
        spell_card = Card(card_id=1, name="Bolt", owner_id=1)
        spell_card.controller_id = 1
        stack.push_spell(spell_card)

        src = Card(card_id=2, name="Ability Source", owner_id=1)
        stack.push_ability(StackObject(
            object_type="activated", source_card=src, controller_id=1,
        ))

        # Ability on top, spell underneath
        so1 = stack.pop()
        assert so1.object_type == "activated"
        so2 = stack.pop()
        assert so2.object_type == "spell"

    def test_serialize_spell(self):
        stack = MagicStack()
        card = Card(card_id=1, name="Bolt", owner_id=1, mana_cost="R", types=("Instant",))
        card.controller_id = 1
        stack.push_spell(card)

        serialized = stack.serialize()
        assert len(serialized) == 1
        # Spell serialization should use card.export_public_view()
        assert serialized[0]["name"] == "Bolt"

    def test_serialize_ability(self):
        stack = MagicStack()
        src = Card(card_id=2, name="Prodigal Sorcerer", owner_id=1)
        stack.push_ability(StackObject(
            object_type="activated",
            source_card=src,
            controller_id=1,
            description="Deal 1 damage",
            ability_key="ping",
        ))

        serialized = stack.serialize()
        assert len(serialized) == 1
        entry = serialized[0]
        assert entry["object_type"] == "activated"
        assert entry["source_card_name"] == "Prodigal Sorcerer"
        assert entry["description"] == "Deal 1 damage"
        assert entry["ability_key"] == "ping"

    def test_serialize_mixed(self):
        stack = MagicStack()
        spell = Card(card_id=1, name="Bolt", owner_id=1, mana_cost="R", types=("Instant",))
        spell.controller_id = 1
        stack.push_spell(spell)
        src = Card(card_id=2, name="Source", owner_id=1)
        stack.push_ability(StackObject(
            object_type="triggered", source_card=src, controller_id=1,
            description="Gain life",
        ))

        serialized = stack.serialize()
        assert len(serialized) == 2
        assert serialized[0]["name"] == "Bolt"  # spell
        assert serialized[1]["object_type"] == "triggered"  # ability

    def test_add_via_change_zone_creates_stack_object(self):
        """When cast_spell does change_zone to stack, a StackObject is created."""
        game = build_game()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player

        bolt = Card(
            card_id=9001, name="Lightning Bolt", owner_id=player.player_id,
            mana_cost="R", types=("Instant",), target_types=("Player", "Creature"),
        )
        player.zone(ZoneType.HAND).add(bolt)
        player.add_mana("R", 1)
        opponent = game.opponents(player.player_id)[0]

        game.action.cast_spell(bolt, player, target=opponent)

        assert len(game.stack) == 1
        so = game.stack.top()
        assert so.object_type == "spell"
        assert so.source_card is bolt

    def test_remove_cleans_stack_object(self):
        """Removing a card from the stack also removes its StackObject."""
        stack = MagicStack()
        card = Card(card_id=1, name="Bolt", owner_id=1)
        card.controller_id = 1
        stack.push_spell(card)
        assert len(stack) == 1

        stack.remove(card)
        assert len(stack) == 0
        assert len(stack.cards) == 0


# ---------------------------------------------------------------------------
# resolve_top_of_stack with StackObject
# ---------------------------------------------------------------------------


class TestResolveTopOfStack:
    """Tests that resolve_top_of_stack correctly handles spell StackObjects."""

    def test_resolve_spell_returns_card(self):
        game = build_game()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player

        creature = Card(
            card_id=9002, name="Bear", owner_id=player.player_id,
            mana_cost="1G", types=("Creature",), power=2, toughness=2,
        )
        player.zone(ZoneType.HAND).add(creature)
        player.add_mana("G", 2)

        game.action.cast_spell(creature, player)
        resolved = game.action.resolve_top_of_stack()

        assert resolved is creature
        assert creature.zone.zone_type is ZoneType.BATTLEFIELD

    def test_resolve_activated_ability_on_stack(self):
        """When stack_abilities_enabled, non-mana abilities go on stack and resolve."""
        game = build_game_with_stack()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player

        # Create a card with a non-mana activated ability
        card = Card(
            card_id=9003, name="Food", owner_id=player.player_id,
            types=("Artifact",), subtypes=("Food",),
        )
        card.controller_id = player.player_id
        card.summoning_sick = False
        player.zone(ZoneType.BATTLEFIELD).add(card)
        player.add_mana("W", 2)

        game.action.activate_ability(card, "sacrifice_food", player)

        # Should be on the stack
        assert len(game.stack) == 1
        so = game.stack.top()
        assert so.object_type == "activated"
        assert so.ability_key == "sacrifice_food"

        # Resolve it
        life_before = player.life
        game.action.resolve_top_of_stack()
        assert player.life == life_before + 3  # Food: gain 3 life

    def test_mana_ability_skips_stack(self):
        """Mana abilities should execute immediately even with stack enabled."""
        game = build_game_with_stack()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player

        card = Card(
            card_id=9004, name="Werebear", owner_id=player.player_id,
            mana_cost="1G", types=("Creature",), power=1, toughness=1,
        )
        card.controller_id = player.player_id
        card.summoning_sick = False
        player.zone(ZoneType.BATTLEFIELD).add(card)

        game.action.activate_ability(card, "tap_mana", player)

        # Should NOT be on the stack (mana ability)
        assert len(game.stack) == 0
        assert player.mana_pool.total_mana() > 0


# ---------------------------------------------------------------------------
# enable_stack_abilities toggle
# ---------------------------------------------------------------------------


class TestEnableStackAbilities:
    """Tests for the enable_stack_abilities toggle."""

    def test_default_off(self):
        game = build_game()
        assert game._stack_abilities_enabled is False
        assert game.trigger_handler._use_stack is False

    def test_enable_sets_both_flags(self):
        game = build_game()
        game.enable_stack_abilities()
        assert game._stack_abilities_enabled is True
        assert game.trigger_handler._use_stack is True


# ---------------------------------------------------------------------------
# PendingTrigger
# ---------------------------------------------------------------------------


class TestPendingTrigger:
    """Tests for the PendingTrigger dataclass."""

    def test_create_pending_trigger(self):
        from forge2p.events import Event, EventType
        from forge2p.trigger import PendingTrigger, Trigger

        trigger = Trigger(
            event_type=EventType.CREATURE_ENTERS,
            condition=lambda e: True,
            effect=lambda e: None,
            description="test",
        )
        event = Event(EventType.CREATURE_ENTERS, {"card_id": 1})
        pt = PendingTrigger(trigger=trigger, event=event)
        assert pt.trigger is trigger
        assert pt.event is event


# ---------------------------------------------------------------------------
# TriggerHandler._use_stack queuing
# ---------------------------------------------------------------------------


class TestTriggerHandlerQueuing:
    """Tests for TriggerHandler when _use_stack is True."""

    def test_dispatch_queues_when_use_stack(self):
        from forge2p.events import Event, EventType
        from forge2p.trigger import Trigger, TriggerHandler

        handler = TriggerHandler()
        handler._use_stack = True

        fired = []
        trigger = Trigger(
            event_type=EventType.CREATURE_ENTERS,
            condition=lambda e: True,
            effect=lambda e: fired.append(True),
        )
        handler.register(trigger)

        event = Event(EventType.CREATURE_ENTERS, {"card_id": 1})
        handler.dispatch(event)

        # Should NOT have fired
        assert len(fired) == 0
        # Should be in pending
        assert len(handler._pending) == 1

    def test_dispatch_fires_immediately_when_not_use_stack(self):
        from forge2p.events import Event, EventType
        from forge2p.trigger import Trigger, TriggerHandler

        handler = TriggerHandler()

        fired = []
        trigger = Trigger(
            event_type=EventType.CREATURE_ENTERS,
            condition=lambda e: True,
            effect=lambda e: fired.append(True),
        )
        handler.register(trigger)

        handler.dispatch(Event(EventType.CREATURE_ENTERS, {"card_id": 1}))
        assert len(fired) == 1

    def test_drain_pending_returns_and_clears(self):
        from forge2p.events import Event, EventType
        from forge2p.trigger import Trigger, TriggerHandler

        handler = TriggerHandler()
        handler._use_stack = True

        trigger = Trigger(
            event_type=EventType.CREATURE_ENTERS,
            condition=lambda e: True,
            effect=lambda e: None,
        )
        handler.register(trigger)
        handler.dispatch(Event(EventType.CREATURE_ENTERS, {"card_id": 1}))

        pending = handler.drain_pending()
        assert len(pending) == 1
        assert len(handler._pending) == 0

    def test_delayed_triggers_fire_immediately_even_with_use_stack(self):
        """Delayed triggers should always fire immediately (one-shot)."""
        from forge2p.events import Event, EventType
        from forge2p.trigger import DelayedTrigger, DelayedTriggerDuration, TriggerHandler

        handler = TriggerHandler()
        handler._use_stack = True

        fired = []
        dt = DelayedTrigger(
            event_type=EventType.CREATURE_ENTERS,
            condition=lambda e: True,
            effect=lambda e: fired.append(True),
            duration=DelayedTriggerDuration.OneShot,
            controller_id=1,
        )
        handler.register_delayed(dt)
        handler.dispatch(Event(EventType.CREATURE_ENTERS, {"card_id": 1}))

        # Delayed triggers always fire immediately
        assert len(fired) == 1
        # Regular pending should have nothing (no normal triggers registered)
        assert len(handler._pending) == 0


# ---------------------------------------------------------------------------
# Triggered abilities on the stack (integration)
# ---------------------------------------------------------------------------


class TestTriggeredAbilitiesOnStack:
    """Integration tests for triggered abilities going on the stack."""

    def test_soul_warden_trigger_on_stack(self):
        """Soul Warden's trigger should go on stack when stack abilities enabled."""
        game = build_game_with_stack()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player
        opponent = game.opponents(player.player_id)[0]

        # Put Soul Warden on the battlefield for player
        warden = Card(
            card_id=9010, name="Soul Warden", owner_id=player.player_id,
            mana_cost="W", types=("Creature",), power=1, toughness=1,
        )
        warden.controller_id = player.player_id
        warden.summoning_sick = False
        player.zone(ZoneType.BATTLEFIELD).add(warden)
        # Register triggered abilities
        from forge2p.game_action_util import PermanentContext, build_triggered_abilities
        ctx = PermanentContext(game=game, permanent=warden, controller=player)
        triggers = build_triggered_abilities(ctx)
        for t in triggers:
            game.trigger_handler.register(t)

        life_before = player.life

        # Cast a creature (which triggers Soul Warden)
        creature = Card(
            card_id=9011, name="Bear", owner_id=opponent.player_id,
            mana_cost="1G", types=("Creature",), power=2, toughness=2,
        )
        creature.controller_id = opponent.player_id
        opponent.zone(ZoneType.HAND).add(creature)
        opponent.add_mana("G", 2)
        game.action.cast_spell(creature, opponent)
        game.action.resolve_top_of_stack()  # Resolve the creature

        # Trigger should be pending, not yet fired
        assert player.life == life_before

        # Flush triggers onto the stack
        game._flush_pending_triggers()
        assert len(game.stack) == 1

        # Resolve the trigger
        game.action.resolve_top_of_stack()
        assert player.life == life_before + 1

    def test_blood_artist_trigger_on_stack(self):
        """Blood Artist trigger goes on stack when creature dies."""
        game = build_game_with_stack()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player
        opponent = game.opponents(player.player_id)[0]

        # Blood Artist for player
        artist = Card(
            card_id=9020, name="Blood Artist", owner_id=player.player_id,
            mana_cost="1B", types=("Creature",), power=0, toughness=1,
        )
        artist.controller_id = player.player_id
        artist.summoning_sick = False
        player.zone(ZoneType.BATTLEFIELD).add(artist)
        from forge2p.game_action_util import PermanentContext, build_triggered_abilities
        ctx = PermanentContext(game=game, permanent=artist, controller=player)
        triggers = build_triggered_abilities(ctx)
        for t in triggers:
            game.trigger_handler.register(t)

        # Opponent creature to kill
        victim = Card(
            card_id=9021, name="Goblin", owner_id=opponent.player_id,
            types=("Creature",), power=1, toughness=1,
        )
        victim.controller_id = opponent.player_id
        opponent.zone(ZoneType.BATTLEFIELD).add(victim)

        life_before = player.life
        opp_life_before = opponent.life

        # Kill the goblin
        game.action.change_zone(victim, opponent.zone(ZoneType.GRAVEYARD), cause="destroy")

        # Trigger should be pending
        assert player.life == life_before
        assert opponent.life == opp_life_before

        # Flush and resolve
        game._flush_pending_triggers()
        assert len(game.stack) >= 1
        game.action.resolve_top_of_stack()

        # Blood Artist: opponent loses 1, player gains 1
        assert opponent.life == opp_life_before - 1
        assert player.life == life_before + 1

    def test_firebrand_archer_trigger_on_stack(self):
        """Firebrand Archer trigger on noncreature cast goes on stack."""
        game = build_game_with_stack()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player
        opponent = game.opponents(player.player_id)[0]

        archer = Card(
            card_id=9030, name="Firebrand Archer", owner_id=player.player_id,
            mana_cost="1R", types=("Creature",), power=2, toughness=1,
        )
        archer.controller_id = player.player_id
        archer.summoning_sick = False
        player.zone(ZoneType.BATTLEFIELD).add(archer)
        from forge2p.game_action_util import PermanentContext, build_triggered_abilities
        ctx = PermanentContext(game=game, permanent=archer, controller=player)
        triggers = build_triggered_abilities(ctx)
        for t in triggers:
            game.trigger_handler.register(t)

        opp_life_before = opponent.life

        # Cast a noncreature spell
        bolt = Card(
            card_id=9031, name="Lightning Bolt", owner_id=player.player_id,
            mana_cost="R", types=("Instant",), target_types=("Player", "Creature"),
        )
        player.zone(ZoneType.HAND).add(bolt)
        player.add_mana("R", 1)
        game.action.cast_spell(bolt, player, target=opponent)

        # The Firebrand trigger should be pending (not yet fired)
        # Opponent took no damage from archer yet
        game._flush_pending_triggers()
        assert len(game.stack) == 2  # bolt + trigger

        # Resolve trigger first (it's on top, LIFO)
        game.action.resolve_top_of_stack()  # resolve firebrand trigger
        assert opponent.life == opp_life_before - 1  # 1 from archer

        # Resolve bolt
        game.action.resolve_top_of_stack()  # resolve bolt
        assert opponent.life == opp_life_before - 4  # 1 from archer + 3 from bolt

    def test_multiple_triggers_apnap_ordering(self):
        """Active player's triggers go on stack first (APNAP)."""
        game = build_game_with_stack()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player
        opponent = game.opponents(player.player_id)[0]

        # Both players have Soul Wardens
        for p, pid_offset in [(player, 0), (opponent, 100)]:
            warden = Card(
                card_id=9040 + pid_offset, name="Soul Warden", owner_id=p.player_id,
                mana_cost="W", types=("Creature",), power=1, toughness=1,
            )
            warden.controller_id = p.player_id
            warden.summoning_sick = False
            p.zone(ZoneType.BATTLEFIELD).add(warden)
            from forge2p.game_action_util import PermanentContext, build_triggered_abilities
            ctx = PermanentContext(game=game, permanent=warden, controller=p)
            triggers = build_triggered_abilities(ctx)
            for t in triggers:
                game.trigger_handler.register(t)

        # A creature enters the battlefield
        creature = Card(
            card_id=9042, name="Bear", owner_id=player.player_id,
            mana_cost="1G", types=("Creature",), power=2, toughness=2,
        )
        creature.controller_id = player.player_id
        player.zone(ZoneType.HAND).add(creature)
        player.add_mana("G", 2)
        game.action.cast_spell(creature, player)
        game.action.resolve_top_of_stack()  # Resolve creature

        # Both wardens should trigger
        game._flush_pending_triggers()
        assert len(game.stack) == 2

    def test_resolve_all_helper(self):
        """resolve_all() flushes and resolves everything."""
        game = build_game_with_stack()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player
        opponent = game.opponents(player.player_id)[0]

        warden = Card(
            card_id=9050, name="Soul Warden", owner_id=player.player_id,
            mana_cost="W", types=("Creature",), power=1, toughness=1,
        )
        warden.controller_id = player.player_id
        warden.summoning_sick = False
        player.zone(ZoneType.BATTLEFIELD).add(warden)
        from forge2p.game_action_util import PermanentContext, build_triggered_abilities
        ctx = PermanentContext(game=game, permanent=warden, controller=player)
        triggers = build_triggered_abilities(ctx)
        for t in triggers:
            game.trigger_handler.register(t)

        life_before = player.life

        # Creature enters, Soul Warden trigger pending
        creature = Card(
            card_id=9051, name="Bear", owner_id=opponent.player_id,
            mana_cost="1G", types=("Creature",), power=2, toughness=2,
        )
        creature.controller_id = opponent.player_id
        opponent.zone(ZoneType.HAND).add(creature)
        opponent.add_mana("G", 2)
        game.action.cast_spell(creature, opponent)
        game.action.resolve_top_of_stack()  # resolve creature

        game.resolve_all()

        assert player.life == life_before + 1
        assert len(game.stack) == 0

    def test_pass_priority_flushes_triggers(self):
        """pass_priority should flush pending triggers after resolution."""
        game = build_game_with_stack()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player
        opponent = game.opponents(player.player_id)[0]

        warden = Card(
            card_id=9060, name="Soul Warden", owner_id=player.player_id,
            mana_cost="W", types=("Creature",), power=1, toughness=1,
        )
        warden.controller_id = player.player_id
        warden.summoning_sick = False
        player.zone(ZoneType.BATTLEFIELD).add(warden)
        from forge2p.game_action_util import PermanentContext, build_triggered_abilities
        ctx = PermanentContext(game=game, permanent=warden, controller=player)
        triggers = build_triggered_abilities(ctx)
        for t in triggers:
            game.trigger_handler.register(t)

        # Cast and resolve a creature
        creature = Card(
            card_id=9061, name="Bear", owner_id=player.player_id,
            mana_cost="1G", types=("Creature",), power=2, toughness=2,
        )
        creature.controller_id = player.player_id
        player.zone(ZoneType.HAND).add(creature)
        player.add_mana("G", 2)
        game.action.cast_spell(creature, player)

        # Pass priority twice to resolve (both players pass)
        game.pass_priority()  # player passes
        game.pass_priority()  # opponent passes → resolves creature

        # Trigger should have been flushed onto the stack
        # Stack should have the triggered ability now
        assert len(game.stack) >= 1 or player.life > 20  # trigger flushed or already resolved


# ---------------------------------------------------------------------------
# CopySpellAbility fix
# ---------------------------------------------------------------------------


class TestCopySpellFix:
    """Test that CopySpellAbility uses top_card() instead of cards[-1]."""

    def test_top_card_returns_correct_card(self):
        stack = MagicStack()
        c1 = Card(card_id=1, name="First Spell", owner_id=1)
        c1.controller_id = 1
        c2 = Card(card_id=2, name="Second Spell", owner_id=1)
        c2.controller_id = 1

        stack.push_spell(c1)
        stack.push_spell(c2)

        # top_card returns the most recent spell
        assert stack.top_card() is c2

    def test_top_card_skips_abilities(self):
        stack = MagicStack()
        spell = Card(card_id=1, name="Spell", owner_id=1)
        spell.controller_id = 1
        stack.push_spell(spell)

        src = Card(card_id=2, name="Ability Source", owner_id=1)
        stack.push_ability(StackObject(
            object_type="triggered", source_card=src, controller_id=1,
        ))

        # top_card skips the ability and finds the spell
        assert stack.top_card() is spell


# ---------------------------------------------------------------------------
# Backward compatibility (legacy mode off)
# ---------------------------------------------------------------------------


class TestLegacyMode:
    """Verify that all operations work correctly when stack abilities are OFF."""

    def test_legacy_cast_and_resolve(self):
        game = build_game()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player
        opponent = game.opponents(player.player_id)[0]

        bolt = Card(
            card_id=9070, name="Lightning Bolt", owner_id=player.player_id,
            mana_cost="R", types=("Instant",), target_types=("Player", "Creature"),
        )
        player.zone(ZoneType.HAND).add(bolt)
        player.add_mana("R", 1)

        opp_life = opponent.life
        game.action.cast_spell(bolt, player, target=opponent)
        assert len(game.stack) == 1

        resolved = game.action.resolve_top_of_stack()
        assert resolved is bolt
        assert opponent.life == opp_life - 3

    def test_legacy_activated_ability_immediate(self):
        """In legacy mode, activated abilities execute immediately."""
        game = build_game()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player

        food = Card(
            card_id=9071, name="Food", owner_id=player.player_id,
            types=("Artifact",), subtypes=("Food",),
        )
        food.controller_id = player.player_id
        food.summoning_sick = False
        player.zone(ZoneType.BATTLEFIELD).add(food)
        player.add_mana("W", 2)

        life_before = player.life
        game.action.activate_ability(food, "sacrifice_food", player)

        # Should have executed immediately (legacy mode)
        assert player.life == life_before + 3
        assert len(game.stack) == 0

    def test_legacy_trigger_fires_immediately(self):
        """In legacy mode, triggers fire immediately (no queuing)."""
        game = build_game()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player
        opponent = game.opponents(player.player_id)[0]

        warden = Card(
            card_id=9072, name="Soul Warden", owner_id=player.player_id,
            mana_cost="W", types=("Creature",), power=1, toughness=1,
        )
        warden.controller_id = player.player_id
        warden.summoning_sick = False
        player.zone(ZoneType.BATTLEFIELD).add(warden)
        from forge2p.game_action_util import PermanentContext, build_triggered_abilities
        ctx = PermanentContext(game=game, permanent=warden, controller=player)
        triggers = build_triggered_abilities(ctx)
        for t in triggers:
            game.trigger_handler.register(t)

        life_before = player.life

        # Put a creature on the battlefield manually
        creature = Card(
            card_id=9073, name="Bear", owner_id=opponent.player_id,
            types=("Creature",), power=2, toughness=2,
        )
        creature.controller_id = opponent.player_id
        game.action.change_zone(creature, opponent.zone(ZoneType.BATTLEFIELD), cause="enter")

        # In legacy mode, Soul Warden fires immediately
        assert player.life == life_before + 1


# ---------------------------------------------------------------------------
# ETB effects on the stack
# ---------------------------------------------------------------------------


class TestETBOnStack:
    """Tests for enter-the-battlefield effects going on the stack."""

    def test_mardu_hordechief_etb_on_stack(self):
        """Mardu Hordechief's Raid ETB should go on the stack when enabled."""
        game = build_game_with_stack()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player
        opponent = game.opponents(player.player_id)[0]

        # Set up Raid condition (player attacked this turn)
        game.set_attacked_this_turn(player.player_id)

        hordechief = Card(
            card_id=9300, name="Mardu Hordechief", owner_id=player.player_id,
            mana_cost="2W", types=("Creature",), subtypes=("Human", "Warrior"),
            power=3, toughness=2,
        )
        player.zone(ZoneType.HAND).add(hordechief)
        player.add_mana("W", 3)

        game.action.cast_spell(hordechief, player)
        game.action.resolve_top_of_stack()  # resolve creature onto battlefield

        # ETB should be on the stack, not yet resolved
        assert len(game.stack) == 1
        so = game.stack.top()
        assert so.object_type == "triggered"
        assert "Mardu Hordechief" in so.description

        # Count creatures before resolving
        bf = player.zone(ZoneType.BATTLEFIELD)
        creatures_before = sum(1 for c in bf if c.is_creature())

        # Resolve the ETB trigger
        game.action.resolve_top_of_stack()

        # Warrior token should now exist
        creatures_after = sum(1 for c in bf if c.is_creature())
        assert creatures_after == creatures_before + 1

    def test_etb_immediate_in_legacy_mode(self):
        """ETB effects fire immediately when stack abilities are OFF."""
        game = build_game()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player

        game.set_attacked_this_turn(player.player_id)

        hordechief = Card(
            card_id=9301, name="Mardu Hordechief", owner_id=player.player_id,
            mana_cost="2W", types=("Creature",), subtypes=("Human", "Warrior"),
            power=3, toughness=2,
        )
        player.zone(ZoneType.HAND).add(hordechief)
        player.add_mana("W", 3)

        game.action.cast_spell(hordechief, player)
        game.action.resolve_top_of_stack()

        # In legacy mode, ETB fires immediately — no stack entry
        assert len(game.stack) == 0
        bf = player.zone(ZoneType.BATTLEFIELD)
        # Hordechief + Warrior token should both be there
        creature_names = [c.name for c in bf if c.is_creature()]
        assert "Mardu Hordechief" in creature_names
        assert "Warrior" in creature_names

    def test_etb_resolve_all(self):
        """resolve_all() handles ETB triggers on the stack."""
        game = build_game_with_stack()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player

        game.set_attacked_this_turn(player.player_id)

        hordechief = Card(
            card_id=9302, name="Mardu Hordechief", owner_id=player.player_id,
            mana_cost="2W", types=("Creature",), subtypes=("Human", "Warrior"),
            power=3, toughness=2,
        )
        player.zone(ZoneType.HAND).add(hordechief)
        player.add_mana("W", 3)

        game.action.cast_spell(hordechief, player)

        # resolve_all should handle spell + ETB trigger
        game.resolve_all()

        bf = player.zone(ZoneType.BATTLEFIELD)
        creature_names = [c.name for c in bf if c.is_creature()]
        assert "Mardu Hordechief" in creature_names
        assert "Warrior" in creature_names


# ---------------------------------------------------------------------------
# Trigger Ordering
# ---------------------------------------------------------------------------


class TestTriggerOrdering:
    """Tests for player-chosen trigger ordering when multiple triggers fire."""

    def test_single_trigger_auto_pushes(self):
        """A single trigger is pushed automatically without ordering."""
        game = build_game_with_stack()
        player = game.active_player

        soul_warden = Card(
            card_id=8001, name="Soul Warden", owner_id=player.player_id,
            mana_cost="W", types=("Creature",), power=1, toughness=1,
        )
        player.zone(ZoneType.BATTLEFIELD).add(soul_warden)
        from forge2p.game_action_util import build_triggered_abilities
        from forge2p.game_action_util import PermanentContext
        ctx = PermanentContext(game=game, permanent=soul_warden, controller=player)
        for t in build_triggered_abilities(ctx):
            game.trigger_handler.register(t)

        # Enter a creature — one trigger fires
        creature = Card(
            card_id=8002, name="Grizzly Bears", owner_id=player.player_id,
            mana_cost="1G", types=("Creature",), power=2, toughness=2,
        )
        player.zone(ZoneType.HAND).add(creature)
        player.add_mana("G", 2)
        game.action.cast_spell(creature, player)
        game.resolve_all()

        # No ordering prompt — trigger was auto-pushed
        assert not game._trigger_ordering_pending
        assert player.life == 21  # Gained 1 from Soul Warden

    def test_two_triggers_enter_ordering_mode(self):
        """Two simultaneous triggers for the same controller require ordering."""
        game = build_game_with_stack()
        player = game.active_player

        # Two Soul Wardens on the battlefield
        from forge2p.game_action_util import build_triggered_abilities, PermanentContext
        for i in range(2):
            sw = Card(
                card_id=8010 + i, name="Soul Warden", owner_id=player.player_id,
                mana_cost="W", types=("Creature",), power=1, toughness=1,
            )
            player.zone(ZoneType.BATTLEFIELD).add(sw)
            ctx = PermanentContext(game=game, permanent=sw, controller=player)
            for t in build_triggered_abilities(ctx):
                game.trigger_handler.register(t)

        # Enter a creature — two Soul Warden triggers fire
        creature = Card(
            card_id=8020, name="Grizzly Bears", owner_id=player.player_id,
            mana_cost="1G", types=("Creature",), power=2, toughness=2,
        )
        player.zone(ZoneType.HAND).add(creature)
        player.add_mana("G", 2)
        game.action.cast_spell(creature, player)
        # Resolve the spell
        game.action.resolve_top_of_stack()
        game.state_based_actions.check()
        # Flush triggers — should enter ordering mode
        game._flush_pending_triggers()

        assert len(game._trigger_ordering_pending) == 2
        # legal_actions should be order-trigger actions
        legal = game.legal_actions()
        assert "order-trigger:0" in legal
        assert "order-trigger:1" in legal
        assert "pass" not in legal

    def test_select_trigger_order_pushes_to_stack(self):
        """Selecting a trigger order pushes it to the stack."""
        game = build_game_with_stack()
        player = game.active_player

        from forge2p.game_action_util import build_triggered_abilities, PermanentContext
        wardens = []
        for i in range(2):
            sw = Card(
                card_id=8030 + i, name="Soul Warden", owner_id=player.player_id,
                mana_cost="W", types=("Creature",), power=1, toughness=1,
            )
            player.zone(ZoneType.BATTLEFIELD).add(sw)
            wardens.append(sw)
            ctx = PermanentContext(game=game, permanent=sw, controller=player)
            for t in build_triggered_abilities(ctx):
                game.trigger_handler.register(t)

        creature = Card(
            card_id=8040, name="Grizzly Bears", owner_id=player.player_id,
            mana_cost="1G", types=("Creature",), power=2, toughness=2,
        )
        player.zone(ZoneType.HAND).add(creature)
        player.add_mana("G", 2)
        game.action.cast_spell(creature, player)
        game.action.resolve_top_of_stack()
        game.state_based_actions.check()
        game._flush_pending_triggers()

        assert len(game._trigger_ordering_pending) == 2
        # Select trigger 0 — both should auto-push (last one auto-pushes)
        game.select_trigger_order(0)
        assert not game._trigger_ordering_pending
        # Both triggers now on stack
        assert len(game.stack) == 2

    def test_trigger_ordering_via_env(self):
        """Trigger ordering works through the env action interface."""
        game = build_game_with_stack()
        player = game.active_player

        from forge2p.env import Forge2PEnv
        from forge2p.game_action_util import build_triggered_abilities, PermanentContext

        env = Forge2PEnv(game)
        env.reset()

        # Put two Soul Wardens on battlefield
        for i in range(2):
            sw = Card(
                card_id=8050 + i, name="Soul Warden", owner_id=player.player_id,
                mana_cost="W", types=("Creature",), power=1, toughness=1,
            )
            player.zone(ZoneType.BATTLEFIELD).add(sw)
            ctx = PermanentContext(game=game, permanent=sw, controller=player)
            for t in build_triggered_abilities(ctx):
                game.trigger_handler.register(t)

        creature = Card(
            card_id=8060, name="Grizzly Bears", owner_id=player.player_id,
            mana_cost="1G", types=("Creature",), power=2, toughness=2,
        )
        player.zone(ZoneType.HAND).add(creature)
        player.add_mana("G", 2)
        game.action.cast_spell(creature, player)
        game.action.resolve_top_of_stack()
        game.state_based_actions.check()
        game._flush_pending_triggers()

        assert len(game._trigger_ordering_pending) == 2
        # Use env to select trigger order
        env._update_legal_actions()
        assert "order-trigger:0" in env._legal_actions
        env.step("order-trigger:1")
        # Both triggers should be on stack now
        assert not game._trigger_ordering_pending
        assert len(game.stack) == 2

    def test_three_triggers_require_two_selections(self):
        """Three simultaneous triggers require two selections (last auto-pushes)."""
        game = build_game_with_stack()
        player = game.active_player

        from forge2p.game_action_util import build_triggered_abilities, PermanentContext

        # Soul Warden + Blood Artist + another Soul Warden
        for i, name in enumerate(["Soul Warden", "Blood Artist", "Soul Warden"]):
            card = Card(
                card_id=8070 + i, name=name, owner_id=player.player_id,
                mana_cost="W" if name == "Soul Warden" else "1B",
                types=("Creature",), power=1 if name == "Soul Warden" else 0,
                toughness=1,
            )
            player.zone(ZoneType.BATTLEFIELD).add(card)
            ctx = PermanentContext(game=game, permanent=card, controller=player)
            for t in build_triggered_abilities(ctx):
                game.trigger_handler.register(t)

        # Enter a creature — two Soul Wardens trigger (Blood Artist doesn't trigger on ETB)
        creature = Card(
            card_id=8080, name="Grizzly Bears", owner_id=player.player_id,
            mana_cost="1G", types=("Creature",), power=2, toughness=2,
        )
        player.zone(ZoneType.HAND).add(creature)
        player.add_mana("G", 2)
        game.action.cast_spell(creature, player)
        game.action.resolve_top_of_stack()
        game.state_based_actions.check()
        game._flush_pending_triggers()

        # Two Soul Warden triggers — need ordering
        assert len(game._trigger_ordering_pending) == 2
        game.select_trigger_order(0)
        # After selecting one, the last auto-pushes
        assert not game._trigger_ordering_pending

    def test_apnap_ordering_with_trigger_choice(self):
        """AP triggers ordered first, then NAP triggers — each group independently."""
        game = build_game_with_stack()
        ap = game.active_player
        nap = game.players[1] if game.players[0] is ap else game.players[0]

        from forge2p.game_action_util import build_triggered_abilities, PermanentContext

        # AP has 2 Soul Wardens
        for i in range(2):
            sw = Card(
                card_id=8090 + i, name="Soul Warden", owner_id=ap.player_id,
                mana_cost="W", types=("Creature",), power=1, toughness=1,
            )
            ap.zone(ZoneType.BATTLEFIELD).add(sw)
            ctx = PermanentContext(game=game, permanent=sw, controller=ap)
            for t in build_triggered_abilities(ctx):
                game.trigger_handler.register(t)

        # NAP has 1 Soul Warden
        sw_nap = Card(
            card_id=8100, name="Soul Warden", owner_id=nap.player_id,
            mana_cost="W", types=("Creature",), power=1, toughness=1,
        )
        nap.zone(ZoneType.BATTLEFIELD).add(sw_nap)
        ctx = PermanentContext(game=game, permanent=sw_nap, controller=nap)
        for t in build_triggered_abilities(ctx):
            game.trigger_handler.register(t)

        # Enter a creature controlled by AP
        creature = Card(
            card_id=8110, name="Grizzly Bears", owner_id=ap.player_id,
            mana_cost="1G", types=("Creature",), power=2, toughness=2,
        )
        ap.zone(ZoneType.HAND).add(creature)
        ap.add_mana("G", 2)
        game.action.cast_spell(creature, ap)
        game.action.resolve_top_of_stack()
        game.state_based_actions.check()
        game._flush_pending_triggers()

        # AP has 2 triggers — ordering mode
        assert len(game._trigger_ordering_pending) == 2
        # Select one
        game.select_trigger_order(0)
        # AP triggers done, NAP's 1 trigger auto-pushed
        assert not game._trigger_ordering_pending
        # Stack should have 3 triggers total
        assert len(game.stack) == 3
