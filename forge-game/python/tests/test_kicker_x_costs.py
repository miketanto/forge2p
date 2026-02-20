"""Tests for kicker costs, X costs, stun counters, and -1/-1 counters (W4 Sprint 2)."""

from __future__ import annotations

import pytest

from forge2p.card import Card, TemporaryEffect
from forge2p.game import Game
from forge2p.mana import ManaCost
from forge2p.phase import PhaseType
from forge2p.player import Player
from forge2p.rules import GameRules
from forge2p.zone import ZoneType

from .helpers import build_game, build_player, advance_to_phase


# ---------------------------------------------------------------------------
# Helper: set up a game in main phase with mana available
# ---------------------------------------------------------------------------

def setup_game_with_mana(p1_mana: dict[str, int] | None = None,
                         p2_mana: dict[str, int] | None = None) -> Game:
    """Create a game in MAIN_PRECOMBAT with specified mana in pools."""
    game = build_game()
    advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
    if p1_mana:
        for symbol, amount in p1_mana.items():
            game.players[0].add_mana(symbol, amount)
    if p2_mana:
        for symbol, amount in p2_mana.items():
            game.players[1].add_mana(symbol, amount)
    return game


def add_card_to_hand(game: Game, player_idx: int, **kwargs) -> Card:
    """Create a card and add it to the specified player's hand."""
    player = game.players[player_idx]
    card_id = 900 + len(player.zone(ZoneType.HAND).cards)
    card = Card(card_id=card_id, owner_id=player.player_id, **kwargs)
    player.zone(ZoneType.HAND).add(card)
    return card


# ===========================================================================
# Phase 1: Kicker Tests
# ===========================================================================


class TestKickerCostPayment:
    """Test kicker cost payment during casting."""

    def test_cast_without_kicker_base_cost_only(self):
        """Card with kicker, player has only base cost → cast without kicker."""
        game = setup_game_with_mana(p1_mana={"R": 1})
        card = add_card_to_hand(game, 0,
                                name="Burst Lightning",
                                mana_cost="R",
                                types=("INSTANT",),
                                kicker_cost="4",
                                target_types=("creature", "player"))
        # Add a target creature for the opponent
        target = Card(card_id=800, name="Bear", owner_id=2, power=2, toughness=2,
                      types=("CREATURE",), controller_id=2)
        game.players[1].zone(ZoneType.BATTLEFIELD).add(target)

        game.action.cast_spell(card, game.players[0], target=target)
        assert card.was_kicked is False
        assert game.players[0].mana_pool.total_mana() == 0  # R spent

    def test_cast_with_kicker_enough_mana(self):
        """Card with kicker, player has enough for base + kicker → auto-kick."""
        game = setup_game_with_mana(p1_mana={"R": 1, "W": 4})
        card = add_card_to_hand(game, 0,
                                name="Burst Lightning",
                                mana_cost="R",
                                types=("INSTANT",),
                                kicker_cost="4",
                                target_types=("creature", "player"))
        target = Card(card_id=800, name="Bear", owner_id=2, power=2, toughness=2,
                      types=("CREATURE",), controller_id=2)
        game.players[1].zone(ZoneType.BATTLEFIELD).add(target)

        game.action.cast_spell(card, game.players[0], target=target)
        assert card.was_kicked is True
        assert game.players[0].mana_pool.total_mana() == 0  # R + 4 generic spent

    def test_cast_no_kicker_cost_stays_false(self):
        """Card without kicker → was_kicked stays False."""
        game = setup_game_with_mana(p1_mana={"R": 1})
        card = add_card_to_hand(game, 0,
                                name="Lightning Bolt",
                                mana_cost="R",
                                types=("INSTANT",),
                                target_types=("creature", "player"))
        target = Card(card_id=800, name="Bear", owner_id=2, power=2, toughness=2,
                      types=("CREATURE",), controller_id=2)
        game.players[1].zone(ZoneType.BATTLEFIELD).add(target)

        game.action.cast_spell(card, game.players[0], target=target)
        assert card.was_kicked is False

    def test_kicker_with_colored_cost(self):
        """Kicker cost with colored mana (e.g. kicker R)."""
        game = setup_game_with_mana(p1_mana={"R": 2})
        card = add_card_to_hand(game, 0,
                                name="Test Kicker Card",
                                mana_cost="R",
                                types=("INSTANT",),
                                kicker_cost="R",
                                target_types=("creature", "player"))
        target = Card(card_id=800, name="Bear", owner_id=2, power=2, toughness=2,
                      types=("CREATURE",), controller_id=2)
        game.players[1].zone(ZoneType.BATTLEFIELD).add(target)

        game.action.cast_spell(card, game.players[0], target=target)
        assert card.was_kicked is True
        assert game.players[0].mana_pool.total_mana() == 0  # 2R spent

    def test_kicker_not_enough_for_colored_kicker(self):
        """Kicker cost needs specific color player doesn't have."""
        game = setup_game_with_mana(p1_mana={"R": 1, "W": 1})
        card = add_card_to_hand(game, 0,
                                name="Test Kicker Card",
                                mana_cost="R",
                                types=("INSTANT",),
                                kicker_cost="R",  # needs 2R total, only have 1R+1W
                                target_types=("creature", "player"))
        target = Card(card_id=800, name="Bear", owner_id=2, power=2, toughness=2,
                      types=("CREATURE",), controller_id=2)
        game.players[1].zone(ZoneType.BATTLEFIELD).add(target)

        game.action.cast_spell(card, game.players[0], target=target)
        assert card.was_kicked is False  # Can't afford kicker


class TestGoblinBushwhacker:
    """Test Goblin Bushwhacker: {R} 1/1, Haste, kicker R → pump team."""

    def _make_bushwhacker(self, game: Game) -> Card:
        return add_card_to_hand(game, 0,
                                name="Goblin Bushwhacker",
                                mana_cost="R",
                                types=("CREATURE",),
                                subtypes=("Goblin", "Warrior"),
                                power=1, toughness=1,
                                kicker_cost="R",
                                keywords={"HASTE"})

    def test_cast_without_kicker_no_pump(self):
        """Bushwhacker without kicker: no pump effect."""
        game = setup_game_with_mana(p1_mana={"R": 1})
        bush = self._make_bushwhacker(game)
        # Add another creature to check it doesn't get pumped
        ally = Card(card_id=801, name="Bear", owner_id=1, power=2, toughness=2,
                    types=("CREATURE",), controller_id=1)
        game.players[0].zone(ZoneType.BATTLEFIELD).add(ally)

        game.action.cast_spell(bush, game.players[0])
        # Resolve the spell from the stack
        game.action.resolve_top_of_stack()

        assert bush.was_kicked is False
        assert ally.effective_power == 2  # No pump
        assert not ally.has_keyword("HASTE")

    def test_cast_with_kicker_pumps_team(self):
        """Bushwhacker with kicker: all creatures get +1/+0 and haste."""
        game = setup_game_with_mana(p1_mana={"R": 2})
        bush = self._make_bushwhacker(game)
        ally = Card(card_id=801, name="Bear", owner_id=1, power=2, toughness=2,
                    types=("CREATURE",), controller_id=1)
        game.players[0].zone(ZoneType.BATTLEFIELD).add(ally)

        game.action.cast_spell(bush, game.players[0])
        game.action.resolve_top_of_stack()

        assert bush.was_kicked is True
        assert ally.effective_power == 3  # 2 + 1 from pump
        assert ally.effective_toughness == 2  # toughness unchanged
        assert ally.has_keyword("HASTE")
        # Bushwhacker itself should also be pumped
        assert bush.effective_power == 2  # 1 + 1

    def test_kicker_pump_wears_off_at_eot(self):
        """Pump effect from kicked Bushwhacker wears off at end of turn cleanup."""
        game = setup_game_with_mana(p1_mana={"R": 2})
        bush = self._make_bushwhacker(game)
        ally = Card(card_id=801, name="Bear", owner_id=1, power=2, toughness=2,
                    types=("CREATURE",), controller_id=1)
        game.players[0].zone(ZoneType.BATTLEFIELD).add(ally)

        game.action.cast_spell(bush, game.players[0])
        game.action.resolve_top_of_stack()
        assert ally.effective_power == 3  # pumped

        # Simulate end-of-turn cleanup
        ally.cleanup_temporary_effects()
        assert ally.effective_power == 2  # pump worn off
        assert not ally.has_keyword("HASTE")  # granted keyword gone


class TestBurstLightning:
    """Test Burst Lightning: {R} instant, kicker 4. Deals 2 (or 4 if kicked)."""

    def _make_burst(self, game: Game) -> Card:
        return add_card_to_hand(game, 0,
                                name="Burst Lightning",
                                mana_cost="R",
                                types=("INSTANT",),
                                kicker_cost="4",
                                target_types=("creature", "player"))

    def test_without_kicker_deals_2(self):
        """Burst Lightning without kicker → 2 damage."""
        game = setup_game_with_mana(p1_mana={"R": 1})
        bolt = self._make_burst(game)
        target = Card(card_id=800, name="Bear", owner_id=2, power=2, toughness=5,
                      types=("CREATURE",), controller_id=2)
        game.players[1].zone(ZoneType.BATTLEFIELD).add(target)

        game.action.cast_spell(bolt, game.players[0], target=target)
        game.action.resolve_top_of_stack()

        assert bolt.was_kicked is False
        assert target.damage_marked == 2

    def test_with_kicker_deals_4(self):
        """Burst Lightning with kicker → 4 damage."""
        game = setup_game_with_mana(p1_mana={"R": 1, "W": 4})
        bolt = self._make_burst(game)
        target = Card(card_id=800, name="Bear", owner_id=2, power=2, toughness=5,
                      types=("CREATURE",), controller_id=2)
        game.players[1].zone(ZoneType.BATTLEFIELD).add(target)

        game.action.cast_spell(bolt, game.players[0], target=target)
        game.action.resolve_top_of_stack()

        assert bolt.was_kicked is True
        assert target.damage_marked == 4


# ===========================================================================
# Phase 2: X Cost Tests
# ===========================================================================


class TestManaCostXParsing:
    """Test ManaCost.parse() with X in cost strings."""

    def test_parse_xr(self):
        """'XR' → x_count=1, colored R=1, generic=0."""
        cost = ManaCost.parse("XR")
        assert cost.x_count == 1
        assert cost.colored == {"R": 1}
        assert cost.generic == 0

    def test_parse_xxr(self):
        """'XXR' → x_count=2, colored R=1, generic=0."""
        cost = ManaCost.parse("XXR")
        assert cost.x_count == 2
        assert cost.colored == {"R": 1}
        assert cost.generic == 0

    def test_parse_just_x(self):
        """'X' → x_count=1, no colored, generic=0."""
        cost = ManaCost.parse("X")
        assert cost.x_count == 1
        assert cost.colored == {}
        assert cost.generic == 0

    def test_parse_2xg(self):
        """'2XG' → x_count=1, colored G=1, generic=2."""
        cost = ManaCost.parse("2XG")
        assert cost.x_count == 1
        assert cost.colored == {"G": 1}
        assert cost.generic == 2

    def test_parse_no_x_backward_compat(self):
        """'3WU' → x_count=0, existing behavior."""
        cost = ManaCost.parse("3WU")
        assert cost.x_count == 0
        assert cost.colored == {"W": 1, "U": 1}
        assert cost.generic == 3

    def test_parse_empty_string(self):
        """Empty string → x_count=0."""
        cost = ManaCost.parse("")
        assert cost.x_count == 0

    def test_parse_xrg(self):
        """'XRG' → x_count=1, colored R=1 G=1."""
        cost = ManaCost.parse("XRG")
        assert cost.x_count == 1
        assert cost.colored == {"R": 1, "G": 1}
        assert cost.generic == 0


class TestXCostCasting:
    """Test X value selection during spell casting."""

    def test_x_cost_auto_maximize(self):
        """Card with 'XR' cost, player has 5 mana (4G+1R) → X=4."""
        game = setup_game_with_mana(p1_mana={"R": 1, "G": 4})
        card = add_card_to_hand(game, 0,
                                name="Fireball",
                                mana_cost="XR",
                                types=("SORCERY",),
                                target_types=("creature", "player"))
        target = Card(card_id=800, name="Bear", owner_id=2, power=2, toughness=2,
                      types=("CREATURE",), controller_id=2)
        game.players[1].zone(ZoneType.BATTLEFIELD).add(target)

        game.action.cast_spell(card, game.players[0], target=target)
        assert card.x_value == 4
        assert game.players[0].mana_pool.total_mana() == 0  # All mana spent

    def test_x_cost_only_colored_available(self):
        """Card with 'XR' cost, player has only R → X=0."""
        game = setup_game_with_mana(p1_mana={"R": 1})
        card = add_card_to_hand(game, 0,
                                name="Fireball",
                                mana_cost="XR",
                                types=("SORCERY",),
                                target_types=("creature", "player"))
        target = Card(card_id=800, name="Bear", owner_id=2, power=2, toughness=2,
                      types=("CREATURE",), controller_id=2)
        game.players[1].zone(ZoneType.BATTLEFIELD).add(target)

        game.action.cast_spell(card, game.players[0], target=target)
        assert card.x_value == 0

    def test_xx_cost_splitting(self):
        """Card with 'XXR' cost, player has 5 mana → X=2 (4 generic split as 2+2, plus R)."""
        game = setup_game_with_mana(p1_mana={"R": 1, "G": 4})
        card = add_card_to_hand(game, 0,
                                name="XX Spell",
                                mana_cost="XXR",
                                types=("SORCERY",),
                                target_types=("creature", "player"))
        target = Card(card_id=800, name="Bear", owner_id=2, power=2, toughness=2,
                      types=("CREATURE",), controller_id=2)
        game.players[1].zone(ZoneType.BATTLEFIELD).add(target)

        game.action.cast_spell(card, game.players[0], target=target)
        assert card.x_value == 2  # (5 total - 1R) / 2 = 2
        assert game.players[0].mana_pool.total_mana() == 0

    def test_x_cost_castable_with_x_zero(self):
        """Card with X cost is castable even when X would be 0."""
        game = setup_game_with_mana(p1_mana={"R": 1})
        card = add_card_to_hand(game, 0,
                                name="Fireball",
                                mana_cost="XR",
                                types=("SORCERY",),
                                target_types=("creature", "player"))
        # Should be castable (X=0 is legal)
        actions = game.legal_actions()
        cast_actions = [a for a in actions if a.startswith("cast:")]
        card_cast_actions = [a for a in cast_actions if str(card.card_id) in a]
        assert len(card_cast_actions) > 0  # Fireball should be castable


class TestFireball:
    """Test Fireball: {XR} sorcery, deal X damage to any target."""

    def _make_fireball(self, game: Game) -> Card:
        return add_card_to_hand(game, 0,
                                name="Fireball",
                                mana_cost="XR",
                                types=("SORCERY",),
                                target_types=("creature", "player"))

    def test_fireball_x3_deals_3(self):
        """Fireball with X=3 → deal 3 damage to creature."""
        game = setup_game_with_mana(p1_mana={"R": 1, "G": 3})
        fireball = self._make_fireball(game)
        target = Card(card_id=800, name="Bear", owner_id=2, power=2, toughness=5,
                      types=("CREATURE",), controller_id=2)
        game.players[1].zone(ZoneType.BATTLEFIELD).add(target)

        game.action.cast_spell(fireball, game.players[0], target=target)
        game.action.resolve_top_of_stack()

        assert fireball.x_value == 3
        assert target.damage_marked == 3

    def test_fireball_x0_deals_0(self):
        """Fireball with X=0 → legal but deals 0 damage."""
        game = setup_game_with_mana(p1_mana={"R": 1})
        fireball = self._make_fireball(game)
        target = Card(card_id=800, name="Bear", owner_id=2, power=2, toughness=5,
                      types=("CREATURE",), controller_id=2)
        game.players[1].zone(ZoneType.BATTLEFIELD).add(target)

        game.action.cast_spell(fireball, game.players[0], target=target)
        game.action.resolve_top_of_stack()

        assert fireball.x_value == 0
        assert target.damage_marked == 0

    def test_fireball_x5_to_player(self):
        """Fireball with X=5 targeting a player → player loses 5 life."""
        game = setup_game_with_mana(p1_mana={"R": 1, "G": 5})
        fireball = self._make_fireball(game)
        opponent = game.players[1]
        starting_life = opponent.life

        game.action.cast_spell(fireball, game.players[0], target=opponent)
        game.action.resolve_top_of_stack()

        assert fireball.x_value == 5
        assert opponent.life == starting_life - 5


class TestApocalypseHydra:
    """Test Apocalypse Hydra: {XRG} 0/0, enters with X +1/+1 counters."""

    def _make_hydra(self, game: Game) -> Card:
        return add_card_to_hand(game, 0,
                                name="Apocalypse Hydra",
                                mana_cost="XRG",
                                types=("CREATURE",),
                                subtypes=("Hydra", "Beast"),
                                power=0, toughness=0)

    def test_hydra_x3_enters_as_3_3(self):
        """Hydra with X=3 → enters as 3/3 (0/0 + 3 P1P1 counters)."""
        game = setup_game_with_mana(p1_mana={"R": 1, "G": 4})  # 5 total, RG base → X=3
        hydra = self._make_hydra(game)

        game.action.cast_spell(hydra, game.players[0])
        game.action.resolve_top_of_stack()

        assert hydra.x_value == 3
        assert hydra.counters.get("P1P1", 0) == 3
        assert hydra.effective_power == 3
        assert hydra.effective_toughness == 3

    def test_hydra_x5_enters_as_5_5(self):
        """Hydra with X=5 → enters as 5/5."""
        game = setup_game_with_mana(p1_mana={"R": 1, "G": 1, "W": 5})  # 7 total, RG base → X=5
        hydra = self._make_hydra(game)

        game.action.cast_spell(hydra, game.players[0])
        game.action.resolve_top_of_stack()

        assert hydra.x_value == 5
        assert hydra.counters.get("P1P1", 0) == 5
        assert hydra.effective_power == 5
        assert hydra.effective_toughness == 5


# ===========================================================================
# Phase 3: Stun Counter Tests
# ===========================================================================


class TestStunCounters:
    """Test stun counters preventing untap."""

    def test_stun_counter_prevents_untap(self):
        """Creature with 1 stun counter: does not untap, counter removed."""
        game = build_game()
        player = game.players[0]
        creature = Card(card_id=800, name="Bear", owner_id=1, power=2, toughness=2,
                        types=("CREATURE",), controller_id=1)
        player.zone(ZoneType.BATTLEFIELD).add(creature)
        creature.tap()
        creature.add_counters("STUN", 1)

        player.untap_step()

        assert creature.tapped is True  # Did NOT untap
        assert creature.counters.get("STUN", 0) == 0  # Stun counter removed

    def test_two_stun_counters_takes_two_untaps(self):
        """Creature with 2 stun counters: stays tapped for 2 untap steps."""
        game = build_game()
        player = game.players[0]
        creature = Card(card_id=800, name="Bear", owner_id=1, power=2, toughness=2,
                        types=("CREATURE",), controller_id=1)
        player.zone(ZoneType.BATTLEFIELD).add(creature)
        creature.tap()
        creature.add_counters("STUN", 2)

        # First untap: remove 1 stun, stays tapped
        player.untap_step()
        assert creature.tapped is True
        assert creature.counters.get("STUN", 0) == 1

        # Need to re-tap for next untap step check (it's still tapped)
        # Second untap: remove 1 stun, stays tapped
        player.untap_step()
        assert creature.tapped is True
        assert creature.counters.get("STUN", 0) == 0

        # Third untap: no stun counters, actually untaps
        player.untap_step()
        assert creature.tapped is False

    def test_no_stun_counter_untaps_normally(self):
        """Creature without stun counter untaps normally."""
        game = build_game()
        player = game.players[0]
        creature = Card(card_id=800, name="Bear", owner_id=1, power=2, toughness=2,
                        types=("CREATURE",), controller_id=1)
        player.zone(ZoneType.BATTLEFIELD).add(creature)
        creature.tap()

        player.untap_step()
        assert creature.tapped is False

    def test_stun_counter_on_land(self):
        """Stun counter on a tapped land prevents untap."""
        game = build_game()
        player = game.players[0]
        land = Card(card_id=800, name="Mountain", owner_id=1,
                    types=("LAND",), mana_production="R")
        player.zone(ZoneType.BATTLEFIELD).add(land)
        land.tap()
        land.add_counters("STUN", 1)

        player.untap_step()
        assert land.tapped is True
        assert land.counters.get("STUN", 0) == 0


class TestFrostBreath:
    """Test Frost Breath: {2U} instant, tap target + stun counter."""

    def test_frost_breath_taps_and_stuns(self):
        """Frost Breath taps creature and puts stun counter on it."""
        game = setup_game_with_mana(p1_mana={"U": 1, "W": 2})
        frost = add_card_to_hand(game, 0,
                                 name="Frost Breath",
                                 mana_cost="2U",
                                 types=("INSTANT",),
                                 target_types=("creature",))
        target = Card(card_id=800, name="Bear", owner_id=2, power=2, toughness=2,
                      types=("CREATURE",), controller_id=2)
        game.players[1].zone(ZoneType.BATTLEFIELD).add(target)

        game.action.cast_spell(frost, game.players[0], target=target)
        game.action.resolve_top_of_stack()

        assert target.tapped is True
        assert target.counters.get("STUN", 0) == 1

    def test_frost_breath_stays_tapped_next_untap(self):
        """After Frost Breath, creature stays tapped through next untap step."""
        game = setup_game_with_mana(p1_mana={"U": 1, "W": 2})
        frost = add_card_to_hand(game, 0,
                                 name="Frost Breath",
                                 mana_cost="2U",
                                 types=("INSTANT",),
                                 target_types=("creature",))
        target = Card(card_id=800, name="Bear", owner_id=2, power=2, toughness=2,
                      types=("CREATURE",), controller_id=2)
        game.players[1].zone(ZoneType.BATTLEFIELD).add(target)

        game.action.cast_spell(frost, game.players[0], target=target)
        game.action.resolve_top_of_stack()

        # Opponent's untap step: stun counter removed but stays tapped
        game.players[1].untap_step()
        assert target.tapped is True
        assert target.counters.get("STUN", 0) == 0

        # Next untap step: finally untaps
        game.players[1].untap_step()
        assert target.tapped is False


# ===========================================================================
# Phase 4: -1/-1 Counter Tests
# ===========================================================================


class TestMinusOneCounters:
    """Test -1/-1 counters on effective P/T calculation."""

    def test_m1m1_reduces_power_toughness(self):
        """Creature with 1 M1M1 counter has reduced P/T."""
        creature = Card(card_id=800, name="Bear", owner_id=1, power=2, toughness=2,
                        types=("CREATURE",))
        creature.add_counters("M1M1", 1)
        assert creature.effective_power == 1
        assert creature.effective_toughness == 1

    def test_m1m1_and_p1p1_offset(self):
        """Creature with P1P1 and M1M1 counters: they offset in effective stats."""
        creature = Card(card_id=800, name="Bear", owner_id=1, power=2, toughness=2,
                        types=("CREATURE",))
        creature.add_counters("P1P1", 2)
        creature.add_counters("M1M1", 1)
        # 2 + 2(P1P1) - 1(M1M1) = 3
        assert creature.effective_power == 3
        assert creature.effective_toughness == 3

    def test_m1m1_brings_to_zero(self):
        """2/2 creature with 2 M1M1 counters → 0/0 effective stats."""
        creature = Card(card_id=800, name="Bear", owner_id=1, power=2, toughness=2,
                        types=("CREATURE",))
        creature.add_counters("M1M1", 2)
        assert creature.effective_power == 0
        assert creature.effective_toughness == 0

    def test_m1m1_clamped_at_zero(self):
        """Effective stats don't go negative (clamped at 0)."""
        creature = Card(card_id=800, name="Bear", owner_id=1, power=2, toughness=2,
                        types=("CREATURE",))
        creature.add_counters("M1M1", 5)
        assert creature.effective_power == 0
        assert creature.effective_toughness == 0


class TestMinusOneCountersSBA:
    """Test -1/-1 counters interacting with state-based actions."""

    def test_m1m1_kills_creature_via_sba(self):
        """2/2 with 2 M1M1 counters → 0/0 toughness → dies to SBA."""
        game = build_game()
        player = game.players[0]
        creature = Card(card_id=800, name="Bear", owner_id=1, power=2, toughness=2,
                        types=("CREATURE",), controller_id=1)
        player.zone(ZoneType.BATTLEFIELD).add(creature)
        creature.add_counters("M1M1", 2)

        game.state_based_actions.check()

        # Creature should be in graveyard
        assert creature.zone is not None
        assert creature.zone.zone_type == ZoneType.GRAVEYARD

    def test_m1m1_excess_kills_creature(self):
        """2/2 with 3 M1M1 counters → effective toughness -1 (clamped 0) → dies."""
        game = build_game()
        player = game.players[0]
        creature = Card(card_id=800, name="Bear", owner_id=1, power=2, toughness=2,
                        types=("CREATURE",), controller_id=1)
        player.zone(ZoneType.BATTLEFIELD).add(creature)
        creature.add_counters("M1M1", 3)

        game.state_based_actions.check()

        assert creature.zone is not None
        assert creature.zone.zone_type == ZoneType.GRAVEYARD

    def test_counter_annihilation(self):
        """Creature with 3 P1P1 and 2 M1M1 → annihilate 2 of each, left with 1 P1P1."""
        game = build_game()
        player = game.players[0]
        creature = Card(card_id=800, name="Bear", owner_id=1, power=2, toughness=2,
                        types=("CREATURE",), controller_id=1)
        player.zone(ZoneType.BATTLEFIELD).add(creature)
        creature.add_counters("P1P1", 3)
        creature.add_counters("M1M1", 2)

        game.state_based_actions.check()

        # Counter annihilation: min(3,2)=2 removed from each → 1 P1P1, 0 M1M1
        assert creature.counters.get("P1P1", 0) == 1
        assert creature.counters.get("M1M1", 0) == 0
        # Creature survives (2 + 1 P1P1 = 3/3)
        assert creature.zone.zone_type == ZoneType.BATTLEFIELD

    def test_counter_annihilation_equal(self):
        """Equal P1P1 and M1M1 counters: all annihilated."""
        game = build_game()
        player = game.players[0]
        creature = Card(card_id=800, name="Bear", owner_id=1, power=2, toughness=2,
                        types=("CREATURE",), controller_id=1)
        player.zone(ZoneType.BATTLEFIELD).add(creature)
        creature.add_counters("P1P1", 2)
        creature.add_counters("M1M1", 2)

        game.state_based_actions.check()

        assert creature.counters.get("P1P1", 0) == 0
        assert creature.counters.get("M1M1", 0) == 0
        # Creature still alive (base 2/2)
        assert creature.zone.zone_type == ZoneType.BATTLEFIELD


class TestGrimAffliction:
    """Test Grim Affliction: {2B} instant, put -1/-1 counter on target creature."""

    def _make_grim(self, game: Game) -> Card:
        return add_card_to_hand(game, 0,
                                name="Grim Affliction",
                                mana_cost="2B",
                                types=("INSTANT",),
                                target_types=("creature",))

    def test_grim_reduces_stats(self):
        """Cast on 2/2 → becomes 1/1."""
        game = setup_game_with_mana(p1_mana={"B": 1, "W": 2})
        grim = self._make_grim(game)
        target = Card(card_id=800, name="Bear", owner_id=2, power=2, toughness=2,
                      types=("CREATURE",), controller_id=2)
        game.players[1].zone(ZoneType.BATTLEFIELD).add(target)

        game.action.cast_spell(grim, game.players[0], target=target)
        game.action.resolve_top_of_stack()

        assert target.counters.get("M1M1", 0) == 1
        assert target.effective_power == 1
        assert target.effective_toughness == 1

    def test_grim_kills_1_1(self):
        """Cast on 1/1 → becomes 0/0, dies to SBA."""
        game = setup_game_with_mana(p1_mana={"B": 1, "W": 2})
        grim = self._make_grim(game)
        target = Card(card_id=800, name="Elf", owner_id=2, power=1, toughness=1,
                      types=("CREATURE",), controller_id=2)
        game.players[1].zone(ZoneType.BATTLEFIELD).add(target)

        game.action.cast_spell(grim, game.players[0], target=target)
        game.action.resolve_top_of_stack()

        # SBA should have moved it to graveyard
        assert target.zone is not None
        assert target.zone.zone_type == ZoneType.GRAVEYARD

    def test_grim_on_creature_with_p1p1(self):
        """Cast on creature with P1P1 counter → counters annihilate."""
        game = setup_game_with_mana(p1_mana={"B": 1, "W": 2})
        grim = self._make_grim(game)
        target = Card(card_id=800, name="Bear", owner_id=2, power=2, toughness=2,
                      types=("CREATURE",), controller_id=2)
        game.players[1].zone(ZoneType.BATTLEFIELD).add(target)
        target.add_counters("P1P1", 1)

        game.action.cast_spell(grim, game.players[0], target=target)
        game.action.resolve_top_of_stack()

        # SBA annihilates the P1P1 and M1M1 counters
        assert target.counters.get("P1P1", 0) == 0
        assert target.counters.get("M1M1", 0) == 0
        # Creature back to base 2/2
        assert target.effective_power == 2
        assert target.effective_toughness == 2
