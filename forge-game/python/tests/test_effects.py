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


# ---------------------------------------------------------------------------
# Phase 3: Card Advantage Effects - Draw
# ---------------------------------------------------------------------------


class TestDrawEffects:
    """Draw card effects."""

    def test_draw_cards_adds_to_hand(self):
        """Drawing cards should move them from library to hand."""
        from forge2p.effects import draw_cards

        game = _make_game()
        p1 = game.players[0]
        hand_before = len(p1.zone(ZoneType.HAND))
        draw_cards(game, p1, 2)
        assert len(p1.zone(ZoneType.HAND)) == hand_before + 2

    def test_draw_from_empty_library(self):
        """Drawing from empty library should not crash."""
        from forge2p.effects import draw_cards

        game = _make_game()
        p1 = game.players[0]
        p1.zone(ZoneType.LIBRARY).cards.clear()
        # Should not raise - game handles deck-out via SBA/finish
        draw_cards(game, p1, 1)


# ---------------------------------------------------------------------------
# Phase 3: Card Advantage Effects - Scry
# ---------------------------------------------------------------------------


class TestScryEffect:
    """Scry mechanic."""

    def test_scry_keep_on_top(self):
        """Scry 1 - choosing to keep card on top."""
        from forge2p.effects import scry

        game = _make_game()
        p1 = game.players[0]
        library = p1.zone(ZoneType.LIBRARY)
        top_card = library.cards[-1]
        scry(game, p1, 1, keep_on_top=True)
        assert library.cards[-1] is top_card

    def test_scry_put_on_bottom(self):
        """Scry 1 - choosing to put card on bottom."""
        from forge2p.effects import scry

        game = _make_game()
        p1 = game.players[0]
        library = p1.zone(ZoneType.LIBRARY)
        top_card = library.cards[-1]
        scry(game, p1, 1, keep_on_top=False)
        assert library.cards[0] is top_card
        assert library.cards[-1] is not top_card


# ---------------------------------------------------------------------------
# Phase 3: Card Advantage Effects - Discard
# ---------------------------------------------------------------------------


class TestDiscardEffects:
    """Discard effects."""

    def test_discard_moves_card_to_graveyard(self):
        """Discarding should move a card from hand to graveyard."""
        from forge2p.effects import force_discard

        game = _make_game()
        p1 = game.players[0]
        hand = p1.zone(ZoneType.HAND)
        card = hand.cards[0]
        force_discard(game, p1, card)
        assert card not in hand.cards
        assert card in p1.zone(ZoneType.GRAVEYARD).cards

    def test_discard_random(self):
        """Random discard should remove a card from hand."""
        from forge2p.effects import discard_random

        game = _make_game()
        p1 = game.players[0]
        hand_before = len(p1.zone(ZoneType.HAND))
        discard_random(game, p1)
        assert len(p1.zone(ZoneType.HAND)) == hand_before - 1


# ---------------------------------------------------------------------------
# Phase 3: Card Advantage Effects - Mill
# ---------------------------------------------------------------------------


class TestMillEffect:
    """Mill mechanic."""

    def test_mill_moves_cards_to_graveyard(self):
        """Mill should move top N cards from library to graveyard."""
        from forge2p.effects import mill

        game = _make_game()
        p1 = game.players[0]
        lib_before = len(p1.zone(ZoneType.LIBRARY))
        gy_before = len(p1.zone(ZoneType.GRAVEYARD))
        mill(game, p1, 3)
        assert len(p1.zone(ZoneType.LIBRARY)) == lib_before - 3
        assert len(p1.zone(ZoneType.GRAVEYARD)) == gy_before + 3

    def test_mill_entire_library(self):
        """Milling more than library size should not crash."""
        from forge2p.effects import mill

        game = _make_game()
        p1 = game.players[0]
        lib_size = len(p1.zone(ZoneType.LIBRARY))
        mill(game, p1, lib_size + 5)
        assert len(p1.zone(ZoneType.LIBRARY)) == 0


# ---------------------------------------------------------------------------
# Phase 4: Pump Effects
# ---------------------------------------------------------------------------


class TestPumpEffects:
    """Temporary pump (+X/+X until end of turn)."""

    def test_pump_increases_power_and_toughness(self):
        """Pump effect should increase P/T."""
        from forge2p.effects import pump_creature

        game = _make_game()
        p1 = game.players[0]
        creature = _place_creature(game, p1, "Bear", 2, 2, card_id=960)
        pump_creature(game, creature, 3, 3)
        assert creature.power == 5
        assert creature.toughness == 5

    def test_pump_asymmetric(self):
        """Pump can give different power and toughness bonuses."""
        from forge2p.effects import pump_creature

        game = _make_game()
        p1 = game.players[0]
        creature = _place_creature(game, p1, "Bear", 2, 2, card_id=961)
        pump_creature(game, creature, 3, 0)
        assert creature.power == 5
        assert creature.toughness == 2


# ---------------------------------------------------------------------------
# Phase 4: Life Gain/Loss Effects
# ---------------------------------------------------------------------------


class TestLifeEffects:
    """Direct life gain and loss."""

    def test_life_gain(self):
        """Player gains life."""
        from forge2p.effects import gain_life

        game = _make_game()
        p1 = game.players[0]
        life_before = p1.life
        gain_life(game, p1, 5)
        assert p1.life == life_before + 5

    def test_life_loss(self):
        """Player loses life."""
        from forge2p.effects import lose_life

        game = _make_game()
        p1 = game.players[0]
        life_before = p1.life
        lose_life(game, p1, 3)
        assert p1.life == life_before - 3

    def test_drain(self):
        """Drain: opponent loses life, you gain life."""
        from forge2p.effects import drain

        game = _make_game()
        p1, p2 = game.players[0], game.players[1]
        p1_life = p1.life
        p2_life = p2.life
        drain(game, source_player=p1, target_player=p2, amount=3)
        assert p2.life == p2_life - 3
        assert p1.life == p1_life + 3


# ---------------------------------------------------------------------------
# Phase 5: Counterspells
# ---------------------------------------------------------------------------


class TestCounterspell:
    """Counter target spell."""

    def test_counter_removes_spell_from_stack(self):
        """Countering a spell should remove it from the stack to graveyard."""
        from forge2p.effects import counter_spell

        game = _make_game()
        p1, p2 = game.players[0], game.players[1]
        # Put a spell on the stack manually
        spell = Card(card_id=970, name="Bear", owner_id=p2.player_id,
                     controller_id=p2.player_id,
                     mana_cost="1G", types=("CREATURE",), power=2, toughness=2)
        game.stack.push(spell)
        assert len(game.stack) == 1
        counter_spell(game, spell)
        assert len(game.stack) == 0
        assert spell in p2.zone(ZoneType.GRAVEYARD).cards

    def test_countered_spell_does_not_resolve(self):
        """A countered spell should not produce its effect."""
        from forge2p.effects import counter_spell

        game = _make_game()
        p1, p2 = game.players[0], game.players[1]
        # Put a damage spell on the stack
        bolt = Card(card_id=971, name="Lightning Bolt", owner_id=p2.player_id,
                    controller_id=p2.player_id,
                    mana_cost="R", types=("INSTANT",),
                    target_types=("CREATURE", "PLAYER"))
        game.stack.push(bolt)
        life_before = p1.life
        counter_spell(game, bolt)
        # Bolt was countered - p1 life should not change
        assert p1.life == life_before
        assert bolt in p2.zone(ZoneType.GRAVEYARD).cards

    def test_cancel_spell_effect(self):
        """Cancel should counter target spell via spell effect registry."""
        game = _make_game()
        p1, p2 = game.players[0], game.players[1]
        # Put a creature spell on the stack
        creature = Card(card_id=972, name="Bear", owner_id=p2.player_id,
                        controller_id=p2.player_id,
                        mana_cost="1G", types=("CREATURE",), power=2, toughness=2)
        game.stack.push(creature)
        cancel = Card(card_id=973, name="Cancel", owner_id=p1.player_id,
                      mana_cost="1UU", types=("INSTANT",),
                      target_types=("SPELL",))
        ctx = SpellContext(game=game, source=cancel, controller=p1)
        apply_spell_effect(ctx, creature)
        assert creature not in game.stack.cards
        assert creature in p2.zone(ZoneType.GRAVEYARD).cards

    def test_negate_counters_noncreature(self):
        """Negate should counter noncreature spells."""
        game = _make_game()
        p1, p2 = game.players[0], game.players[1]
        sorcery = Card(card_id=974, name="Divination", owner_id=p2.player_id,
                       controller_id=p2.player_id,
                       mana_cost="2U", types=("SORCERY",))
        game.stack.push(sorcery)
        negate = Card(card_id=975, name="Negate", owner_id=p1.player_id,
                      mana_cost="1U", types=("INSTANT",),
                      target_types=("SPELL",))
        ctx = SpellContext(game=game, source=negate, controller=p1)
        apply_spell_effect(ctx, sorcery)
        assert sorcery not in game.stack.cards
        assert sorcery in p2.zone(ZoneType.GRAVEYARD).cards
