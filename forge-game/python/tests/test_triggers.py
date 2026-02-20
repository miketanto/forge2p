"""Tests for Sprint 2 W1: expanded events and trigger cards."""

import pytest
from forge2p.card import Card
from forge2p.events import Event, EventType
from forge2p.trigger import Trigger
from forge2p.zone import ZoneType

from .helpers import build_game, advance_to_phase
from forge2p.phase import PhaseType


# ---------------------------------------------------------------------------
# Helper: capture events of a given type via a trigger
# ---------------------------------------------------------------------------

def capture_events(game, event_type):
    """Register a trigger that records dispatched events. Returns the list."""
    captured = []
    trigger = Trigger(
        event_type=event_type,
        condition=lambda e: True,
        effect=lambda e: captured.append(e),
        description=f"capture-{event_type.name}",
    )
    game.trigger_handler.register(trigger)
    return captured


# ---------------------------------------------------------------------------
# Phase 1: Expanded EventType enum
# ---------------------------------------------------------------------------

class TestExpandedEventTypes:
    """Verify the 10 new EventTypes exist."""

    @pytest.mark.parametrize("event_name", [
        "CREATURE_ENTERS",
        "CREATURE_DIES",
        "PERMANENT_LEAVES",
        "DAMAGE_DEALT",
        "LIFE_GAINED",
        "LIFE_LOST",
        "LAND_PLAYED",
        "NONCREATURE_CAST",
        "ATTACK_DECLARED",
        "COMBAT_DAMAGE_DEALT",
    ])
    def test_new_event_type_exists(self, event_name):
        """Each new EventType should be accessible by name."""
        event_type = EventType[event_name]
        assert event_type is not None
        assert event_type.name == event_name

    def test_original_event_types_still_exist(self):
        """Original 6 EventTypes should still be present."""
        for name in ["CARD_MOVED", "CARD_CAST", "PHASE_CHANGED",
                      "TURN_CHANGED", "GAME_STARTED", "GAME_FINISHED"]:
            assert EventType[name] is not None

    def test_total_event_type_count(self):
        """Should have 16 total EventTypes (6 original + 10 new)."""
        assert len(EventType) == 16


# ---------------------------------------------------------------------------
# Phase 2: Event emission tests
# ---------------------------------------------------------------------------

class TestCreatureEntersEvent:
    """CREATURE_ENTERS fires when a creature enters the battlefield."""

    def test_creature_enters_fires(self):
        game = build_game()
        captured = capture_events(game, EventType.CREATURE_ENTERS)
        p1 = game.players[0]
        creature = Card(card_id=9001, name="Test Bear", owner_id=p1.player_id,
                        types=["CREATURE"], power=2, toughness=2)
        bf = p1.zone(ZoneType.BATTLEFIELD)
        hand = p1.zone(ZoneType.HAND)
        hand.add(creature)
        game.action.change_zone(creature, bf, cause="test")
        assert len(captured) == 1
        assert captured[0].payload["card_id"] == 9001
        assert captured[0].payload["card_name"] == "Test Bear"
        assert captured[0].payload["controller_id"] == p1.player_id

    def test_creature_enters_not_for_noncreature(self):
        game = build_game()
        captured = capture_events(game, EventType.CREATURE_ENTERS)
        p1 = game.players[0]
        enchantment = Card(card_id=9002, name="Test Enchantment", owner_id=p1.player_id,
                           types=["ENCHANTMENT"])
        bf = p1.zone(ZoneType.BATTLEFIELD)
        hand = p1.zone(ZoneType.HAND)
        hand.add(enchantment)
        game.action.change_zone(enchantment, bf, cause="test")
        assert len(captured) == 0


class TestPermanentLeavesEvent:
    """PERMANENT_LEAVES fires when any permanent leaves the battlefield."""

    def test_permanent_leaves_fires(self):
        game = build_game()
        captured = capture_events(game, EventType.PERMANENT_LEAVES)
        p1 = game.players[0]
        creature = Card(card_id=9003, name="Test Creature", owner_id=p1.player_id,
                        types=["CREATURE"], power=1, toughness=1)
        creature.controller_id = p1.player_id
        bf = p1.zone(ZoneType.BATTLEFIELD)
        bf.add(creature)
        creature.zone = bf
        gy = p1.zone(ZoneType.GRAVEYARD)
        game.action.change_zone(creature, gy, cause="test")
        assert len(captured) == 1
        assert captured[0].payload["card_id"] == 9003
        assert captured[0].payload["destination"] == "GRAVEYARD"

    def test_permanent_leaves_fires_for_exile(self):
        game = build_game()
        captured = capture_events(game, EventType.PERMANENT_LEAVES)
        p1 = game.players[0]
        creature = Card(card_id=9004, name="Test Creature", owner_id=p1.player_id,
                        types=["CREATURE"], power=2, toughness=2)
        creature.controller_id = p1.player_id
        bf = p1.zone(ZoneType.BATTLEFIELD)
        bf.add(creature)
        creature.zone = bf
        exile = p1.zone(ZoneType.EXILE)
        game.action.change_zone(creature, exile, cause="test")
        assert len(captured) == 1
        assert captured[0].payload["destination"] == "EXILE"

    def test_permanent_leaves_not_from_hand(self):
        """Moving from hand to graveyard should NOT emit PERMANENT_LEAVES."""
        game = build_game()
        captured = capture_events(game, EventType.PERMANENT_LEAVES)
        p1 = game.players[0]
        creature = Card(card_id=9005, name="Test Card", owner_id=p1.player_id,
                        types=["CREATURE"], power=1, toughness=1)
        hand = p1.zone(ZoneType.HAND)
        hand.add(creature)
        gy = p1.zone(ZoneType.GRAVEYARD)
        game.action.change_zone(creature, gy, cause="discard")
        assert len(captured) == 0


class TestCreatureDiesEvent:
    """CREATURE_DIES fires when a creature goes from battlefield to graveyard."""

    def test_creature_dies_fires(self):
        game = build_game()
        captured = capture_events(game, EventType.CREATURE_DIES)
        p1 = game.players[0]
        creature = Card(card_id=9010, name="Doomed Bear", owner_id=p1.player_id,
                        types=["CREATURE"], power=2, toughness=2)
        creature.controller_id = p1.player_id
        bf = p1.zone(ZoneType.BATTLEFIELD)
        bf.add(creature)
        creature.zone = bf
        gy = p1.zone(ZoneType.GRAVEYARD)
        game.action.change_zone(creature, gy, cause="lethal")
        assert len(captured) == 1
        assert captured[0].payload["card_id"] == 9010
        assert captured[0].payload["card_name"] == "Doomed Bear"

    def test_creature_dies_not_for_exile(self):
        """Creature exiled from battlefield should NOT fire CREATURE_DIES."""
        game = build_game()
        captured = capture_events(game, EventType.CREATURE_DIES)
        p1 = game.players[0]
        creature = Card(card_id=9011, name="Exiled Creature", owner_id=p1.player_id,
                        types=["CREATURE"], power=1, toughness=1)
        creature.controller_id = p1.player_id
        bf = p1.zone(ZoneType.BATTLEFIELD)
        bf.add(creature)
        creature.zone = bf
        exile = p1.zone(ZoneType.EXILE)
        game.action.change_zone(creature, exile, cause="exile")
        assert len(captured) == 0

    def test_creature_dies_not_for_noncreature(self):
        """Non-creature going to graveyard from battlefield should NOT fire CREATURE_DIES."""
        game = build_game()
        captured = capture_events(game, EventType.CREATURE_DIES)
        p1 = game.players[0]
        enchantment = Card(card_id=9012, name="Dying Enchantment", owner_id=p1.player_id,
                           types=["ENCHANTMENT"])
        enchantment.controller_id = p1.player_id
        bf = p1.zone(ZoneType.BATTLEFIELD)
        bf.add(enchantment)
        enchantment.zone = bf
        gy = p1.zone(ZoneType.GRAVEYARD)
        game.action.change_zone(enchantment, gy, cause="destroy")
        assert len(captured) == 0


class TestLandPlayedEvent:
    """LAND_PLAYED fires when a land is played."""

    def test_land_played_fires(self):
        game = build_game()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        captured = capture_events(game, EventType.LAND_PLAYED)
        p1 = game.players[0]
        land = Card(card_id=9020, name="Forest", owner_id=p1.player_id,
                    types=["LAND"], mana_production="G")
        hand = p1.zone(ZoneType.HAND)
        hand.add(land)
        game.action.play_land(land, p1)
        assert len(captured) == 1
        assert captured[0].payload["card_id"] == 9020
        assert captured[0].payload["card_name"] == "Forest"
        assert captured[0].payload["controller_id"] == p1.player_id

    def test_land_played_not_for_creatures(self):
        """Casting a creature should NOT emit LAND_PLAYED."""
        game = build_game()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        captured = capture_events(game, EventType.LAND_PLAYED)
        p1 = game.players[0]
        creature = Card(card_id=9021, name="Bear", owner_id=p1.player_id,
                        types=["CREATURE"], power=2, toughness=2, mana_cost="1G")
        hand = p1.zone(ZoneType.HAND)
        hand.add(creature)
        # Give player mana to cast
        p1.add_mana("G", 1)
        p1.add_mana("W", 1)  # for generic
        game.action.cast_spell(creature, p1)
        # Should not fire for creature casts
        assert len(captured) == 0


class TestNoncreatureCastEvent:
    """NONCREATURE_CAST fires for non-creature spells."""

    def test_noncreature_cast_fires_for_sorcery(self):
        game = build_game()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        captured = capture_events(game, EventType.NONCREATURE_CAST)
        p1 = game.players[0]
        spell = Card(card_id=9030, name="Divination", owner_id=p1.player_id,
                     types=["SORCERY"], mana_cost="2U")
        hand = p1.zone(ZoneType.HAND)
        hand.add(spell)
        p1.add_mana("U", 1)
        p1.add_mana("W", 2)  # for generic
        game.action.cast_spell(spell, p1)
        assert len(captured) == 1
        assert captured[0].payload["card_id"] == 9030
        assert captured[0].payload["card_name"] == "Divination"
        assert captured[0].payload["controller_id"] == p1.player_id
        assert "SORCERY" in captured[0].payload["card_types"]

    def test_noncreature_cast_fires_for_enchantment(self):
        game = build_game()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        captured = capture_events(game, EventType.NONCREATURE_CAST)
        p1 = game.players[0]
        ench = Card(card_id=9031, name="Test Enchantment", owner_id=p1.player_id,
                    types=["ENCHANTMENT"], mana_cost="W")
        hand = p1.zone(ZoneType.HAND)
        hand.add(ench)
        p1.add_mana("W", 1)
        game.action.cast_spell(ench, p1)
        assert len(captured) == 1
        assert "ENCHANTMENT" in captured[0].payload["card_types"]

    def test_noncreature_cast_not_for_creature(self):
        """Casting a creature should NOT fire NONCREATURE_CAST."""
        game = build_game()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        captured = capture_events(game, EventType.NONCREATURE_CAST)
        p1 = game.players[0]
        creature = Card(card_id=9032, name="Bear", owner_id=p1.player_id,
                        types=["CREATURE"], power=2, toughness=2, mana_cost="1G")
        hand = p1.zone(ZoneType.HAND)
        hand.add(creature)
        p1.add_mana("G", 1)
        p1.add_mana("W", 1)
        game.action.cast_spell(creature, p1)
        assert len(captured) == 0


class TestLifeGainedEvent:
    """LIFE_GAINED fires when a player gains life."""

    def test_life_gained_fires(self):
        game = build_game()
        captured = capture_events(game, EventType.LIFE_GAINED)
        p1 = game.players[0]
        p1.gain_life(3)
        assert len(captured) == 1
        assert captured[0].payload["player_id"] == p1.player_id
        assert captured[0].payload["amount"] == 3
        assert captured[0].payload["new_total"] == p1.life


class TestLifeLostEvent:
    """LIFE_LOST fires when a player loses life."""

    def test_life_lost_fires(self):
        game = build_game()
        captured = capture_events(game, EventType.LIFE_LOST)
        p1 = game.players[0]
        old_life = p1.life
        p1.lose_life(5)
        assert len(captured) == 1
        assert captured[0].payload["player_id"] == p1.player_id
        assert captured[0].payload["amount"] == 5
        assert captured[0].payload["new_total"] == old_life - 5


class TestDamageDealtEvent:
    """DAMAGE_DEALT fires when damage is dealt."""

    def test_combat_damage_to_player(self):
        """Unblocked attacker deals combat damage → DAMAGE_DEALT fires."""
        game = build_game()
        captured = capture_events(game, EventType.DAMAGE_DEALT)
        p1 = game.players[0]
        p2 = game.players[1]
        attacker = Card(card_id=9040, name="Bear", owner_id=p1.player_id,
                        types=["CREATURE"], power=2, toughness=2)
        attacker.controller_id = p1.player_id
        attacker.summoning_sick = False
        bf = p1.zone(ZoneType.BATTLEFIELD)
        bf.add(attacker)
        attacker.zone = bf
        game.action.declare_attackers(p1, p2, [attacker])
        game.action.assign_combat_damage()
        damage_events = [e for e in captured if e.payload.get("is_combat")]
        assert len(damage_events) >= 1
        evt = damage_events[0]
        assert evt.payload["source_id"] == 9040
        assert evt.payload["target_id"] == p2.player_id
        assert evt.payload["target_type"] == "player"
        assert evt.payload["amount"] == 2
        assert evt.payload["is_combat"] is True

    def test_spell_damage_fires(self):
        """Lightning Bolt damage → DAMAGE_DEALT fires with is_combat=False."""
        from forge2p.game_action_util import deal_damage
        game = build_game()
        captured = capture_events(game, EventType.DAMAGE_DEALT)
        p2 = game.players[1]
        # Simulate dealing spell damage through deal_damage helper
        deal_damage(p2, 3, source_id=9999, game=game, is_combat=False)
        assert len(captured) >= 1
        evt = captured[0]
        assert evt.payload["source_id"] == 9999
        assert evt.payload["target_type"] == "player"
        assert evt.payload["amount"] == 3
        assert evt.payload["is_combat"] is False


class TestAttackDeclaredEvent:
    """ATTACK_DECLARED fires for each declared attacker."""

    def test_attack_declared_fires(self):
        game = build_game()
        captured = capture_events(game, EventType.ATTACK_DECLARED)
        p1 = game.players[0]
        p2 = game.players[1]
        attacker = Card(card_id=9050, name="Charging Bear", owner_id=p1.player_id,
                        types=["CREATURE"], power=2, toughness=2)
        attacker.controller_id = p1.player_id
        attacker.summoning_sick = False
        bf = p1.zone(ZoneType.BATTLEFIELD)
        bf.add(attacker)
        attacker.zone = bf
        game.action.declare_attackers(p1, p2, [attacker])
        assert len(captured) == 1
        assert captured[0].payload["card_id"] == 9050
        assert captured[0].payload["card_name"] == "Charging Bear"
        assert captured[0].payload["controller_id"] == p1.player_id
        assert captured[0].payload["defending_player_id"] == p2.player_id

    def test_attack_declared_fires_per_attacker(self):
        game = build_game()
        captured = capture_events(game, EventType.ATTACK_DECLARED)
        p1 = game.players[0]
        p2 = game.players[1]
        a1 = Card(card_id=9051, name="Bear A", owner_id=p1.player_id,
                  types=["CREATURE"], power=2, toughness=2)
        a1.controller_id = p1.player_id
        a1.summoning_sick = False
        a2 = Card(card_id=9052, name="Bear B", owner_id=p1.player_id,
                  types=["CREATURE"], power=3, toughness=3)
        a2.controller_id = p1.player_id
        a2.summoning_sick = False
        bf = p1.zone(ZoneType.BATTLEFIELD)
        for c in [a1, a2]:
            bf.add(c)
            c.zone = bf
        game.action.declare_attackers(p1, p2, [a1, a2])
        assert len(captured) == 2


class TestCombatDamageDealtEvent:
    """COMBAT_DAMAGE_DEALT fires when combat damage hits a player."""

    def test_combat_damage_dealt_fires(self):
        game = build_game()
        captured = capture_events(game, EventType.COMBAT_DAMAGE_DEALT)
        p1 = game.players[0]
        p2 = game.players[1]
        attacker = Card(card_id=9060, name="Slasher", owner_id=p1.player_id,
                        types=["CREATURE"], power=3, toughness=2)
        attacker.controller_id = p1.player_id
        attacker.summoning_sick = False
        bf = p1.zone(ZoneType.BATTLEFIELD)
        bf.add(attacker)
        attacker.zone = bf
        game.action.declare_attackers(p1, p2, [attacker])
        game.action.assign_combat_damage()
        assert len(captured) == 1
        assert captured[0].payload["source_id"] == 9060
        assert captured[0].payload["source_name"] == "Slasher"
        assert captured[0].payload["player_id"] == p2.player_id
        assert captured[0].payload["amount"] == 3

    def test_combat_damage_blocked_no_player_damage(self):
        """Fully blocked attacker should NOT fire COMBAT_DAMAGE_DEALT."""
        game = build_game()
        captured = capture_events(game, EventType.COMBAT_DAMAGE_DEALT)
        p1 = game.players[0]
        p2 = game.players[1]
        attacker = Card(card_id=9061, name="Bear", owner_id=p1.player_id,
                        types=["CREATURE"], power=2, toughness=2)
        attacker.controller_id = p1.player_id
        attacker.summoning_sick = False
        bf1 = p1.zone(ZoneType.BATTLEFIELD)
        bf1.add(attacker)
        attacker.zone = bf1
        blocker = Card(card_id=9062, name="Wall", owner_id=p2.player_id,
                       types=["CREATURE"], power=0, toughness=4)
        blocker.controller_id = p2.player_id
        blocker.summoning_sick = False
        bf2 = p2.zone(ZoneType.BATTLEFIELD)
        bf2.add(blocker)
        blocker.zone = bf2
        game.action.declare_attackers(p1, p2, [attacker])
        game.action.declare_blocker(p2, attacker, blocker)
        game.action.assign_combat_damage()
        assert len(captured) == 0


# ---------------------------------------------------------------------------
# Phase 3: Trigger Test Cards
# ---------------------------------------------------------------------------

class TestSoulWarden:
    """Soul Warden: Whenever a creature enters the battlefield, you gain 1 life."""

    def _setup_soul_warden(self, game, player):
        """Put Soul Warden on player's battlefield and register its triggers."""
        sw = Card(card_id=8001, name="Soul Warden", owner_id=player.player_id,
                  types=["CREATURE"], power=1, toughness=1, mana_cost="W")
        sw.controller_id = player.player_id
        bf = player.zone(ZoneType.BATTLEFIELD)
        hand = player.zone(ZoneType.HAND)
        hand.add(sw)
        game.action.change_zone(sw, bf, cause="resolve-permanent")
        return sw

    def test_gains_life_when_creature_enters(self):
        game = build_game()
        p1 = game.players[0]
        self._setup_soul_warden(game, p1)
        life_before = p1.life
        # Another creature enters
        bear = Card(card_id=8002, name="Bear", owner_id=p1.player_id,
                    types=["CREATURE"], power=2, toughness=2)
        hand = p1.zone(ZoneType.HAND)
        hand.add(bear)
        bf = p1.zone(ZoneType.BATTLEFIELD)
        game.action.change_zone(bear, bf, cause="resolve-permanent")
        assert p1.life == life_before + 1

    def test_gains_life_when_opponent_creature_enters(self):
        game = build_game()
        p1 = game.players[0]
        p2 = game.players[1]
        self._setup_soul_warden(game, p1)
        life_before = p1.life
        # Opponent's creature enters
        opp_bear = Card(card_id=8003, name="Opp Bear", owner_id=p2.player_id,
                        types=["CREATURE"], power=2, toughness=2)
        opp_bear.controller_id = p2.player_id
        hand = p2.zone(ZoneType.HAND)
        hand.add(opp_bear)
        bf = p2.zone(ZoneType.BATTLEFIELD)
        game.action.change_zone(opp_bear, bf, cause="resolve-permanent")
        assert p1.life == life_before + 1

    def test_soul_warden_does_not_trigger_self(self):
        """Soul Warden entering should NOT trigger itself (it must already be on battlefield)."""
        game = build_game()
        p1 = game.players[0]
        life_before = p1.life
        # Soul Warden enters — its triggers are registered AFTER ETB
        self._setup_soul_warden(game, p1)
        # Soul Warden's own entry should not trigger it (it wasn't registered yet)
        assert p1.life == life_before


class TestBloodArtist:
    """Blood Artist: Whenever a creature dies, opponent loses 1 life, you gain 1 life."""

    def _setup_blood_artist(self, game, player):
        ba = Card(card_id=8010, name="Blood Artist", owner_id=player.player_id,
                  types=["CREATURE"], power=0, toughness=1, mana_cost="1B")
        ba.controller_id = player.player_id
        hand = player.zone(ZoneType.HAND)
        hand.add(ba)
        bf = player.zone(ZoneType.BATTLEFIELD)
        game.action.change_zone(ba, bf, cause="resolve-permanent")
        return ba

    def test_creature_dies_drains(self):
        game = build_game()
        p1 = game.players[0]
        p2 = game.players[1]
        self._setup_blood_artist(game, p1)
        p1_life = p1.life
        p2_life = p2.life
        # A creature dies
        doomed = Card(card_id=8011, name="Doomed Bear", owner_id=p1.player_id,
                      types=["CREATURE"], power=2, toughness=2)
        doomed.controller_id = p1.player_id
        bf = p1.zone(ZoneType.BATTLEFIELD)
        bf.add(doomed)
        doomed.zone = bf
        gy = p1.zone(ZoneType.GRAVEYARD)
        game.action.change_zone(doomed, gy, cause="lethal")
        assert p2.life == p2_life - 1  # opponent lost 1
        assert p1.life == p1_life + 1  # you gained 1

    def test_multiple_creatures_die(self):
        game = build_game()
        p1 = game.players[0]
        p2 = game.players[1]
        self._setup_blood_artist(game, p1)
        p2_life = p2.life
        bf = p1.zone(ZoneType.BATTLEFIELD)
        gy = p1.zone(ZoneType.GRAVEYARD)
        for i in range(3):
            c = Card(card_id=8020 + i, name=f"Doomed {i}", owner_id=p1.player_id,
                     types=["CREATURE"], power=1, toughness=1)
            c.controller_id = p1.player_id
            bf.add(c)
            c.zone = bf
            game.action.change_zone(c, gy, cause="lethal")
        assert p2.life == p2_life - 3  # lost 1 per death


class TestFirebrandArcher:
    """Firebrand Archer: Whenever you cast a noncreature spell, deal 1 damage to each opponent."""

    def _setup_firebrand(self, game, player):
        fa = Card(card_id=8030, name="Firebrand Archer", owner_id=player.player_id,
                  types=["CREATURE"], power=2, toughness=1, mana_cost="1R")
        fa.controller_id = player.player_id
        hand = player.zone(ZoneType.HAND)
        hand.add(fa)
        bf = player.zone(ZoneType.BATTLEFIELD)
        game.action.change_zone(fa, bf, cause="resolve-permanent")
        return fa

    def test_noncreature_spell_pings_opponent(self):
        game = build_game()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        p1 = game.players[0]
        p2 = game.players[1]
        self._setup_firebrand(game, p1)
        p2_life = p2.life
        # Cast a sorcery
        spell = Card(card_id=8031, name="Divination", owner_id=p1.player_id,
                     types=["SORCERY"], mana_cost="2U")
        hand = p1.zone(ZoneType.HAND)
        hand.add(spell)
        p1.add_mana("U", 1)
        p1.add_mana("W", 2)
        game.action.cast_spell(spell, p1)
        assert p2.life == p2_life - 1

    def test_creature_spell_no_trigger(self):
        game = build_game()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        p1 = game.players[0]
        p2 = game.players[1]
        self._setup_firebrand(game, p1)
        p2_life = p2.life
        # Cast a creature
        creature = Card(card_id=8032, name="Bear", owner_id=p1.player_id,
                        types=["CREATURE"], power=2, toughness=2, mana_cost="1G")
        hand = p1.zone(ZoneType.HAND)
        hand.add(creature)
        p1.add_mana("G", 1)
        p1.add_mana("W", 1)
        game.action.cast_spell(creature, p1)
        assert p2.life == p2_life  # no damage

    def test_opponent_noncreature_no_trigger(self):
        game = build_game()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        p1 = game.players[0]
        p2 = game.players[1]
        self._setup_firebrand(game, p1)
        p1_life = p1.life
        # Opponent casts a sorcery
        spell = Card(card_id=8033, name="Divination", owner_id=p2.player_id,
                     types=["SORCERY"], mana_cost="2U")
        hand = p2.zone(ZoneType.HAND)
        hand.add(spell)
        p2.add_mana("U", 1)
        p2.add_mana("W", 2)
        game.action.cast_spell(spell, p2)
        assert p1.life == p1_life  # Firebrand only triggers on controller's spells


class TestLTBTrigger:
    """Burglar Rat Variant: When ~ leaves the battlefield, each opponent discards a card."""

    def _setup_ltb_creature(self, game, player):
        brv = Card(card_id=8040, name="Burglar Rat Variant", owner_id=player.player_id,
                   types=["CREATURE"], power=1, toughness=1, mana_cost="1B")
        brv.controller_id = player.player_id
        hand = player.zone(ZoneType.HAND)
        hand.add(brv)
        bf = player.zone(ZoneType.BATTLEFIELD)
        game.action.change_zone(brv, bf, cause="resolve-permanent")
        return brv

    def test_ltb_opponent_discards(self):
        game = build_game()
        p1 = game.players[0]
        p2 = game.players[1]
        brv = self._setup_ltb_creature(game, p1)
        opp_hand_size = len(p2.zone(ZoneType.HAND).cards)
        # Creature leaves battlefield (dies)
        gy = p1.zone(ZoneType.GRAVEYARD)
        game.action.change_zone(brv, gy, cause="destroy")
        assert len(p2.zone(ZoneType.HAND).cards) == opp_hand_size - 1

    def test_ltb_fires_on_exile(self):
        game = build_game()
        p1 = game.players[0]
        p2 = game.players[1]
        brv = self._setup_ltb_creature(game, p1)
        opp_hand_size = len(p2.zone(ZoneType.HAND).cards)
        exile = p1.zone(ZoneType.EXILE)
        game.action.change_zone(brv, exile, cause="exile")
        assert len(p2.zone(ZoneType.HAND).cards) == opp_hand_size - 1

    def test_ltb_fires_on_bounce(self):
        game = build_game()
        p1 = game.players[0]
        p2 = game.players[1]
        brv = self._setup_ltb_creature(game, p1)
        opp_hand_size = len(p2.zone(ZoneType.HAND).cards)
        hand = p1.zone(ZoneType.HAND)
        game.action.change_zone(brv, hand, cause="bounce")
        assert len(p2.zone(ZoneType.HAND).cards) == opp_hand_size - 1


class TestCombatTriggerCards:
    """Battle Rager (attacks trigger) and Shadowmage Infiltrator (combat damage trigger)."""

    def test_attacks_trigger_fires(self):
        game = build_game()
        p1 = game.players[0]
        p2 = game.players[1]
        # Put Battle Rager on battlefield via change_zone to register triggers
        rager = Card(card_id=8050, name="Battle Rager", owner_id=p1.player_id,
                     types=["CREATURE"], power=2, toughness=2, mana_cost="1R")
        rager.controller_id = p1.player_id
        hand = p1.zone(ZoneType.HAND)
        hand.add(rager)
        bf = p1.zone(ZoneType.BATTLEFIELD)
        game.action.change_zone(rager, bf, cause="resolve-permanent")
        rager.summoning_sick = False
        life_before = p1.life
        game.action.declare_attackers(p1, p2, [rager])
        assert p1.life == life_before + 1

    def test_combat_damage_trigger_fires(self):
        game = build_game()
        p1 = game.players[0]
        p2 = game.players[1]
        infiltrator = Card(card_id=8060, name="Shadowmage Infiltrator", owner_id=p1.player_id,
                           types=["CREATURE"], power=1, toughness=3, mana_cost="1UB")
        infiltrator.controller_id = p1.player_id
        hand = p1.zone(ZoneType.HAND)
        hand.add(infiltrator)
        bf = p1.zone(ZoneType.BATTLEFIELD)
        game.action.change_zone(infiltrator, bf, cause="resolve-permanent")
        infiltrator.summoning_sick = False
        hand_before = len(p1.zone(ZoneType.HAND).cards)
        game.action.declare_attackers(p1, p2, [infiltrator])
        game.action.assign_combat_damage()
        assert len(p1.zone(ZoneType.HAND).cards) == hand_before + 1

    def test_combat_damage_blocked_no_draw(self):
        """Blocked creature deals no player damage → no draw trigger."""
        game = build_game()
        p1 = game.players[0]
        p2 = game.players[1]
        infiltrator = Card(card_id=8061, name="Shadowmage Infiltrator", owner_id=p1.player_id,
                           types=["CREATURE"], power=1, toughness=3, mana_cost="1UB")
        infiltrator.controller_id = p1.player_id
        hand = p1.zone(ZoneType.HAND)
        hand.add(infiltrator)
        bf1 = p1.zone(ZoneType.BATTLEFIELD)
        game.action.change_zone(infiltrator, bf1, cause="resolve-permanent")
        infiltrator.summoning_sick = False
        blocker = Card(card_id=8062, name="Wall", owner_id=p2.player_id,
                       types=["CREATURE"], power=0, toughness=5)
        blocker.controller_id = p2.player_id
        blocker.summoning_sick = False
        bf2 = p2.zone(ZoneType.BATTLEFIELD)
        bf2.add(blocker)
        blocker.zone = bf2
        hand_before = len(p1.zone(ZoneType.HAND).cards)
        game.action.declare_attackers(p1, p2, [infiltrator])
        game.action.declare_blocker(p2, infiltrator, blocker)
        game.action.assign_combat_damage()
        assert len(p1.zone(ZoneType.HAND).cards) == hand_before  # no draw
