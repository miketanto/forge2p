"""Tests for token creation framework and token cleanup SBA (W4)."""

from __future__ import annotations

from forge2p.card import Card
from forge2p.game import Game
from forge2p.player import Player
from forge2p.rules import GameRules
from forge2p.zone import ZoneType

from .helpers import build_player, build_game, advance_to_phase


def _make_game() -> Game:
    """Create a minimal game for token tests."""
    p1 = build_player(1, "P1")
    p2 = build_player(2, "P2")
    game = Game(players=[p1, p2], rules=GameRules())
    game.start()
    return game


# ---------------------------------------------------------------------------
# Phase 1: Token infrastructure
# ---------------------------------------------------------------------------


class TestTokenCreation:
    """Token factory and basic properties."""

    def test_create_token_on_battlefield(self):
        """A created token should appear on the controller's battlefield."""
        from forge2p.token import create_token

        game = _make_game()
        p1 = game.players[0]
        token = create_token(
            game=game,
            name="Goblin",
            types=("CREATURE",),
            subtypes=("Goblin",),
            power=1,
            toughness=1,
            controller=p1,
        )
        battlefield = p1.zone(ZoneType.BATTLEFIELD)
        assert token in battlefield.cards
        assert token.is_token is True
        assert token.is_creature()
        assert token.power == 1
        assert token.toughness == 1

    def test_token_is_token_flag(self):
        """Tokens should have is_token=True, regular cards should not."""
        regular = Card(card_id=999, name="Bear", owner_id=1, types=("CREATURE",), power=2, toughness=2)
        assert regular.is_token is False

        from forge2p.token import create_token

        game = _make_game()
        p1 = game.players[0]
        token = create_token(
            game=game,
            name="Soldier",
            types=("CREATURE",),
            subtypes=("Soldier",),
            power=1,
            toughness=1,
            controller=p1,
        )
        assert token.is_token is True

    def test_token_has_summoning_sickness(self):
        """Tokens enter with summoning sickness (can't attack the turn created)."""
        from forge2p.token import create_token

        game = _make_game()
        p1 = game.players[0]
        token = create_token(
            game=game,
            name="Goblin",
            types=("CREATURE",),
            subtypes=("Goblin",),
            power=1,
            toughness=1,
            controller=p1,
        )
        assert token.summoning_sick is True
        assert not token.can_attack()

    def test_token_controller_and_owner(self):
        """Token's owner and controller should be the creating player."""
        from forge2p.token import create_token

        game = _make_game()
        p1 = game.players[0]
        token = create_token(
            game=game,
            name="Spirit",
            types=("CREATURE",),
            subtypes=("Spirit",),
            power=1,
            toughness=1,
            controller=p1,
        )
        assert token.owner_id == p1.player_id
        assert token.controller_id == p1.player_id


class TestTokenCleanupSBA:
    """Tokens in non-battlefield zones should be removed by SBA."""

    def test_token_dies_removed_from_game(self):
        """A token that goes to the graveyard should be removed by SBA."""
        from forge2p.token import create_token

        game = _make_game()
        p1 = game.players[0]
        token = create_token(
            game=game,
            name="Goblin",
            types=("CREATURE",),
            subtypes=("Goblin",),
            power=1,
            toughness=1,
            controller=p1,
        )
        # Move token to graveyard (simulating death)
        graveyard = p1.zone(ZoneType.GRAVEYARD)
        token.move_to(graveyard)
        # Run SBA - token should be cleaned up
        game.state_based_actions.check()
        assert token not in graveyard.cards
        # Token should not be findable in any zone
        assert game.find_card(token.card_id) is None

    def test_token_bounced_removed_from_game(self):
        """A token returned to hand should be removed by SBA."""
        from forge2p.token import create_token

        game = _make_game()
        p1 = game.players[0]
        token = create_token(
            game=game,
            name="Soldier",
            types=("CREATURE",),
            subtypes=("Soldier",),
            power=1,
            toughness=1,
            controller=p1,
        )
        hand = p1.zone(ZoneType.HAND)
        token.move_to(hand)
        game.state_based_actions.check()
        assert token not in hand.cards

    def test_token_exiled_removed_from_game(self):
        """A token that is exiled should be removed by SBA."""
        from forge2p.token import create_token

        game = _make_game()
        p1 = game.players[0]
        token = create_token(
            game=game,
            name="Beast",
            types=("CREATURE",),
            subtypes=("Beast",),
            power=3,
            toughness=3,
            controller=p1,
        )
        exile = p1.zone(ZoneType.EXILE)
        token.move_to(exile)
        game.state_based_actions.check()
        assert token not in exile.cards

    def test_token_on_battlefield_not_removed(self):
        """Tokens on the battlefield should NOT be cleaned up."""
        from forge2p.token import create_token

        game = _make_game()
        p1 = game.players[0]
        token = create_token(
            game=game,
            name="Goblin",
            types=("CREATURE",),
            subtypes=("Goblin",),
            power=1,
            toughness=1,
            controller=p1,
        )
        battlefield = p1.zone(ZoneType.BATTLEFIELD)
        game.state_based_actions.check()
        assert token in battlefield.cards

    def test_token_killed_by_damage_removed(self):
        """A token that takes lethal damage should go to GY then be removed."""
        from forge2p.token import create_token

        game = _make_game()
        p1 = game.players[0]
        token = create_token(
            game=game,
            name="Goblin",
            types=("CREATURE",),
            subtypes=("Goblin",),
            power=1,
            toughness=1,
            controller=p1,
        )
        # Deal lethal damage
        token.mark_damage(1)
        game.state_based_actions.check()
        # Token should be fully gone
        graveyard = p1.zone(ZoneType.GRAVEYARD)
        assert token not in graveyard.cards
        assert game.find_card(token.card_id) is None


class TestTokenTemplates:
    """Common creature token template helpers."""

    def test_create_goblin_token(self):
        from forge2p.token import create_goblin_token

        game = _make_game()
        p1 = game.players[0]
        token = create_goblin_token(game, p1)
        assert token.name == "Goblin"
        assert token.power == 1
        assert token.toughness == 1
        assert "Goblin" in token.subtypes
        assert token.is_token is True
        assert token.is_creature()

    def test_create_soldier_token(self):
        from forge2p.token import create_soldier_token

        game = _make_game()
        p1 = game.players[0]
        token = create_soldier_token(game, p1)
        assert token.name == "Soldier"
        assert token.power == 1
        assert token.toughness == 1
        assert "Soldier" in token.subtypes

    def test_create_beast_token(self):
        from forge2p.token import create_beast_token

        game = _make_game()
        p1 = game.players[0]
        token = create_beast_token(game, p1)
        assert token.name == "Beast"
        assert token.power == 3
        assert token.toughness == 3
        assert "Beast" in token.subtypes

    def test_create_spirit_token(self):
        from forge2p.token import create_spirit_token

        game = _make_game()
        p1 = game.players[0]
        token = create_spirit_token(game, p1)
        assert token.name == "Spirit"
        assert token.power == 1
        assert token.toughness == 1
        assert "Spirit" in token.subtypes

    def test_create_cat_token(self):
        from forge2p.token import create_cat_token

        game = _make_game()
        p1 = game.players[0]
        token = create_cat_token(game, p1)
        assert token.name == "Cat"
        assert token.power == 1
        assert token.toughness == 1
        assert "Cat" in token.subtypes

    def test_token_unique_ids(self):
        """Each token should get a unique card_id."""
        from forge2p.token import create_goblin_token

        game = _make_game()
        p1 = game.players[0]
        t1 = create_goblin_token(game, p1)
        t2 = create_goblin_token(game, p1)
        t3 = create_goblin_token(game, p1)
        assert len({t1.card_id, t2.card_id, t3.card_id}) == 3
