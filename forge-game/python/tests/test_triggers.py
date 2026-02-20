"""Tests for Sprint 2 W1: expanded events and trigger cards."""

import pytest
from forge2p.events import EventType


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
