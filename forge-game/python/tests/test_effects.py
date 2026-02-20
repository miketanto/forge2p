"""Tests for removal, card advantage, pump, and counterspell effects (W4)."""

from __future__ import annotations

from forge2p.card import Card
from forge2p.game import Game
from forge2p.game_action_util import SpellContext, apply_spell_effect
from forge2p.phase import PhaseType
from forge2p.player import Player
from forge2p.rules import GameRules
from forge2p.zone import ZoneType

from .helpers import build_player, build_game, advance_to_phase


def _make_game() -> Game:
    """Create a minimal game for effect tests."""
    p1 = build_player(1, "P1")
    p2 = build_player(2, "P2")
    game = Game(players=[p1, p2], rules=GameRules())
    game.start()
    return game


def _place_creature(game: Game, player: Player, name: str, power: int, toughness: int,
                    card_id: int = 900, mana_cost: str = "1") -> Card:
    """Place a creature directly on the battlefield for testing."""
    creature = Card(
        card_id=card_id, name=name, owner_id=player.player_id,
        controller_id=player.player_id,
        types=("CREATURE",), power=power, toughness=toughness,
        mana_cost=mana_cost, summoning_sick=False,
    )
    player.zone(ZoneType.BATTLEFIELD).add(creature)
    return creature


# ---------------------------------------------------------------------------
# Phase 2: Removal Effects - Destroy
# ---------------------------------------------------------------------------


class TestDestroyCreature:
    """Destroy target creature effect."""

    def test_destroy_moves_creature_to_graveyard(self):
        """Destroying a creature should move it to its owner's graveyard."""
        from forge2p.effects import destroy_creature

        game = _make_game()
        p1, p2 = game.players[0], game.players[1]
        creature = _place_creature(game, p2, "Goblin", 1, 1, card_id=901)
        destroy_creature(game, creature)
        assert creature not in p2.zone(ZoneType.BATTLEFIELD).cards
        assert creature in p2.zone(ZoneType.GRAVEYARD).cards

    def test_destroy_own_creature(self):
        """Should be able to destroy your own creature."""
        from forge2p.effects import destroy_creature

        game = _make_game()
        p1 = game.players[0]
        creature = _place_creature(game, p1, "Bear", 2, 2, card_id=902)
        destroy_creature(game, creature)
        assert creature not in p1.zone(ZoneType.BATTLEFIELD).cards
        assert creature in p1.zone(ZoneType.GRAVEYARD).cards

    def test_murder_spell_effect(self):
        """Murder should destroy target creature via spell effect."""
        game = _make_game()
        p1, p2 = game.players[0], game.players[1]
        creature = _place_creature(game, p2, "Bear", 2, 2, card_id=903)
        murder = Card(card_id=904, name="Murder", owner_id=p1.player_id,
                      mana_cost="1BB", types=("INSTANT",),
                      target_types=("CREATURE",))
        ctx = SpellContext(game=game, source=murder, controller=p1)
        apply_spell_effect(ctx, creature)
        assert creature not in p2.zone(ZoneType.BATTLEFIELD).cards
        assert creature in p2.zone(ZoneType.GRAVEYARD).cards

    def test_doom_blade_nonblack_restriction(self):
        """Doom Blade destroys target nonblack creature - for now treats all as valid."""
        game = _make_game()
        p1, p2 = game.players[0], game.players[1]
        creature = _place_creature(game, p2, "Bear", 2, 2, card_id=905)
        doom_blade = Card(card_id=906, name="Doom Blade", owner_id=p1.player_id,
                          mana_cost="1B", types=("INSTANT",),
                          target_types=("CREATURE",))
        ctx = SpellContext(game=game, source=doom_blade, controller=p1)
        apply_spell_effect(ctx, creature)
        assert creature not in p2.zone(ZoneType.BATTLEFIELD).cards
        assert creature in p2.zone(ZoneType.GRAVEYARD).cards


# ---------------------------------------------------------------------------
# Phase 2: Removal Effects - Exile
# ---------------------------------------------------------------------------


class TestExileEffect:
    """Exile target creature."""

    def test_exile_moves_creature_to_exile(self):
        """Exiling a creature should move it to exile zone."""
        from forge2p.effects import exile_permanent

        game = _make_game()
        p2 = game.players[1]
        creature = _place_creature(game, p2, "Bear", 2, 2, card_id=910)
        exile_permanent(game, creature)
        assert creature not in p2.zone(ZoneType.BATTLEFIELD).cards
        assert creature in p2.zone(ZoneType.EXILE).cards

    def test_swords_to_plowshares_effect(self):
        """Swords to Plowshares: exile creature, controller gains life = power."""
        game = _make_game()
        p1, p2 = game.players[0], game.players[1]
        creature = _place_creature(game, p2, "Giant", 5, 5, card_id=911)
        life_before = p2.life
        swords = Card(card_id=912, name="Swords to Plowshares", owner_id=p1.player_id,
                      mana_cost="W", types=("INSTANT",),
                      target_types=("CREATURE",))
        ctx = SpellContext(game=game, source=swords, controller=p1)
        apply_spell_effect(ctx, creature)
        assert creature in p2.zone(ZoneType.EXILE).cards
        assert p2.life == life_before + 5  # gains life equal to power


# ---------------------------------------------------------------------------
# Phase 2: Removal Effects - Bounce
# ---------------------------------------------------------------------------


class TestBounceEffect:
    """Return target creature to owner's hand."""

    def test_bounce_moves_creature_to_hand(self):
        """Bouncing a creature should return it to its owner's hand."""
        from forge2p.effects import bounce_permanent

        game = _make_game()
        p2 = game.players[1]
        creature = _place_creature(game, p2, "Bear", 2, 2, card_id=920)
        bounce_permanent(game, creature)
        assert creature not in p2.zone(ZoneType.BATTLEFIELD).cards
        assert creature in p2.zone(ZoneType.HAND).cards

    def test_unsummon_spell_effect(self):
        """Unsummon should bounce target creature."""
        game = _make_game()
        p1, p2 = game.players[0], game.players[1]
        creature = _place_creature(game, p2, "Bear", 2, 2, card_id=921)
        unsummon = Card(card_id=922, name="Unsummon", owner_id=p1.player_id,
                        mana_cost="U", types=("INSTANT",),
                        target_types=("CREATURE",))
        ctx = SpellContext(game=game, source=unsummon, controller=p1)
        apply_spell_effect(ctx, creature)
        assert creature not in p2.zone(ZoneType.BATTLEFIELD).cards
        assert creature in p2.zone(ZoneType.HAND).cards

    def test_bounce_resets_damage(self):
        """Bounced creature should have damage reset."""
        from forge2p.effects import bounce_permanent

        game = _make_game()
        p1 = game.players[0]
        creature = _place_creature(game, p1, "Bear", 2, 2, card_id=923)
        creature.mark_damage(1)
        bounce_permanent(game, creature)
        assert creature.damage_marked == 0


# ---------------------------------------------------------------------------
# Phase 2: Removal Effects - Sacrifice
# ---------------------------------------------------------------------------


class TestSacrificeEffect:
    """Sacrifice a permanent."""

    def test_sacrifice_moves_to_graveyard(self):
        """Sacrificing a permanent should move it to graveyard."""
        from forge2p.effects import sacrifice_permanent

        game = _make_game()
        p1 = game.players[0]
        creature = _place_creature(game, p1, "Bear", 2, 2, card_id=930)
        sacrifice_permanent(game, creature)
        assert creature not in p1.zone(ZoneType.BATTLEFIELD).cards
        assert creature in p1.zone(ZoneType.GRAVEYARD).cards


# ---------------------------------------------------------------------------
# Phase 2: Removal Effects - Fight / Bite
# ---------------------------------------------------------------------------


class TestFightEffect:
    """Fight: two creatures deal damage to each other."""

    def test_fight_both_deal_damage(self):
        """In a fight, both creatures deal damage equal to their power."""
        from forge2p.effects import fight

        game = _make_game()
        p1, p2 = game.players[0], game.players[1]
        bear = _place_creature(game, p1, "Bear", 2, 2, card_id=940)
        goblin = _place_creature(game, p2, "Goblin", 1, 1, card_id=941)
        fight(game, bear, goblin)
        assert goblin.damage_marked == 2  # bear's power
        assert bear.damage_marked == 1    # goblin's power

    def test_fight_kills_smaller_creature(self):
        """A 4-power creature should kill a 3-toughness creature in a fight."""
        from forge2p.effects import fight

        game = _make_game()
        p1, p2 = game.players[0], game.players[1]
        big = _place_creature(game, p1, "Giant", 4, 4, card_id=942)
        small = _place_creature(game, p2, "Bear", 2, 3, card_id=943)
        fight(game, big, small)
        game.state_based_actions.check()
        assert small not in p2.zone(ZoneType.BATTLEFIELD).cards
        assert small in p2.zone(ZoneType.GRAVEYARD).cards
        assert big in p1.zone(ZoneType.BATTLEFIELD).cards  # survives

    def test_fight_mutual_kill(self):
        """Two creatures with power >= opponent toughness should kill each other."""
        from forge2p.effects import fight

        game = _make_game()
        p1, p2 = game.players[0], game.players[1]
        a = _place_creature(game, p1, "Bear A", 3, 3, card_id=944)
        b = _place_creature(game, p2, "Bear B", 3, 3, card_id=945)
        fight(game, a, b)
        game.state_based_actions.check()
        assert a not in p1.zone(ZoneType.BATTLEFIELD).cards
        assert b not in p2.zone(ZoneType.BATTLEFIELD).cards


class TestBiteEffect:
    """Bite: one creature deals damage to another (one-sided)."""

    def test_bite_only_source_deals_damage(self):
        """Only the source creature deals damage in a bite."""
        from forge2p.effects import bite

        game = _make_game()
        p1, p2 = game.players[0], game.players[1]
        big = _place_creature(game, p1, "Giant", 4, 4, card_id=950)
        small = _place_creature(game, p2, "Goblin", 1, 1, card_id=951)
        bite(game, big, small)
        assert small.damage_marked == 4  # big's power
        assert big.damage_marked == 0    # no damage back
