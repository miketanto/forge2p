"""Tests for the AbilityEngine and ApiType system (W2 Sprint 3)."""

import pytest

from forge2p.card_script.api_types import ApiType
from forge2p.card_script.ability_engine import AbilityEngine, AbilityContext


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
