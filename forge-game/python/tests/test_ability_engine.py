"""Tests for the AbilityEngine and ApiType system (W2 Sprint 3)."""

import pytest

from forge2p.card import Card
from forge2p.card_script.api_types import ApiType
from forge2p.card_script.ability_engine import AbilityEngine, AbilityContext, build_default_engine
from .helpers import build_game


# ---------------------------------------------------------------------------
# Phase 1: ApiType Enum + Dispatch Framework
# ---------------------------------------------------------------------------

class TestApiTypeEnum:
    """Verify the ApiType enum has all required types."""

    REQUIRED_TYPES = [
        "DealDamage", "DamageAll",
        "Pump", "PumpAll",
        "GainLife", "LoseLife",
        "Draw", "Mill", "Discard",
        "Destroy", "DestroyAll",
        "Sacrifice",
        "Counter",
        "Mana",
        "ChangeZone", "ChangeZoneAll",
        "PutCounter", "RemoveCounter",
        "Token",
    ]

    def test_all_required_types_exist(self):
        for name in self.REQUIRED_TYPES:
            assert hasattr(ApiType, name), f"ApiType missing: {name}"

    def test_enum_values_are_strings(self):
        for api_type in ApiType:
            assert isinstance(api_type.value, str)


class TestAbilityEngine:
    """Test the AbilityEngine dispatch framework."""

    def test_register_and_execute_handler(self):
        """Register a dummy handler and verify it is dispatched."""
        engine = AbilityEngine()
        executed = []

        def dummy_handler(ctx: AbilityContext) -> None:
            executed.append(ctx.params)

        engine.register_handler(ApiType.DealDamage, dummy_handler)
        params = {"api_type": "DealDamage", "NumDmg$": "3"}
        engine.execute(params, game=None, controller=None, card=None, target=None)
        assert len(executed) == 1
        assert executed[0]["NumDmg$"] == "3"

    def test_execute_unknown_api_type_raises(self):
        """Executing an unregistered ApiType should raise ValueError."""
        engine = AbilityEngine()
        params = {"api_type": "DealDamage"}
        with pytest.raises(ValueError, match="No handler"):
            engine.execute(params, game=None, controller=None, card=None, target=None)

    def test_execute_invalid_api_type_raises(self):
        """Executing with an invalid api_type string should raise ValueError."""
        engine = AbilityEngine()
        params = {"api_type": "NotARealType"}
        with pytest.raises(ValueError, match="Unknown ApiType"):
            engine.execute(params, game=None, controller=None, card=None, target=None)

    def test_ability_context_fields(self):
        """AbilityContext should hold all required fields."""
        ctx = AbilityContext(
            game="fake_game",
            controller="fake_controller",
            card="fake_card",
            target="fake_target",
            params={"api_type": "Pump", "NumAtt$": "+3"},
        )
        assert ctx.game == "fake_game"
        assert ctx.controller == "fake_controller"
        assert ctx.card == "fake_card"
        assert ctx.target == "fake_target"
        assert ctx.params["NumAtt$"] == "+3"

    def test_default_engine_has_no_handlers(self):
        """A fresh AbilityEngine should start empty."""
        engine = AbilityEngine()
        assert len(engine._handlers) == 0

    def test_register_multiple_handlers(self):
        """Can register multiple handlers for different ApiTypes."""
        engine = AbilityEngine()
        engine.register_handler(ApiType.DealDamage, lambda ctx: None)
        engine.register_handler(ApiType.Pump, lambda ctx: None)
        engine.register_handler(ApiType.GainLife, lambda ctx: None)
        assert len(engine._handlers) == 3


# ---------------------------------------------------------------------------
# Phase 2: Damage Effects
# ---------------------------------------------------------------------------

class TestDealDamageHandler:
    """Test the DealDamage ApiType handler."""

    def _make_creature(self, owner_id: int, name: str = "Bear",
                       power: int = 2, toughness: int = 2) -> Card:
        return Card(card_id=9000, name=name, owner_id=owner_id,
                    types=("Creature",), power=power, toughness=toughness)

    def test_deal_damage_to_creature(self):
        """Lightning Bolt: SP$ DealDamage | NumDmg$ 3 → deal 3 to creature."""
        game = build_game()
        engine = build_default_engine()
        creature = self._make_creature(2)
        p1 = game.players[0]
        bolt = Card(card_id=9001, name="Lightning Bolt", owner_id=1,
                    types=("Instant",), mana_cost="R")

        params = {"api_type": "DealDamage", "NumDmg$": "3", "ValidTgts$": "Any"}
        engine.execute(params, game, p1, bolt, target=creature)
        assert creature.damage_marked == 3

    def test_deal_damage_to_player(self):
        """Lightning Bolt: deal 3 to player."""
        game = build_game()
        engine = build_default_engine()
        p1 = game.players[0]
        p2 = game.players[1]
        bolt = Card(card_id=9001, name="Lightning Bolt", owner_id=1,
                    types=("Instant",), mana_cost="R")

        starting_life = p2.life
        params = {"api_type": "DealDamage", "NumDmg$": "3", "ValidTgts$": "Any"}
        engine.execute(params, game, p1, bolt, target=p2)
        assert p2.life == starting_life - 3

    def test_deal_damage_with_defined_opponent(self):
        """Damage with Defined$ Opponent — deals to opponent."""
        game = build_game()
        engine = build_default_engine()
        p1 = game.players[0]
        p2 = game.players[1]
        source = Card(card_id=9002, name="Shock Effect", owner_id=1,
                      types=("Instant",))

        starting_life = p2.life
        params = {"api_type": "DealDamage", "NumDmg$": "2", "Defined$": "Opponent"}
        engine.execute(params, game, p1, source, target=None)
        assert p2.life == starting_life - 2


class TestDamageAllHandler:
    """Test the DamageAll ApiType handler."""

    def test_damage_all_creatures(self):
        """Deal 2 damage to all creatures."""
        game = build_game()
        engine = build_default_engine()
        p1 = game.players[0]
        p2 = game.players[1]

        # Put creatures on battlefield
        c1 = Card(card_id=9010, name="Bear", owner_id=1,
                  types=("Creature",), power=2, toughness=3)
        c1.controller_id = 1
        from forge2p.zone import ZoneType
        bf1 = p1.zone(ZoneType.BATTLEFIELD)
        bf1.add(c1)

        c2 = Card(card_id=9011, name="Goblin", owner_id=2,
                  types=("Creature",), power=1, toughness=2)
        c2.controller_id = 2
        bf2 = p2.zone(ZoneType.BATTLEFIELD)
        bf2.add(c2)

        source = Card(card_id=9012, name="Pyroclasm", owner_id=1,
                      types=("Sorcery",))

        params = {"api_type": "DamageAll", "NumDmg$": "2", "ValidCards$": "Creature"}
        engine.execute(params, game, p1, source)
        assert c1.damage_marked == 2
        assert c2.damage_marked == 2


# ---------------------------------------------------------------------------
# Phase 3: Pump Effects
# ---------------------------------------------------------------------------

class TestPumpHandler:
    """Test the Pump ApiType handler."""

    def test_pump_target_creature(self):
        """Giant Growth: SP$ Pump | NumAtt$ +3 | NumDef$ +3 → +3/+3 until EOT."""
        game = build_game()
        engine = build_default_engine()
        p1 = game.players[0]
        creature = Card(card_id=9020, name="Bear", owner_id=1,
                        types=("Creature",), power=2, toughness=2)

        params = {"api_type": "Pump", "NumAtt$": "+3", "NumDef$": "+3"}
        engine.execute(params, game, p1, creature, target=creature)

        assert creature.effective_power == 5    # 2 + 3
        assert creature.effective_toughness == 5  # 2 + 3
        # Should use temporary effects (clears at cleanup)
        assert len(creature.temporary_effects) == 1

    def test_pump_with_keyword_grant(self):
        """Pump with KW$ Haste — grants keyword until EOT."""
        game = build_game()
        engine = build_default_engine()
        p1 = game.players[0]
        creature = Card(card_id=9021, name="Bear", owner_id=1,
                        types=("Creature",), power=2, toughness=2)

        params = {"api_type": "Pump", "NumAtt$": "+1", "NumDef$": "+0",
                  "KW$": "Haste"}
        engine.execute(params, game, p1, creature, target=creature)

        assert creature.effective_power == 3
        assert creature.has_keyword("HASTE")

    def test_pump_self_via_defined(self):
        """Pump self: Defined$ Self | NumAtt$ +1 | NumDef$ +1."""
        game = build_game()
        engine = build_default_engine()
        p1 = game.players[0]
        creature = Card(card_id=9022, name="Pumping Creature", owner_id=1,
                        types=("Creature",), power=1, toughness=1)

        params = {"api_type": "Pump", "NumAtt$": "+1", "NumDef$": "+1",
                  "Defined$": "Self"}
        engine.execute(params, game, p1, creature, target=None)

        assert creature.effective_power == 2
        assert creature.effective_toughness == 2


class TestPumpAllHandler:
    """Test the PumpAll ApiType handler."""

    def test_pump_all_your_creatures(self):
        """All your creatures get +1/+0 and haste (Goblin Bushwhacker style)."""
        game = build_game()
        engine = build_default_engine()
        p1 = game.players[0]
        p2 = game.players[1]

        from forge2p.zone import ZoneType
        bf1 = p1.zone(ZoneType.BATTLEFIELD)
        bf2 = p2.zone(ZoneType.BATTLEFIELD)

        c1 = Card(card_id=9030, name="Goblin A", owner_id=1,
                  types=("Creature",), power=1, toughness=1)
        c1.controller_id = 1
        bf1.add(c1)

        c2 = Card(card_id=9031, name="Goblin B", owner_id=1,
                  types=("Creature",), power=2, toughness=1)
        c2.controller_id = 1
        bf1.add(c2)

        opp_creature = Card(card_id=9032, name="Opp Bear", owner_id=2,
                            types=("Creature",), power=2, toughness=2)
        opp_creature.controller_id = 2
        bf2.add(opp_creature)

        source = Card(card_id=9033, name="Bushwhacker", owner_id=1,
                      types=("Creature",), power=1, toughness=1)

        params = {"api_type": "PumpAll", "NumAtt$": "+1", "NumDef$": "+0",
                  "KW$": "Haste", "ValidCards$": "Creature.YouCtrl"}
        engine.execute(params, game, p1, source)

        assert c1.effective_power == 2  # 1 + 1
        assert c2.effective_power == 3  # 2 + 1
        assert c1.has_keyword("HASTE")
        assert c2.has_keyword("HASTE")
        # Opponent's creature should NOT be affected
        assert opp_creature.effective_power == 2
        assert not opp_creature.has_keyword("HASTE")


# ---------------------------------------------------------------------------
# Phase 4: Life + Draw Effects
# ---------------------------------------------------------------------------

class TestGainLifeHandler:
    def test_gain_life_defined_you(self):
        """Soul Warden trigger: DB$ GainLife | Defined$ You | LifeAmount$ 1."""
        game = build_game()
        engine = build_default_engine()
        p1 = game.players[0]
        source = Card(card_id=9040, name="Soul Warden", owner_id=1,
                      types=("Creature",), power=1, toughness=1)

        starting_life = p1.life
        params = {"api_type": "GainLife", "Defined$": "You", "LifeAmount$": "1"}
        engine.execute(params, game, p1, source)
        assert p1.life == starting_life + 1


class TestLoseLifeHandler:
    def test_lose_life_opponent(self):
        """Blood Artist trigger: DB$ LoseLife | Defined$ Opponent | LifeAmount$ 1."""
        game = build_game()
        engine = build_default_engine()
        p1 = game.players[0]
        p2 = game.players[1]
        source = Card(card_id=9041, name="Blood Artist", owner_id=1,
                      types=("Creature",), power=0, toughness=1)

        starting_life = p2.life
        params = {"api_type": "LoseLife", "Defined$": "Opponent", "LifeAmount$": "1"}
        engine.execute(params, game, p1, source)
        assert p2.life == starting_life - 1


class TestDrawHandler:
    def test_draw_2_cards(self):
        """Draw 2 cards effect."""
        game = build_game()
        engine = build_default_engine()
        p1 = game.players[0]
        source = Card(card_id=9042, name="Divination", owner_id=1,
                      types=("Sorcery",))

        from forge2p.zone import ZoneType
        hand_before = len(p1.zone(ZoneType.HAND))
        params = {"api_type": "Draw", "NumCards$": "2", "Defined$": "You"}
        engine.execute(params, game, p1, source)
        assert len(p1.zone(ZoneType.HAND)) == hand_before + 2


class TestMillHandler:
    def test_mill_3_cards(self):
        """Mill 3 cards from library to graveyard."""
        game = build_game()
        engine = build_default_engine()
        p2 = game.players[1]
        p1 = game.players[0]
        source = Card(card_id=9043, name="Thought Scour", owner_id=1,
                      types=("Instant",))

        from forge2p.zone import ZoneType
        lib_before = len(p2.zone(ZoneType.LIBRARY))
        gy_before = len(p2.zone(ZoneType.GRAVEYARD))

        params = {"api_type": "Mill", "NumCards$": "3", "Defined$": "Opponent"}
        engine.execute(params, game, p1, source)

        assert len(p2.zone(ZoneType.LIBRARY)) == lib_before - 3
        assert len(p2.zone(ZoneType.GRAVEYARD)) == gy_before + 3


class TestDiscardHandler:
    def test_discard_1_card(self):
        """Discard 1 card from hand to graveyard."""
        game = build_game()
        engine = build_default_engine()
        p2 = game.players[1]
        p1 = game.players[0]

        from forge2p.zone import ZoneType
        # Ensure opponent has cards in hand
        hand = p2.zone(ZoneType.HAND)
        test_card = Card(card_id=9044, name="Discardable", owner_id=2,
                         types=("Creature",), power=1, toughness=1)
        hand.add(test_card)

        hand_before = len(hand)
        gy_before = len(p2.zone(ZoneType.GRAVEYARD))

        source = Card(card_id=9045, name="Mind Rot", owner_id=1,
                      types=("Sorcery",))
        params = {"api_type": "Discard", "NumCards$": "1", "Defined$": "Opponent"}
        engine.execute(params, game, p1, source)

        assert len(p2.zone(ZoneType.HAND)) == hand_before - 1
        assert len(p2.zone(ZoneType.GRAVEYARD)) == gy_before + 1


# ---------------------------------------------------------------------------
# Phase 5: Destruction + Counter Effects
# ---------------------------------------------------------------------------

class TestDestroyHandler:
    def test_destroy_target_creature(self):
        """Destroy target creature — moves to graveyard."""
        game = build_game()
        engine = build_default_engine()
        p1 = game.players[0]
        p2 = game.players[1]

        from forge2p.zone import ZoneType
        creature = Card(card_id=9050, name="Bear", owner_id=2,
                        types=("Creature",), power=2, toughness=2)
        creature.controller_id = 2
        bf2 = p2.zone(ZoneType.BATTLEFIELD)
        bf2.add(creature)

        source = Card(card_id=9051, name="Murder", owner_id=1,
                      types=("Instant",))
        params = {"api_type": "Destroy", "ValidTgts$": "Creature"}
        engine.execute(params, game, p1, source, target=creature)

        assert creature not in bf2
        assert creature in p2.zone(ZoneType.GRAVEYARD)


class TestDestroyAllHandler:
    def test_wrath_of_god(self):
        """DestroyAll: SP$ DestroyAll | ValidCards$ Creature → wrath."""
        game = build_game()
        engine = build_default_engine()
        p1 = game.players[0]
        p2 = game.players[1]

        from forge2p.zone import ZoneType
        c1 = Card(card_id=9052, name="Bear", owner_id=1,
                  types=("Creature",), power=2, toughness=2)
        c1.controller_id = 1
        p1.zone(ZoneType.BATTLEFIELD).add(c1)

        c2 = Card(card_id=9053, name="Goblin", owner_id=2,
                  types=("Creature",), power=1, toughness=1)
        c2.controller_id = 2
        p2.zone(ZoneType.BATTLEFIELD).add(c2)

        source = Card(card_id=9054, name="Wrath of God", owner_id=1,
                      types=("Sorcery",))
        params = {"api_type": "DestroyAll", "ValidCards$": "Creature"}
        engine.execute(params, game, p1, source)

        assert c1 not in p1.zone(ZoneType.BATTLEFIELD)
        assert c2 not in p2.zone(ZoneType.BATTLEFIELD)
        assert c1 in p1.zone(ZoneType.GRAVEYARD)
        assert c2 in p2.zone(ZoneType.GRAVEYARD)

    def test_destroy_all_opponent_creatures(self):
        """DestroyAll with ValidCards$ Creature.OppCtrl — only opponent's."""
        game = build_game()
        engine = build_default_engine()
        p1 = game.players[0]
        p2 = game.players[1]

        from forge2p.zone import ZoneType
        my_creature = Card(card_id=9055, name="My Bear", owner_id=1,
                           types=("Creature",), power=2, toughness=2)
        my_creature.controller_id = 1
        p1.zone(ZoneType.BATTLEFIELD).add(my_creature)

        opp_creature = Card(card_id=9056, name="Opp Goblin", owner_id=2,
                            types=("Creature",), power=1, toughness=1)
        opp_creature.controller_id = 2
        p2.zone(ZoneType.BATTLEFIELD).add(opp_creature)

        source = Card(card_id=9057, name="Mass Removal", owner_id=1,
                      types=("Sorcery",))
        params = {"api_type": "DestroyAll", "ValidCards$": "Creature.OppCtrl"}
        engine.execute(params, game, p1, source)

        # My creature survives
        assert my_creature in p1.zone(ZoneType.BATTLEFIELD)
        # Opponent's creature destroyed
        assert opp_creature not in p2.zone(ZoneType.BATTLEFIELD)
        assert opp_creature in p2.zone(ZoneType.GRAVEYARD)


class TestSacrificeHandler:
    def test_sacrifice_a_creature(self):
        """Sacrifice a creature."""
        game = build_game()
        engine = build_default_engine()
        p1 = game.players[0]

        from forge2p.zone import ZoneType
        creature = Card(card_id=9060, name="Doomed Creature", owner_id=1,
                        types=("Creature",), power=1, toughness=1)
        creature.controller_id = 1
        p1.zone(ZoneType.BATTLEFIELD).add(creature)

        source = Card(card_id=9061, name="Sac Source", owner_id=1,
                      types=("Sorcery",))
        params = {"api_type": "Sacrifice", "SacValid$": "Creature",
                  "Amount$": "1", "Defined$": "You"}
        engine.execute(params, game, p1, source)

        assert creature not in p1.zone(ZoneType.BATTLEFIELD)
        assert creature in p1.zone(ZoneType.GRAVEYARD)


class TestCounterHandler:
    def test_counter_target_spell(self):
        """Counter target spell — remove from stack to graveyard."""
        game = build_game()
        engine = build_default_engine()
        p1 = game.players[0]

        target_spell = Card(card_id=9070, name="Lightning Bolt", owner_id=2,
                            types=("Instant",), mana_cost="R")
        game.stack.add(target_spell)

        source = Card(card_id=9071, name="Cancel", owner_id=1,
                      types=("Instant",), mana_cost="1UU")
        params = {"api_type": "Counter", "TargetType$": "Spell"}
        engine.execute(params, game, p1, source, target=target_spell)

        assert target_spell not in game.stack
        from forge2p.zone import ZoneType
        assert target_spell in game.players[1].zone(ZoneType.GRAVEYARD)


# ---------------------------------------------------------------------------
# Phase 6: Zone + Mana + Counter Effects
# ---------------------------------------------------------------------------

class TestChangeZoneHandler:
    def test_bounce(self):
        """Bounce: Origin$ Battlefield | Destination$ Hand."""
        game = build_game()
        engine = build_default_engine()
        p1 = game.players[0]
        p2 = game.players[1]

        from forge2p.zone import ZoneType
        creature = Card(card_id=9080, name="Bear", owner_id=2,
                        types=("Creature",), power=2, toughness=2)
        creature.controller_id = 2
        p2.zone(ZoneType.BATTLEFIELD).add(creature)

        source = Card(card_id=9081, name="Unsummon", owner_id=1,
                      types=("Instant",))
        params = {"api_type": "ChangeZone", "Origin$": "Battlefield",
                  "Destination$": "Hand"}
        engine.execute(params, game, p1, source, target=creature)

        assert creature not in p2.zone(ZoneType.BATTLEFIELD)
        assert creature in p2.zone(ZoneType.HAND)

    def test_exile(self):
        """Exile: Origin$ Battlefield | Destination$ Exile."""
        game = build_game()
        engine = build_default_engine()
        p1 = game.players[0]
        p2 = game.players[1]

        from forge2p.zone import ZoneType
        creature = Card(card_id=9082, name="Bear", owner_id=2,
                        types=("Creature",), power=2, toughness=2)
        creature.controller_id = 2
        p2.zone(ZoneType.BATTLEFIELD).add(creature)

        source = Card(card_id=9083, name="Path to Exile", owner_id=1,
                      types=("Instant",))
        params = {"api_type": "ChangeZone", "Origin$": "Battlefield",
                  "Destination$": "Exile"}
        engine.execute(params, game, p1, source, target=creature)

        assert creature not in p2.zone(ZoneType.BATTLEFIELD)
        assert creature in p2.zone(ZoneType.EXILE)

    def test_reanimate(self):
        """Reanimate: Origin$ Graveyard | Destination$ Battlefield."""
        game = build_game()
        engine = build_default_engine()
        p1 = game.players[0]

        from forge2p.zone import ZoneType
        creature = Card(card_id=9084, name="Big Demon", owner_id=1,
                        types=("Creature",), power=5, toughness=5)
        creature.controller_id = 1
        p1.zone(ZoneType.GRAVEYARD).add(creature)

        source = Card(card_id=9085, name="Reanimate", owner_id=1,
                      types=("Sorcery",))
        params = {"api_type": "ChangeZone", "Origin$": "Graveyard",
                  "Destination$": "Battlefield"}
        engine.execute(params, game, p1, source, target=creature)

        assert creature not in p1.zone(ZoneType.GRAVEYARD)
        assert creature in p1.zone(ZoneType.BATTLEFIELD)


class TestManaHandler:
    def test_produce_green_mana(self):
        """Llanowar Elves: AB$ Mana | Cost$ T | Produced$ G."""
        game = build_game()
        engine = build_default_engine()
        p1 = game.players[0]
        source = Card(card_id=9086, name="Llanowar Elves", owner_id=1,
                      types=("Creature",), power=1, toughness=1)

        params = {"api_type": "Mana", "Produced$": "G"}
        engine.execute(params, game, p1, source)

        assert p1.mana_pool.as_dict().get("G", 0) >= 1

    def test_produce_multiple_mana(self):
        """Produce 2 red mana."""
        game = build_game()
        engine = build_default_engine()
        p1 = game.players[0]
        source = Card(card_id=9087, name="Generator", owner_id=1,
                      types=("Artifact",))

        params = {"api_type": "Mana", "Produced$": "R", "Amount$": "2"}
        engine.execute(params, game, p1, source)

        assert p1.mana_pool.as_dict().get("R", 0) >= 2


class TestPutCounterHandler:
    def test_put_two_p1p1_counters(self):
        """Put 2 +1/+1 counters on a creature."""
        game = build_game()
        engine = build_default_engine()
        p1 = game.players[0]
        creature = Card(card_id=9088, name="Bear", owner_id=1,
                        types=("Creature",), power=2, toughness=2)

        params = {"api_type": "PutCounter", "CounterType$": "P1P1",
                  "CounterNum$": "2"}
        engine.execute(params, game, p1, creature, target=creature)

        assert creature.counters.get("P1P1", 0) == 2
        assert creature.effective_power == 4  # 2 + 2
        assert creature.effective_toughness == 4


class TestTokenHandler:
    def test_create_beast_token(self):
        """Create a 3/3 green Beast token."""
        game = build_game()
        engine = build_default_engine()
        p1 = game.players[0]
        source = Card(card_id=9089, name="Beast Within", owner_id=1,
                      types=("Instant",))

        from forge2p.zone import ZoneType
        bf_before = len(p1.zone(ZoneType.BATTLEFIELD))

        params = {"api_type": "Token", "TokenScript$": "g_3_3_beast"}
        engine.execute(params, game, p1, source)

        bf = p1.zone(ZoneType.BATTLEFIELD)
        assert len(bf) == bf_before + 1
        token = bf.cards[-1]
        assert token.is_token
        assert token.power == 3
        assert token.toughness == 3
        assert token.is_creature()


# ---------------------------------------------------------------------------
# Phase 7: Sub-ability Chaining + Cost Parsing
# ---------------------------------------------------------------------------

class TestSubAbilityChaining:
    def test_blood_artist_chain(self):
        """Blood Artist: LoseLife → GainLife via SubAbility$ chaining."""
        game = build_game()
        engine = build_default_engine()
        p1 = game.players[0]
        p2 = game.players[1]
        source = Card(card_id=9090, name="Blood Artist", owner_id=1,
                      types=("Creature",), power=0, toughness=1)

        p1_life_before = p1.life
        p2_life_before = p2.life

        # Simulate: LoseLife on opponent, then SubAbility$ → GainLife for controller
        # The SVar strings Blood Artist uses:
        # SVar:TrigLoseLife:DB$ LoseLife | Defined$ Opponent | LifeAmount$ 1 | SubAbility$ DBGainLife
        # SVar:DBGainLife:DB$ GainLife | Defined$ You | LifeAmount$ 1
        svars = {
            "DBGainLife": "DB$ GainLife | Defined$ You | LifeAmount$ 1",
        }
        params = {
            "api_type": "LoseLife",
            "Defined$": "Opponent",
            "LifeAmount$": "1",
            "SubAbility$": "DBGainLife",
        }
        engine.execute_with_svars(params, game, p1, source, svars=svars)

        assert p2.life == p2_life_before - 1
        assert p1.life == p1_life_before + 1

    def test_resolve_svar_string(self):
        """resolve_svar parses and executes a DB$ string."""
        game = build_game()
        engine = build_default_engine()
        p1 = game.players[0]
        source = Card(card_id=9091, name="Test Source", owner_id=1,
                      types=("Creature",), power=1, toughness=1)

        p1_life_before = p1.life
        engine.resolve_svar(
            "DB$ GainLife | Defined$ You | LifeAmount$ 3",
            game, p1, source,
        )
        assert p1.life == p1_life_before + 3


class TestCostParsing:
    def test_tap_cost(self):
        """Parse Cost$ T → tap cost."""
        from forge2p.card_script.ability_engine import parse_cost_string
        cost = parse_cost_string("T")
        assert cost.tap is True
        assert cost.mana_cost is None
        assert cost.sacrifice_self is False

    def test_mana_cost(self):
        """Parse Cost$ 1 R → 1 generic + 1 red."""
        from forge2p.card_script.ability_engine import parse_cost_string
        cost = parse_cost_string("1 R")
        assert cost.tap is False
        assert cost.mana_cost == "1R"

    def test_tap_plus_mana(self):
        """Parse Cost$ 1 R T → tap + mana."""
        from forge2p.card_script.ability_engine import parse_cost_string
        cost = parse_cost_string("1 R T")
        assert cost.tap is True
        assert cost.mana_cost == "1R"

    def test_sacrifice_self(self):
        """Parse Cost$ Sac<1/CARDNAME> → sacrifice self."""
        from forge2p.card_script.ability_engine import parse_cost_string
        cost = parse_cost_string("Sac<1/CARDNAME>")
        assert cost.sacrifice_self is True
        assert cost.tap is False

    def test_combined_cost(self):
        """Parse Cost$ 2 T Sac<1/CARDNAME> → tap + mana + sac."""
        from forge2p.card_script.ability_engine import parse_cost_string
        cost = parse_cost_string("2 T Sac<1/CARDNAME>")
        assert cost.tap is True
        assert cost.sacrifice_self is True
        assert cost.mana_cost == "2"


# ---------------------------------------------------------------------------
# Phase 8: Targeting + Integration
# ---------------------------------------------------------------------------

class TestValidTgtsFiltering:
    def test_filter_any_includes_creatures_and_players(self):
        """ValidTgts$ Any should include creatures and players."""
        from forge2p.card_script.ability_engine import get_valid_targets
        game = build_game()
        p1 = game.players[0]
        p2 = game.players[1]

        from forge2p.zone import ZoneType
        creature = Card(card_id=9100, name="Bear", owner_id=2,
                        types=("Creature",), power=2, toughness=2)
        creature.controller_id = 2
        p2.zone(ZoneType.BATTLEFIELD).add(creature)

        targets = get_valid_targets(game, p1, "Any")
        assert p1 in targets
        assert p2 in targets
        assert creature in targets

    def test_filter_creature_only(self):
        """ValidTgts$ Creature only returns creatures."""
        from forge2p.card_script.ability_engine import get_valid_targets
        game = build_game()
        p1 = game.players[0]
        p2 = game.players[1]

        from forge2p.zone import ZoneType
        creature = Card(card_id=9101, name="Bear", owner_id=2,
                        types=("Creature",), power=2, toughness=2)
        creature.controller_id = 2
        p2.zone(ZoneType.BATTLEFIELD).add(creature)

        targets = get_valid_targets(game, p1, "Creature")
        assert creature in targets
        assert p1 not in targets
        assert p2 not in targets

    def test_filter_player_only(self):
        """ValidTgts$ Player only returns players."""
        from forge2p.card_script.ability_engine import get_valid_targets
        game = build_game()
        p1 = game.players[0]

        targets = get_valid_targets(game, p1, "Player")
        assert p1 in targets
        assert game.players[1] in targets

    def test_filter_creature_opp_ctrl(self):
        """ValidTgts$ Creature.OppCtrl only returns opponent's creatures."""
        from forge2p.card_script.ability_engine import get_valid_targets
        game = build_game()
        p1 = game.players[0]
        p2 = game.players[1]

        from forge2p.zone import ZoneType
        my_creature = Card(card_id=9102, name="My Bear", owner_id=1,
                           types=("Creature",), power=2, toughness=2)
        my_creature.controller_id = 1
        p1.zone(ZoneType.BATTLEFIELD).add(my_creature)

        opp_creature = Card(card_id=9103, name="Opp Goblin", owner_id=2,
                            types=("Creature",), power=1, toughness=1)
        opp_creature.controller_id = 2
        p2.zone(ZoneType.BATTLEFIELD).add(opp_creature)

        targets = get_valid_targets(game, p1, "Creature.OppCtrl")
        assert opp_creature in targets
        assert my_creature not in targets


class TestScriptBasedResolution:
    def test_script_lightning_bolt_via_engine(self):
        """Execute a Lightning Bolt effect purely through the AbilityEngine."""
        game = build_game()
        engine = build_default_engine()
        p1 = game.players[0]
        p2 = game.players[1]

        bolt = Card(card_id=9110, name="Lightning Bolt", owner_id=1,
                    types=("Instant",), mana_cost="R")

        starting_life = p2.life
        params = {"api_type": "DealDamage", "NumDmg$": "3", "ValidTgts$": "Any"}
        engine.execute(params, game, p1, bolt, target=p2)

        assert p2.life == starting_life - 3

    def test_parse_svar_string(self):
        """_parse_svar_string correctly parses a full ability line."""
        from forge2p.card_script.ability_engine import _parse_svar_string
        result = _parse_svar_string(
            "SP$ DealDamage | ValidTgts$ Any | NumDmg$ 3 | SpellDescription$ deals 3 damage"
        )
        assert result["api_type"] == "DealDamage"
        assert result["ValidTgts$"] == "Any"
        assert result["NumDmg$"] == "3"
        assert result["SpellDescription$"] == "deals 3 damage"
