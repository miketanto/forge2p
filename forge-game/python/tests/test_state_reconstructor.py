"""Tests for state_reconstructor: TurnState, TurnActions, reconstruct_turns."""

import pytest

from forge2p.data.arena_id_mapper import ArenaIdMapper
from forge2p.data.card_factory import ReplayCardFactory
from forge2p.data.replay_parser import ReplayGame, ReplayTurn
from forge2p.data.state_reconstructor import (
    TurnState,
    TurnActions,
    TurnSample,
    reconstruct_turns,
)


@pytest.fixture
def mapper(tmp_path) -> ArenaIdMapper:
    """Mapper with sample entries."""
    cache_path = str(tmp_path / "cache.json")
    m = ArenaIdMapper(cache_path)
    m._cache = {
        "95194": {
            "name": "Island",
            "mana_cost": "",
            "cmc": 0.0,
            "type_line": "Basic Land — Island",
            "power": None,
            "toughness": None,
            "colors": [],
            "keywords": [],
            "set": "fdn",
        },
        "93863": {
            "name": "Aegis Turtle",
            "mana_cost": "{U}",
            "cmc": 1.0,
            "type_line": "Creature — Turtle",
            "power": "0",
            "toughness": "5",
            "colors": ["U"],
            "keywords": [],
            "set": "fdn",
        },
        "93757": {
            "name": "Kaito, Cunning Infiltrator",
            "mana_cost": "{1}{U}{B}",
            "cmc": 3.0,
            "type_line": "Legendary Planeswalker — Kaito",
            "power": None,
            "toughness": None,
            "colors": ["U", "B"],
            "keywords": [],
            "set": "fdn",
        },
    }
    return m


@pytest.fixture
def factory(mapper) -> ReplayCardFactory:
    return ReplayCardFactory(mapper, cardsfolder="/nonexistent")


def _make_game() -> ReplayGame:
    """Create a simple test game with 3 turns."""
    game = ReplayGame(
        game_id="test-1-1",
        draft_id="test",
        rank="platinum",
        opp_rank="gold",
        main_colors="UB",
        opp_colors="WU",
        on_play=True,
        won=True,
        num_turns=3,
        num_mulligans=0,
        opening_hand=["Island", "Island", "Aegis Turtle", "Kaito, Cunning Infiltrator"],
    )

    # User turn 1: play Island
    ut1 = ReplayTurn(turn_number=1, is_user_turn=True)
    ut1.lands_played = ["Island"]
    ut1.eot_user_hand = ["Island", "Aegis Turtle", "Kaito, Cunning Infiltrator"]
    ut1.eot_user_hand_count = 3
    ut1.eot_oppo_hand_count = 7
    ut1.eot_user_lands = ["Island"]
    ut1.eot_user_creatures = []
    ut1.eot_user_non_creatures = []
    ut1.eot_oppo_creatures = []
    ut1.eot_oppo_lands = []
    ut1.eot_user_life = 20
    ut1.eot_oppo_life = 20
    game.turns.append(ut1)

    # Oppo turn 1: play a land
    ot1 = ReplayTurn(turn_number=1, is_user_turn=False)
    ot1.lands_played = ["Island"]
    ot1.eot_user_hand = ["Island", "Aegis Turtle", "Kaito, Cunning Infiltrator"]
    ot1.eot_user_hand_count = 3
    ot1.eot_oppo_hand_count = 7
    ot1.eot_user_lands = ["Island"]
    ot1.eot_user_creatures = []
    ot1.eot_user_non_creatures = []
    ot1.eot_oppo_creatures = []
    ot1.eot_oppo_lands = ["Island"]
    ot1.eot_user_life = 20
    ot1.eot_oppo_life = 20
    game.turns.append(ot1)

    # User turn 2: play Island, cast Aegis Turtle
    ut2 = ReplayTurn(turn_number=2, is_user_turn=True)
    ut2.lands_played = ["Island"]
    ut2.creatures_cast = ["Aegis Turtle"]
    ut2.eot_user_hand = ["Kaito, Cunning Infiltrator"]
    ut2.eot_user_hand_count = 1
    ut2.eot_oppo_hand_count = 6
    ut2.eot_user_lands = ["Island", "Island"]
    ut2.eot_user_creatures = ["Aegis Turtle"]
    ut2.eot_user_non_creatures = []
    ut2.eot_oppo_creatures = []
    ut2.eot_oppo_lands = ["Island"]
    ut2.eot_user_life = 20
    ut2.eot_oppo_life = 20
    game.turns.append(ut2)

    # Oppo turn 2: cast a creature, deal 2 damage
    ot2 = ReplayTurn(turn_number=2, is_user_turn=False)
    ot2.eot_user_hand = ["Kaito, Cunning Infiltrator"]
    ot2.eot_user_hand_count = 1
    ot2.eot_oppo_hand_count = 5
    ot2.eot_user_lands = ["Island", "Island"]
    ot2.eot_user_creatures = ["Aegis Turtle"]
    ot2.eot_user_non_creatures = []
    ot2.eot_oppo_creatures = ["Aegis Turtle"]  # opp also has Aegis Turtle
    ot2.eot_oppo_lands = ["Island", "Island"]
    ot2.eot_user_life = 18
    ot2.eot_oppo_life = 20
    game.turns.append(ot2)

    # User turn 3: cast Kaito, attack with Aegis Turtle (unblocked), kill opp creature
    ut3 = ReplayTurn(turn_number=3, is_user_turn=True)
    ut3.non_creatures_cast = ["Kaito, Cunning Infiltrator"]
    ut3.creatures_attacked = ["Aegis Turtle"]
    ut3.creatures_unblocked = ["Aegis Turtle"]
    ut3.user_ability_ids = [175796]
    ut3.cards_discarded = ["Island"]
    ut3.oppo_creatures_killed_non_combat = ["Aegis Turtle"]
    ut3.user_mana_spent = 3.0
    ut3.eot_user_hand = []
    ut3.eot_user_hand_count = 0
    ut3.eot_oppo_hand_count = 5
    ut3.eot_user_lands = ["Island", "Island"]
    ut3.eot_user_creatures = ["Aegis Turtle"]
    ut3.eot_user_non_creatures = ["Kaito, Cunning Infiltrator"]
    ut3.eot_oppo_creatures = []
    ut3.eot_oppo_lands = ["Island", "Island"]
    ut3.eot_user_life = 18
    ut3.eot_oppo_life = 20
    game.turns.append(ut3)

    return game


class TestReconstructTurns:
    def test_produces_samples(self, factory):
        game = _make_game()
        samples = reconstruct_turns(game, factory)
        # Should have 3 user turns
        assert len(samples) == 3

    def test_turn1_state_has_opening_hand(self, factory):
        game = _make_game()
        samples = reconstruct_turns(game, factory)

        state = samples[0].state
        assert state.turn_number == 1
        hand_names = [c.name for c in state.hand]
        assert "Island" in hand_names
        assert "Aegis Turtle" in hand_names
        assert "Kaito, Cunning Infiltrator" in hand_names
        assert len(hand_names) == 4  # opening hand size

    def test_turn1_actions(self, factory):
        game = _make_game()
        samples = reconstruct_turns(game, factory)

        actions = samples[0].actions
        assert actions.land_played == "Island"
        assert actions.spells_cast == []

    def test_turn2_state_reflects_previous(self, factory):
        game = _make_game()
        samples = reconstruct_turns(game, factory)

        state = samples[1].state
        assert state.turn_number == 2

        # After turn 1 and oppo turn 1, user should have:
        # - hand: Island, Aegis Turtle, Kaito (from oppo turn 1 eot)
        hand_names = [c.name for c in state.hand]
        assert len(hand_names) == 3
        assert "Island" in hand_names
        assert "Aegis Turtle" in hand_names
        assert "Kaito, Cunning Infiltrator" in hand_names

        # Board: 1 Island
        land_names = [c.name for c in state.board_lands]
        assert land_names == ["Island"]

        # Opponent has 1 land
        assert state.opp_lands_count == 1

    def test_turn2_actions(self, factory):
        game = _make_game()
        samples = reconstruct_turns(game, factory)

        actions = samples[1].actions
        assert actions.land_played == "Island"
        assert actions.spells_cast == ["Aegis Turtle"]

    def test_casting_removes_from_hand_next_turn(self, factory):
        game = _make_game()
        samples = reconstruct_turns(game, factory)

        # Turn 3 state should show Aegis Turtle on board, not in hand
        state = samples[2].state
        hand_names = [c.name for c in state.hand]
        creature_names = [c.name for c in state.board_creatures]

        assert "Aegis Turtle" not in hand_names
        assert "Aegis Turtle" in creature_names
        assert "Kaito, Cunning Infiltrator" in hand_names

    def test_land_count_increases(self, factory):
        game = _make_game()
        samples = reconstruct_turns(game, factory)

        # Turn 1: 0 lands (start of game)
        assert len(samples[0].state.board_lands) == 0
        # Turn 2: 1 land (played in turn 1)
        assert len(samples[1].state.board_lands) == 1
        # Turn 3: 2 lands (played in turn 2)
        assert len(samples[2].state.board_lands) == 2

    def test_life_tracking(self, factory):
        game = _make_game()
        samples = reconstruct_turns(game, factory)

        # Turns 1-2: full life
        assert samples[0].state.user_life == 20
        assert samples[1].state.user_life == 20

        # Turn 3: took 2 damage during opp turn 2
        assert samples[2].state.user_life == 18
        assert samples[2].state.opp_life == 20

    def test_game_won_propagated(self, factory):
        game = _make_game()
        samples = reconstruct_turns(game, factory)

        for sample in samples:
            assert sample.game_won is True

    def test_opp_creatures_tracked(self, factory):
        game = _make_game()
        samples = reconstruct_turns(game, factory)

        # Turn 3: opponent has an Aegis Turtle
        opp_creatures = [c.name for c in samples[2].state.opp_creatures]
        assert "Aegis Turtle" in opp_creatures

    def test_mana_available_from_lands(self, factory):
        game = _make_game()
        samples = reconstruct_turns(game, factory)

        assert samples[0].state.mana_available == 0  # no lands yet
        assert samples[1].state.mana_available == 1  # 1 land
        assert samples[2].state.mana_available == 2  # 2 lands

    def test_on_play_propagated(self, factory):
        game = _make_game()
        samples = reconstruct_turns(game, factory)

        for sample in samples:
            assert sample.state.on_play is True

    def test_turn3_combat_actions(self, factory):
        """Turn 3 should have attack/unblocked/kill data."""
        game = _make_game()
        samples = reconstruct_turns(game, factory)
        actions = samples[2].actions

        assert actions.creatures_attacked == ["Aegis Turtle"]
        assert actions.creatures_unblocked == ["Aegis Turtle"]
        assert actions.creatures_blocked == []

    def test_turn3_ability_ids(self, factory):
        """Turn 3 should have ability IDs."""
        game = _make_game()
        samples = reconstruct_turns(game, factory)
        actions = samples[2].actions
        assert actions.ability_ids_activated == [175796]

    def test_turn3_cards_discarded(self, factory):
        game = _make_game()
        samples = reconstruct_turns(game, factory)
        actions = samples[2].actions
        assert actions.cards_discarded == ["Island"]

    def test_turn3_creatures_killed(self, factory):
        game = _make_game()
        samples = reconstruct_turns(game, factory)
        actions = samples[2].actions
        assert actions.oppo_creatures_killed == ["Aegis Turtle"]
        assert actions.user_creatures_killed == []

    def test_turn3_mana_spent(self, factory):
        game = _make_game()
        samples = reconstruct_turns(game, factory)
        actions = samples[2].actions
        assert actions.mana_spent == 3.0

    def test_turn1_defaults(self, factory):
        """Turn 1 should have empty/zero for new fields."""
        game = _make_game()
        samples = reconstruct_turns(game, factory)
        actions = samples[0].actions
        assert actions.creatures_blocked == []
        assert actions.creatures_unblocked == []
        assert actions.ability_ids_activated == []
        assert actions.cards_discarded == []
        assert actions.oppo_creatures_killed == []
        assert actions.user_creatures_killed == []
        assert actions.mana_spent == 0.0

    def test_empty_game(self, factory):
        game = ReplayGame(
            game_id="empty-1-1",
            draft_id="empty",
            rank="platinum",
            opp_rank="gold",
            main_colors="UB",
            opp_colors="WU",
            on_play=True,
            won=False,
            num_turns=0,
            num_mulligans=0,
            opening_hand=[],
        )
        samples = reconstruct_turns(game, factory)
        assert samples == []
