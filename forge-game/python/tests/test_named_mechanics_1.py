"""Tests for named mechanics: Landfall, Prowess, Raid (W2 Sprint 2)."""

from __future__ import annotations

from forge2p.card import Card, TemporaryEffect
from forge2p.game import Game
from forge2p.phase import PhaseType
from forge2p.player import Player
from forge2p.rules import GameRules
from forge2p.zone import ZoneType

from .helpers import advance_to_phase, build_game, build_player


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def make_creature(card_id: int, name: str, owner_id: int, power: int, toughness: int,
                  mana_cost: str = "1", keywords: list[str] | None = None) -> Card:
    """Create a creature card with given stats."""
    card = Card(
        card_id=card_id,
        name=name,
        owner_id=owner_id,
        mana_cost=mana_cost,
        types=("Creature",),
        power=power,
        toughness=toughness,
    )
    if keywords:
        card.keywords = set(keywords)
    return card


def make_land(card_id: int, name: str, owner_id: int, mana_production: str = "G") -> Card:
    """Create a basic land card."""
    return Card(
        card_id=card_id,
        name=name,
        owner_id=owner_id,
        mana_cost="",
        types=("Land",),
        mana_production=mana_production,
    )


def setup_combat_game() -> Game:
    """Build a game and advance to DECLARE_ATTACKERS phase."""
    game = build_game()
    advance_to_phase(game, PhaseType.DECLARE_ATTACKERS)
    return game


# ===========================================================================
# Phase 1: attacked_this_turn tracking
# ===========================================================================

class TestAttackedThisTurn:
    """Tests for the attacked_this_turn flag on Game."""

    def test_initially_false_for_both_players(self):
        game = build_game()
        p1 = game.players[0]
        p2 = game.players[1]
        assert game.player_attacked_this_turn(p1.player_id) is False
        assert game.player_attacked_this_turn(p2.player_id) is False

    def test_true_after_declaring_attackers(self):
        game = build_game()
        p1 = game.players[0]
        # Put a creature on P1's battlefield
        creature = make_creature(900, "Attacker", p1.player_id, 2, 2)
        creature.controller_id = p1.player_id
        p1.zone(ZoneType.BATTLEFIELD).add(creature)
        creature.summoning_sick = False

        advance_to_phase(game, PhaseType.DECLARE_ATTACKERS)
        game.declare_attackers([creature.card_id])

        assert game.player_attacked_this_turn(p1.player_id) is True

    def test_does_not_affect_other_player(self):
        game = build_game()
        p1 = game.players[0]
        p2 = game.players[1]
        # Put a creature on P1's battlefield
        creature = make_creature(900, "Attacker", p1.player_id, 2, 2)
        creature.controller_id = p1.player_id
        p1.zone(ZoneType.BATTLEFIELD).add(creature)
        creature.summoning_sick = False

        advance_to_phase(game, PhaseType.DECLARE_ATTACKERS)
        game.declare_attackers([creature.card_id])

        assert game.player_attacked_this_turn(p1.player_id) is True
        assert game.player_attacked_this_turn(p2.player_id) is False

    def test_resets_at_end_of_turn(self):
        game = build_game()
        p1 = game.players[0]
        # Put a creature on P1's battlefield
        creature = make_creature(900, "Attacker", p1.player_id, 2, 2)
        creature.controller_id = p1.player_id
        p1.zone(ZoneType.BATTLEFIELD).add(creature)
        creature.summoning_sick = False

        advance_to_phase(game, PhaseType.DECLARE_ATTACKERS)
        game.declare_attackers([creature.card_id])
        assert game.player_attacked_this_turn(p1.player_id) is True

        # Advance to CLEANUP (end of turn) — flag should reset
        advance_to_phase(game, PhaseType.CLEANUP)
        # After cleanup, on the next turn start (UNTAP), flag is reset
        game.advance_phase()  # moves past CLEANUP into next turn's UNTAP
        assert game.player_attacked_this_turn(p1.player_id) is False


# ===========================================================================
# Phase 2: Landfall
# ===========================================================================

def _place_on_battlefield(game: Game, card: Card, player: Player) -> None:
    """Put a card directly onto a player's battlefield and register triggers."""
    card.controller_id = player.player_id
    battlefield = player.zone(ZoneType.BATTLEFIELD)
    game.action.change_zone(card, battlefield, cause="test-setup")


class TestLandfall:
    """Tests for the Landfall triggered ability."""

    def test_scythe_leopard_gets_buff_on_land_play(self):
        """Play a land → Scythe Leopard gets +1/+1 until end of turn."""
        game = build_game()
        p1 = game.players[0]

        # Put Scythe Leopard on battlefield
        leopard = make_creature(800, "Scythe Leopard", p1.player_id, 1, 1, mana_cost="G")
        _place_on_battlefield(game, leopard, p1)
        leopard.summoning_sick = False

        assert leopard.power == 1
        assert leopard.toughness == 1

        # Advance to main phase and play a land
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        forest = make_land(801, "Forest", p1.player_id, "G")
        p1.zone(ZoneType.HAND).add(forest)
        game.action.play_land(forest, p1)

        # Leopard should now be 2/2
        effective_power = leopard.power + sum(e.power_mod for e in leopard.temporary_effects)
        effective_toughness = leopard.toughness + sum(e.toughness_mod for e in leopard.temporary_effects)
        assert effective_power == 2
        assert effective_toughness == 2

    def test_scythe_leopard_bonus_is_temporary(self):
        """Landfall bonus goes away at end of turn."""
        game = build_game()
        p1 = game.players[0]

        leopard = make_creature(800, "Scythe Leopard", p1.player_id, 1, 1, mana_cost="G")
        _place_on_battlefield(game, leopard, p1)
        leopard.summoning_sick = False

        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        forest = make_land(801, "Forest", p1.player_id, "G")
        p1.zone(ZoneType.HAND).add(forest)
        game.action.play_land(forest, p1)

        # Verify buff is there
        assert len(leopard.temporary_effects) == 1

        # Advance to cleanup → temporary effects removed
        advance_to_phase(game, PhaseType.CLEANUP)
        assert len(leopard.temporary_effects) == 0
        assert leopard.power == 1
        assert leopard.toughness == 1

    def test_opponent_land_does_not_trigger_your_landfall(self):
        """Opponent playing a land does NOT trigger your Landfall."""
        game = build_game()
        p1 = game.players[0]
        p2 = game.players[1]

        leopard = make_creature(800, "Scythe Leopard", p1.player_id, 1, 1, mana_cost="G")
        _place_on_battlefield(game, leopard, p1)
        leopard.summoning_sick = False

        # Simulate opponent playing a land by moving it to their battlefield
        opp_forest = make_land(802, "Forest", p2.player_id, "G")
        opp_forest.controller_id = p2.player_id
        p2.zone(ZoneType.HAND).add(opp_forest)
        # Advance to main phase — P1 is active
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        # Manually move opponent's land to battlefield (simulating their play)
        game.action.change_zone(opp_forest, p2.zone(ZoneType.BATTLEFIELD), cause="play-land")

        # Leopard should still be 1/1 — no landfall trigger
        effective_power = leopard.power + sum(e.power_mod for e in leopard.temporary_effects)
        assert effective_power == 1


class TestTerritorialScythecat:
    """Tests for Territorial Scythecat — Landfall +1/+1."""

    def test_scythecat_gets_buff_on_land_play(self):
        """Play a land → Territorial Scythecat gets +1/+1 (becomes 3/3)."""
        game = build_game()
        p1 = game.players[0]

        cat = make_creature(810, "Territorial Scythecat", p1.player_id, 2, 2, mana_cost="1G")
        _place_on_battlefield(game, cat, p1)
        cat.summoning_sick = False

        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        forest = make_land(811, "Forest", p1.player_id, "G")
        p1.zone(ZoneType.HAND).add(forest)
        game.action.play_land(forest, p1)

        effective_power = cat.power + sum(e.power_mod for e in cat.temporary_effects)
        effective_toughness = cat.toughness + sum(e.toughness_mod for e in cat.temporary_effects)
        assert effective_power == 3
        assert effective_toughness == 3

    def test_scythecat_bonus_is_temporary(self):
        """Landfall bonus goes away at end of turn."""
        game = build_game()
        p1 = game.players[0]

        cat = make_creature(810, "Territorial Scythecat", p1.player_id, 2, 2, mana_cost="1G")
        _place_on_battlefield(game, cat, p1)
        cat.summoning_sick = False

        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        forest = make_land(811, "Forest", p1.player_id, "G")
        p1.zone(ZoneType.HAND).add(forest)
        game.action.play_land(forest, p1)

        assert len(cat.temporary_effects) == 1

        advance_to_phase(game, PhaseType.CLEANUP)
        assert len(cat.temporary_effects) == 0
        assert cat.power == 2
        assert cat.toughness == 2


# ===========================================================================
# Phase 3: Prowess
# ===========================================================================

def make_instant(card_id: int, name: str, owner_id: int, mana_cost: str = "R") -> Card:
    """Create a simple instant spell."""
    return Card(
        card_id=card_id,
        name=name,
        owner_id=owner_id,
        mana_cost=mana_cost,
        types=("Instant",),
    )


def make_sorcery(card_id: int, name: str, owner_id: int, mana_cost: str = "R") -> Card:
    """Create a simple sorcery spell."""
    return Card(
        card_id=card_id,
        name=name,
        owner_id=owner_id,
        mana_cost=mana_cost,
        types=("Sorcery",),
    )


class TestProwess:
    """Tests for the Prowess triggered ability."""

    def _setup_prowess_game(self):
        """Set up a game with Monastery Swiftspear on P1's battlefield and mana available."""
        game = build_game()
        p1 = game.players[0]

        swiftspear = make_creature(820, "Monastery Swiftspear", p1.player_id, 1, 2,
                                   mana_cost="R", keywords=["HASTE"])
        _place_on_battlefield(game, swiftspear, p1)
        swiftspear.summoning_sick = False

        # Give P1 mana to cast spells
        mountain = make_land(821, "Mountain", p1.player_id, "R")
        mountain.controller_id = p1.player_id
        p1.zone(ZoneType.BATTLEFIELD).add(mountain)
        mountain.summoning_sick = False

        return game, p1, swiftspear

    def test_prowess_triggers_on_instant(self):
        """Cast an instant → Monastery Swiftspear gets +1/+1."""
        game, p1, swiftspear = self._setup_prowess_game()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)

        bolt = make_instant(830, "Lightning Bolt", p1.player_id, "R")
        bolt.target_types = ("CREATURE",)
        p1.zone(ZoneType.HAND).add(bolt)

        # Need a target for Lightning Bolt — use an opponent creature
        p2 = game.players[1]
        target_creature = make_creature(831, "Dummy", p2.player_id, 3, 3)
        _place_on_battlefield(game, target_creature, p2)

        game.action.cast_spell(bolt, p1, target=target_creature)

        effective_power = swiftspear.power + sum(e.power_mod for e in swiftspear.temporary_effects)
        effective_toughness = swiftspear.toughness + sum(e.toughness_mod for e in swiftspear.temporary_effects)
        assert effective_power == 2
        assert effective_toughness == 3

    def test_prowess_stacks_on_multiple_casts(self):
        """Cast two noncreature spells → gets +2/+2 (stacks)."""
        game, p1, swiftspear = self._setup_prowess_game()

        # Add a second mountain for mana
        mountain2 = make_land(822, "Mountain", p1.player_id, "R")
        mountain2.controller_id = p1.player_id
        p1.zone(ZoneType.BATTLEFIELD).add(mountain2)
        mountain2.summoning_sick = False

        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)

        # Need targets
        p2 = game.players[1]
        target1 = make_creature(832, "Dummy1", p2.player_id, 5, 5)
        _place_on_battlefield(game, target1, p2)
        target2 = make_creature(833, "Dummy2", p2.player_id, 5, 5)
        _place_on_battlefield(game, target2, p2)

        bolt1 = make_instant(834, "Lightning Bolt", p1.player_id, "R")
        bolt1.target_types = ("CREATURE",)
        p1.zone(ZoneType.HAND).add(bolt1)
        game.action.cast_spell(bolt1, p1, target=target1)

        bolt2 = make_instant(835, "Lightning Bolt", p1.player_id, "R")
        bolt2.target_types = ("CREATURE",)
        p1.zone(ZoneType.HAND).add(bolt2)
        game.action.cast_spell(bolt2, p1, target=target2)

        effective_power = swiftspear.power + sum(e.power_mod for e in swiftspear.temporary_effects)
        effective_toughness = swiftspear.toughness + sum(e.toughness_mod for e in swiftspear.temporary_effects)
        assert effective_power == 3  # 1 + 2
        assert effective_toughness == 4  # 2 + 2

    def test_prowess_does_not_trigger_on_creature_cast(self):
        """Cast a creature spell → NO Prowess trigger."""
        game, p1, swiftspear = self._setup_prowess_game()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)

        goblin = make_creature(840, "Goblin Piker", p1.player_id, 2, 1, mana_cost="R")
        p1.zone(ZoneType.HAND).add(goblin)
        game.action.cast_spell(goblin, p1)

        assert len(swiftspear.temporary_effects) == 0

    def test_prowess_does_not_trigger_on_opponent_cast(self):
        """Opponent casting a noncreature spell → NO Prowess trigger for your creature."""
        game, p1, swiftspear = self._setup_prowess_game()
        p2 = game.players[1]

        # Give P2 mana
        p2_mountain = make_land(841, "Mountain", p2.player_id, "R")
        p2_mountain.controller_id = p2.player_id
        p2.zone(ZoneType.BATTLEFIELD).add(p2_mountain)

        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        # Pass priority to P2
        game.pass_priority()

        opp_bolt = make_instant(842, "Lightning Bolt", p2.player_id, "R")
        opp_bolt.target_types = ("CREATURE",)
        p2.zone(ZoneType.HAND).add(opp_bolt)

        target = make_creature(843, "Dummy", p1.player_id, 5, 5)
        _place_on_battlefield(game, target, p1)

        game.action.cast_spell(opp_bolt, p2, target=target)

        assert len(swiftspear.temporary_effects) == 0

    def test_prowess_bonus_is_temporary(self):
        """Prowess bonuses go away at end of turn."""
        game, p1, swiftspear = self._setup_prowess_game()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)

        p2 = game.players[1]
        target = make_creature(850, "Dummy", p2.player_id, 5, 5)
        _place_on_battlefield(game, target, p2)

        bolt = make_instant(851, "Lightning Bolt", p1.player_id, "R")
        bolt.target_types = ("CREATURE",)
        p1.zone(ZoneType.HAND).add(bolt)
        game.action.cast_spell(bolt, p1, target=target)

        assert len(swiftspear.temporary_effects) == 1

        advance_to_phase(game, PhaseType.CLEANUP)
        assert len(swiftspear.temporary_effects) == 0
        assert swiftspear.power == 1
        assert swiftspear.toughness == 2


class TestStormchaserDrake:
    """Tests for Stormchaser Drake — Prowess + Flying."""

    def test_stormchaser_prowess_on_noncreature(self):
        """Cast a noncreature spell → Stormchaser Drake gets +1/+1 (becomes 2/4)."""
        game = build_game()
        p1 = game.players[0]

        drake = make_creature(860, "Stormchaser Drake", p1.player_id, 1, 3,
                              mana_cost="1U", keywords=["FLYING"])
        _place_on_battlefield(game, drake, p1)
        drake.summoning_sick = False

        # Give mana
        island = make_land(861, "Island", p1.player_id, "U")
        island.controller_id = p1.player_id
        p1.zone(ZoneType.BATTLEFIELD).add(island)

        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)

        p2 = game.players[1]
        target = make_creature(862, "Dummy", p2.player_id, 5, 5)
        _place_on_battlefield(game, target, p2)

        # Cast a noncreature spell (we'll use a generic instant)
        spell = Card(card_id=863, name="Unsummon", owner_id=p1.player_id,
                     mana_cost="U", types=("Instant",), target_types=("CREATURE",))
        p1.zone(ZoneType.HAND).add(spell)
        game.action.cast_spell(spell, p1, target=target)

        effective_power = drake.power + sum(e.power_mod for e in drake.temporary_effects)
        effective_toughness = drake.toughness + sum(e.toughness_mod for e in drake.temporary_effects)
        assert effective_power == 2
        assert effective_toughness == 4

    def test_stormchaser_bonus_is_temporary(self):
        """Prowess bonus goes away at cleanup."""
        game = build_game()
        p1 = game.players[0]

        drake = make_creature(860, "Stormchaser Drake", p1.player_id, 1, 3,
                              mana_cost="1U", keywords=["FLYING"])
        _place_on_battlefield(game, drake, p1)
        drake.summoning_sick = False

        island = make_land(861, "Island", p1.player_id, "U")
        island.controller_id = p1.player_id
        p1.zone(ZoneType.BATTLEFIELD).add(island)

        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)

        p2 = game.players[1]
        target = make_creature(862, "Dummy", p2.player_id, 5, 5)
        _place_on_battlefield(game, target, p2)

        spell = Card(card_id=863, name="Unsummon", owner_id=p1.player_id,
                     mana_cost="U", types=("Instant",), target_types=("CREATURE",))
        p1.zone(ZoneType.HAND).add(spell)
        game.action.cast_spell(spell, p1, target=target)

        assert len(drake.temporary_effects) == 1

        advance_to_phase(game, PhaseType.CLEANUP)
        assert len(drake.temporary_effects) == 0
        assert drake.power == 1
        assert drake.toughness == 3


# ===========================================================================
# Phase 4: Raid
# ===========================================================================

class TestRaidMarduHordechief:
    """Tests for Mardu Hordechief — Raid creates 1/1 Warrior token."""

    def _setup_raid_game(self):
        """Set up a game with an attacker on P1's battlefield."""
        game = build_game()
        p1 = game.players[0]

        # Put a creature that can attack
        attacker = make_creature(870, "Attacker", p1.player_id, 2, 2)
        attacker.controller_id = p1.player_id
        p1.zone(ZoneType.BATTLEFIELD).add(attacker)
        attacker.summoning_sick = False

        # Give P1 white mana for casting
        plains1 = make_land(871, "Plains", p1.player_id, "W")
        plains1.controller_id = p1.player_id
        p1.zone(ZoneType.BATTLEFIELD).add(plains1)
        plains2 = make_land(872, "Plains", p1.player_id, "W")
        plains2.controller_id = p1.player_id
        p1.zone(ZoneType.BATTLEFIELD).add(plains2)
        plains3 = make_land(873, "Plains", p1.player_id, "W")
        plains3.controller_id = p1.player_id
        p1.zone(ZoneType.BATTLEFIELD).add(plains3)

        return game, p1

    def test_raid_creates_token_after_attacking(self):
        """Play Mardu Hordechief after attacking → creates a 1/1 Warrior token."""
        game, p1 = self._setup_raid_game()

        # Attack first
        advance_to_phase(game, PhaseType.DECLARE_ATTACKERS)
        game.declare_attackers([870])  # attacker card_id
        assert game.player_attacked_this_turn(p1.player_id) is True

        # Advance to second main phase to cast the creature
        advance_to_phase(game, PhaseType.MAIN_POSTCOMBAT)

        hordechief = make_creature(880, "Mardu Hordechief", p1.player_id, 2, 3, mana_cost="2W")
        p1.zone(ZoneType.HAND).add(hordechief)
        game.action.cast_spell(hordechief, p1)

        # Resolve the spell (move from stack to battlefield)
        game.pass_priority()  # P1 passes
        game.pass_priority()  # P2 passes → resolves

        # Check battlefield for the Warrior token
        battlefield = p1.zone(ZoneType.BATTLEFIELD)
        warriors = [c for c in battlefield if c.name == "Warrior" and c.is_token]
        assert len(warriors) == 1
        assert warriors[0].power == 1
        assert warriors[0].toughness == 1

    def test_raid_no_token_without_attacking(self):
        """Play Mardu Hordechief without attacking → no token created."""
        game, p1 = self._setup_raid_game()

        # Skip combat, go straight to main phase
        advance_to_phase(game, PhaseType.MAIN_POSTCOMBAT)

        hordechief = make_creature(880, "Mardu Hordechief", p1.player_id, 2, 3, mana_cost="2W")
        p1.zone(ZoneType.HAND).add(hordechief)
        game.action.cast_spell(hordechief, p1)

        game.pass_priority()
        game.pass_priority()

        battlefield = p1.zone(ZoneType.BATTLEFIELD)
        warriors = [c for c in battlefield if c.name == "Warrior" and c.is_token]
        assert len(warriors) == 0


class TestRaidWingmateRoc:
    """Tests for Wingmate Roc — Raid creates 3/4 flying Bird token."""

    def test_raid_creates_flying_token_after_attacking(self):
        """Play Wingmate Roc after attacking → creates a 3/4 Bird token with flying."""
        game = build_game()
        p1 = game.players[0]

        attacker = make_creature(870, "Attacker", p1.player_id, 2, 2)
        attacker.controller_id = p1.player_id
        p1.zone(ZoneType.BATTLEFIELD).add(attacker)
        attacker.summoning_sick = False

        # 5 mana (3WW)
        for i in range(5):
            plains = make_land(871 + i, "Plains", p1.player_id, "W")
            plains.controller_id = p1.player_id
            p1.zone(ZoneType.BATTLEFIELD).add(plains)

        advance_to_phase(game, PhaseType.DECLARE_ATTACKERS)
        game.declare_attackers([870])

        advance_to_phase(game, PhaseType.MAIN_POSTCOMBAT)

        roc = make_creature(890, "Wingmate Roc", p1.player_id, 3, 4, mana_cost="3WW",
                            keywords=["FLYING"])
        p1.zone(ZoneType.HAND).add(roc)
        game.action.cast_spell(roc, p1)

        game.pass_priority()
        game.pass_priority()

        battlefield = p1.zone(ZoneType.BATTLEFIELD)
        birds = [c for c in battlefield if c.name == "Bird" and c.is_token]
        assert len(birds) == 1
        assert birds[0].power == 3
        assert birds[0].toughness == 4
        assert birds[0].has_keyword("FLYING")

    def test_raid_no_token_without_attacking(self):
        """Play Wingmate Roc without attacking → no token."""
        game = build_game()
        p1 = game.players[0]

        for i in range(5):
            plains = make_land(871 + i, "Plains", p1.player_id, "W")
            plains.controller_id = p1.player_id
            p1.zone(ZoneType.BATTLEFIELD).add(plains)

        advance_to_phase(game, PhaseType.MAIN_POSTCOMBAT)

        roc = make_creature(890, "Wingmate Roc", p1.player_id, 3, 4, mana_cost="3WW",
                            keywords=["FLYING"])
        p1.zone(ZoneType.HAND).add(roc)
        game.action.cast_spell(roc, p1)

        game.pass_priority()
        game.pass_priority()

        battlefield = p1.zone(ZoneType.BATTLEFIELD)
        birds = [c for c in battlefield if c.name == "Bird" and c.is_token]
        assert len(birds) == 0
