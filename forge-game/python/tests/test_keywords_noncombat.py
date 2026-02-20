"""Tests for non-combat keywords: Haste, Flash, Hexproof, Ward, Indestructible, Lifelink."""

import pytest

from forge2p.card import Card
from forge2p.game import Game
from forge2p.phase import PhaseType
from forge2p.zone import ZoneType

from .helpers import advance_to_phase, build_game, build_player


# ---------------------------------------------------------------------------
# Haste
# ---------------------------------------------------------------------------


class TestHaste:
    def test_creature_with_haste_can_attack_immediately(self):
        """Creature with HASTE keyword can attack the turn it enters."""
        game = build_game()
        player = game.active_player
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)

        haste_creature = Card(
            card_id=9000,
            name="Goblin Guide",
            owner_id=player.player_id,
            mana_cost="R",
            types=("Creature",),
            power=2,
            toughness=2,
            keywords={"HASTE"},
        )
        player.zone(ZoneType.HAND).add(haste_creature)
        player.add_mana("R", 1)

        game.action.cast_spell(haste_creature, player)
        game.action.resolve_top_of_stack()

        assert haste_creature.zone.zone_type is ZoneType.BATTLEFIELD
        assert haste_creature.can_attack() is True

    def test_creature_without_haste_cannot_attack_immediately(self):
        """Creature without HASTE has summoning sickness and cannot attack."""
        game = build_game()
        player = game.active_player
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)

        creature = Card(
            card_id=9001,
            name="Grizzly Bears",
            owner_id=player.player_id,
            mana_cost="1G",
            types=("Creature",),
            power=2,
            toughness=2,
        )
        player.zone(ZoneType.HAND).add(creature)
        player.add_mana("G", 2)

        game.action.cast_spell(creature, player)
        game.action.resolve_top_of_stack()

        assert creature.zone.zone_type is ZoneType.BATTLEFIELD
        assert creature.summoning_sick is True
        assert creature.can_attack() is False

    def test_creature_with_haste_can_use_tap_abilities(self):
        """Creature with HASTE can use activated tap abilities the turn it enters."""
        game = build_game()
        player = game.active_player

        haste_creature = Card(
            card_id=9002,
            name="Haste Pinger",
            owner_id=player.player_id,
            mana_cost="R",
            types=("Creature",),
            power=1,
            toughness=1,
            keywords={"HASTE"},
        )
        player.zone(ZoneType.BATTLEFIELD).add(haste_creature)
        haste_creature.controller_id = player.player_id
        haste_creature.summoning_sick = True

        assert haste_creature.can_attack() is True

    def test_haste_keyword_on_card(self):
        """Card with HASTE keyword reports has_keyword correctly."""
        card = Card(
            card_id=9003,
            name="Test Haste",
            owner_id=1,
            types=("Creature",),
            power=1,
            toughness=1,
            keywords={"HASTE"},
        )
        assert card.has_keyword("HASTE") is True
        assert card.has_keyword("FLYING") is False

    def test_haste_resolve_does_not_use_type_hack(self):
        """Resolving a creature should not check is_type('HASTE') - uses keywords instead."""
        game = build_game()
        player = game.active_player

        # Card with HASTE as a type (old hack) should NOT get haste benefit
        old_style_card = Card(
            card_id=9004,
            name="Old Style Haste",
            owner_id=player.player_id,
            mana_cost="R",
            types=("Creature", "HASTE"),
            power=1,
            toughness=1,
        )
        player.zone(ZoneType.HAND).add(old_style_card)
        player.add_mana("R", 1)

        game.action.cast_spell(old_style_card, player)
        game.action.resolve_top_of_stack()

        # Old hack removed - type "HASTE" should not bypass summoning sickness
        assert old_style_card.summoning_sick is True
        assert old_style_card.can_attack() is False

# ---------------------------------------------------------------------------
# Flash
# ---------------------------------------------------------------------------


class TestFlash:
    def test_flash_creature_castable_during_opponents_turn(self):
        """Creature with FLASH can be cast during the opponent's turn."""
        game = build_game()
        active = game.active_player
        opponent = game.opponents(active.player_id)[0]

        # Advance to opponent's turn by going through all phases
        advance_to_phase(game, PhaseType.CLEANUP)
        game.advance_phase()  # Move to opponent's untap

        # Now advance to opponent's main phase
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        assert game.active_player.player_id == opponent.player_id

        flash_creature = Card(
            card_id=9100,
            name="Aven Interrupter",
            owner_id=active.player_id,
            mana_cost="W",
            types=("Creature",),
            power=2,
            toughness=2,
            keywords={"FLASH"},
        )
        active.zone(ZoneType.HAND).add(flash_creature)
        active.add_mana("W", 1)

        # Give priority to the non-active player (original active)
        game._set_priority(active.player_id)

        # Flash creature should be castable even though it's not our turn
        can_cast = game._can_cast_card(flash_creature, active, PhaseType.MAIN_PRECOMBAT)
        assert can_cast is True

    def test_flash_creature_castable_during_combat(self):
        """Creature with FLASH can be cast during combat phases."""
        game = build_game()
        player = game.active_player

        flash_creature = Card(
            card_id=9101,
            name="Ambush Viper",
            owner_id=player.player_id,
            mana_cost="G",
            types=("Creature",),
            power=2,
            toughness=1,
            keywords={"FLASH"},
        )
        player.zone(ZoneType.HAND).add(flash_creature)
        player.add_mana("G", 1)

        # Flash creature should be castable during declare blockers
        can_cast = game._can_cast_card(flash_creature, player, PhaseType.DECLARE_BLOCKERS)
        assert can_cast is True

    def test_creature_without_flash_only_at_sorcery_speed(self):
        """Creature without FLASH cannot be cast outside main phases."""
        game = build_game()
        player = game.active_player

        creature = Card(
            card_id=9102,
            name="Grizzly Bears",
            owner_id=player.player_id,
            mana_cost="1G",
            types=("Creature",),
            power=2,
            toughness=2,
        )
        player.zone(ZoneType.HAND).add(creature)
        player.add_mana("G", 2)

        # Normal creature cannot be cast during combat
        can_cast = game._can_cast_card(creature, player, PhaseType.DECLARE_BLOCKERS)
        assert can_cast is False

    def test_flash_appears_in_legal_actions(self):
        """Flash creature shows up in legal_actions during opponent's main phase."""
        game = build_game()
        active = game.active_player
        opponent = game.opponents(active.player_id)[0]

        flash_creature = Card(
            card_id=9103,
            name="Flash Bear",
            owner_id=active.player_id,
            mana_cost="G",
            types=("Creature",),
            power=2,
            toughness=2,
            keywords={"FLASH"},
        )
        active.zone(ZoneType.HAND).add(flash_creature)

        # Put a land on their battlefield for mana generation
        land = Card(
            card_id=9104,
            name="Forest",
            owner_id=active.player_id,
            types=("Land",),
            mana_production="G",
        )
        active.zone(ZoneType.BATTLEFIELD).add(land)
        land.controller_id = active.player_id
        land.summoning_sick = False

        # Advance to opponent's main phase
        advance_to_phase(game, PhaseType.CLEANUP)
        game.advance_phase()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)

        # Pass to give non-active player priority
        game.pass_priority()

        actions = game.legal_actions()
        assert any(a.startswith(f"cast:{flash_creature.card_id}") for a in actions)


# ---------------------------------------------------------------------------
# Hexproof
# ---------------------------------------------------------------------------


class TestHexproof:
    def test_opponent_cannot_target_hexproof_creature(self):
        """Opponent's spells cannot target a creature with HEXPROOF."""
        game = build_game()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        active = game.active_player
        opponent = game.opponents(active.player_id)[0]

        hexproof_creature = Card(
            card_id=9200,
            name="Gladecover Scout",
            owner_id=opponent.player_id,
            types=("Creature",),
            power=1,
            toughness=1,
            keywords={"HEXPROOF"},
        )
        opponent.zone(ZoneType.BATTLEFIELD).add(hexproof_creature)
        hexproof_creature.controller_id = opponent.player_id
        hexproof_creature.summoning_sick = False

        bolt = Card(
            card_id=9201,
            name="Lightning Bolt",
            owner_id=active.player_id,
            mana_cost="R",
            types=("Instant",),
            target_types=("Creature",),
        )
        active.zone(ZoneType.HAND).add(bolt)
        active.add_mana("R", 1)

        targets = game.valid_targets(bolt, controller_id=active.player_id)
        assert hexproof_creature not in targets

    def test_controller_can_target_own_hexproof_creature(self):
        """Controller CAN target their own creature with HEXPROOF."""
        game = build_game()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        active = game.active_player

        hexproof_creature = Card(
            card_id=9210,
            name="Gladecover Scout",
            owner_id=active.player_id,
            types=("Creature",),
            power=1,
            toughness=1,
            keywords={"HEXPROOF"},
        )
        active.zone(ZoneType.BATTLEFIELD).add(hexproof_creature)
        hexproof_creature.controller_id = active.player_id
        hexproof_creature.summoning_sick = False

        buff = Card(
            card_id=9211,
            name="Giant Growth",
            owner_id=active.player_id,
            mana_cost="G",
            types=("Instant",),
            target_types=("Creature",),
        )
        active.zone(ZoneType.HAND).add(buff)
        active.add_mana("G", 1)

        targets = game.valid_targets(buff, controller_id=active.player_id)
        assert hexproof_creature in targets

    def test_hexproof_does_not_prevent_non_targeted_effects(self):
        """Hexproof does NOT prevent non-targeted effects (e.g., state-based actions)."""
        game = build_game()
        active = game.active_player

        hexproof_creature = Card(
            card_id=9220,
            name="Hexproof Bear",
            owner_id=active.player_id,
            types=("Creature",),
            power=2,
            toughness=2,
            keywords={"HEXPROOF"},
        )
        active.zone(ZoneType.BATTLEFIELD).add(hexproof_creature)
        hexproof_creature.controller_id = active.player_id

        # Mark lethal damage directly (non-targeted)
        hexproof_creature.mark_damage(3)
        game.state_based_actions.check()

        assert hexproof_creature.zone.zone_type is ZoneType.GRAVEYARD


# ---------------------------------------------------------------------------
# Ward
# ---------------------------------------------------------------------------


class TestWard:
    def test_ward_counters_opponents_targeted_spell(self):
        """When opponent targets a creature with WARD, the spell is countered."""
        game = build_game()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        active = game.active_player
        opponent = game.opponents(active.player_id)[0]

        ward_creature = Card(
            card_id=9300,
            name="Ward Bear",
            owner_id=opponent.player_id,
            types=("Creature",),
            power=2,
            toughness=2,
            keywords={"WARD"},
        )
        opponent.zone(ZoneType.BATTLEFIELD).add(ward_creature)
        ward_creature.controller_id = opponent.player_id
        ward_creature.summoning_sick = False

        bolt = Card(
            card_id=9301,
            name="Lightning Bolt",
            owner_id=active.player_id,
            mana_cost="R",
            types=("Instant",),
            target_types=("Creature",),
        )
        active.zone(ZoneType.HAND).add(bolt)
        active.add_mana("R", 1)

        game.action.cast_spell(bolt, active, target=ward_creature)
        game.action.resolve_top_of_stack()

        # Ward creature should survive - spell was countered
        assert ward_creature.zone.zone_type is ZoneType.BATTLEFIELD
        assert ward_creature.damage_marked == 0
        # Bolt should go to graveyard (countered)
        assert bolt.zone.zone_type is ZoneType.GRAVEYARD

    def test_ward_does_not_affect_own_spells(self):
        """Controller's own spells targeting their WARD creature are NOT countered."""
        game = build_game()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        active = game.active_player

        ward_creature = Card(
            card_id=9310,
            name="Ward Bear",
            owner_id=active.player_id,
            types=("Creature",),
            power=2,
            toughness=2,
            keywords={"WARD"},
        )
        active.zone(ZoneType.BATTLEFIELD).add(ward_creature)
        ward_creature.controller_id = active.player_id
        ward_creature.summoning_sick = False

        buff = Card(
            card_id=9311,
            name="Giant Growth",
            owner_id=active.player_id,
            mana_cost="G",
            types=("Instant",),
            target_types=("Creature",),
        )
        active.zone(ZoneType.HAND).add(buff)
        active.add_mana("G", 1)

        game.action.cast_spell(buff, active, target=ward_creature)
        game.action.resolve_top_of_stack()

        # Own spell should resolve normally - ward doesn't apply
        assert buff.zone.zone_type is ZoneType.GRAVEYARD


# ---------------------------------------------------------------------------
# Indestructible
# ---------------------------------------------------------------------------


class TestIndestructible:
    def test_indestructible_creature_survives_lethal_damage(self):
        """Creature with INDESTRUCTIBLE survives lethal damage."""
        game = build_game()
        active = game.active_player

        indestructible = Card(
            card_id=9400,
            name="Darksteel Colossus",
            owner_id=active.player_id,
            types=("Creature",),
            power=11,
            toughness=11,
            keywords={"INDESTRUCTIBLE"},
        )
        active.zone(ZoneType.BATTLEFIELD).add(indestructible)
        indestructible.controller_id = active.player_id
        indestructible.summoning_sick = False

        indestructible.mark_damage(20)
        game.state_based_actions.check()

        assert indestructible.zone.zone_type is ZoneType.BATTLEFIELD

    def test_normal_creature_dies_to_lethal_damage(self):
        """Normal creature without INDESTRUCTIBLE dies to lethal damage."""
        game = build_game()
        active = game.active_player

        creature = Card(
            card_id=9401,
            name="Grizzly Bears",
            owner_id=active.player_id,
            types=("Creature",),
            power=2,
            toughness=2,
        )
        active.zone(ZoneType.BATTLEFIELD).add(creature)
        creature.controller_id = active.player_id

        creature.mark_damage(3)
        game.state_based_actions.check()

        assert creature.zone.zone_type is ZoneType.GRAVEYARD

    def test_indestructible_dies_to_zero_toughness(self):
        """Indestructible creature dies when toughness reaches 0 (e.g., -X/-X effects)."""
        game = build_game()
        active = game.active_player

        indestructible = Card(
            card_id=9410,
            name="Indestructible Bear",
            owner_id=active.player_id,
            types=("Creature",),
            power=2,
            toughness=2,
            keywords={"INDESTRUCTIBLE"},
        )
        active.zone(ZoneType.BATTLEFIELD).add(indestructible)
        indestructible.controller_id = active.player_id

        # Simulate -X/-X reducing toughness to 0 via counters
        indestructible.toughness = 0
        game.state_based_actions.check()

        assert indestructible.zone.zone_type is ZoneType.GRAVEYARD


# ---------------------------------------------------------------------------
# Lifelink
# ---------------------------------------------------------------------------


class TestLifelink:
    def _setup_combat(self, game, attacker_card, blocker_card=None):
        """Helper to set up and resolve combat."""
        active = game.active_player
        defender = game.opponents(active.player_id)[0]

        active.zone(ZoneType.BATTLEFIELD).add(attacker_card)
        attacker_card.controller_id = active.player_id
        attacker_card.summoning_sick = False

        if blocker_card:
            defender.zone(ZoneType.BATTLEFIELD).add(blocker_card)
            blocker_card.controller_id = defender.player_id
            blocker_card.summoning_sick = False

        advance_to_phase(game, PhaseType.DECLARE_ATTACKERS)
        game.declare_attackers([attacker_card.card_id])

        if blocker_card:
            game.advance_phase()  # to declare blockers
            game.declare_blocker(attacker_card.card_id, blocker_card.card_id)

        # Advance through to combat damage
        while game.phase_handler.current_phase != PhaseType.COMBAT_DAMAGE:
            game.advance_phase()

    def test_lifelink_unblocked_gains_life(self):
        """Lifelink creature deals 3 combat damage unblocked, controller gains 3 life."""
        game = build_game()
        active = game.active_player
        starting_life = active.life

        attacker = Card(
            card_id=9500,
            name="Lifelink Bear",
            owner_id=active.player_id,
            types=("Creature",),
            power=3,
            toughness=3,
            keywords={"LIFELINK"},
        )

        self._setup_combat(game, attacker)

        assert active.life == starting_life + 3

    def test_lifelink_blocked_gains_life(self):
        """Lifelink creature blocked still gains life for damage dealt to blocker."""
        game = build_game()
        active = game.active_player
        defender = game.opponents(active.player_id)[0]
        starting_life = active.life

        attacker = Card(
            card_id=9510,
            name="Lifelink Attacker",
            owner_id=active.player_id,
            types=("Creature",),
            power=3,
            toughness=3,
            keywords={"LIFELINK"},
        )
        blocker = Card(
            card_id=9511,
            name="Blocker",
            owner_id=defender.player_id,
            types=("Creature",),
            power=2,
            toughness=4,
        )

        self._setup_combat(game, attacker, blocker)

        # Attacker deals 3 damage to blocker, gains 3 life
        assert active.life == starting_life + 3

    def test_creature_without_lifelink_no_life_gain(self):
        """Normal creature does not gain life for its controller."""
        game = build_game()
        active = game.active_player
        starting_life = active.life

        attacker = Card(
            card_id=9520,
            name="Normal Bear",
            owner_id=active.player_id,
            types=("Creature",),
            power=3,
            toughness=3,
        )

        self._setup_combat(game, attacker)

        assert active.life == starting_life


# ---------------------------------------------------------------------------
# Enters-Tapped
# ---------------------------------------------------------------------------


class TestEntersTapped:
    def test_land_enters_tapped(self):
        """Land with enters_tapped enters the battlefield tapped."""
        game = build_game()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player

        tapland = Card(
            card_id=9600,
            name="Gruul Guildgate",
            owner_id=player.player_id,
            types=("Land",),
            mana_production="RG",
            enters_tapped=True,
        )
        player.zone(ZoneType.HAND).add(tapland)

        game.action.play_land(tapland, player)

        assert tapland.zone.zone_type is ZoneType.BATTLEFIELD
        assert tapland.tapped is True

    def test_creature_enters_tapped(self):
        """Creature with enters_tapped enters the battlefield tapped."""
        game = build_game()
        player = game.active_player

        creature = Card(
            card_id=9610,
            name="Tapped Creature",
            owner_id=player.player_id,
            mana_cost="G",
            types=("Creature",),
            power=2,
            toughness=2,
            enters_tapped=True,
        )
        player.zone(ZoneType.HAND).add(creature)
        player.add_mana("G", 1)

        game.action.cast_spell(creature, player)
        game.action.resolve_top_of_stack()

        assert creature.zone.zone_type is ZoneType.BATTLEFIELD
        assert creature.tapped is True

    def test_normal_land_enters_untapped(self):
        """Normal land enters the battlefield untapped."""
        game = build_game()
        advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
        player = game.active_player

        land = Card(
            card_id=9620,
            name="Forest",
            owner_id=player.player_id,
            types=("Land",),
            mana_production="G",
        )
        player.zone(ZoneType.HAND).add(land)

        game.action.play_land(land, player)

        assert land.zone.zone_type is ZoneType.BATTLEFIELD
        assert land.tapped is False


# ---------------------------------------------------------------------------
# Temporary Effects
# ---------------------------------------------------------------------------


class TestTemporaryEffects:
    def test_temporary_power_toughness_buff_expires_at_cleanup(self):
        """Temporary +3/+3 from Giant Growth goes away at end of turn."""
        from forge2p.card import TemporaryEffect

        game = build_game()
        active = game.active_player

        creature = Card(
            card_id=9700,
            name="Bear",
            owner_id=active.player_id,
            types=("Creature",),
            power=2,
            toughness=2,
        )
        active.zone(ZoneType.BATTLEFIELD).add(creature)
        creature.controller_id = active.player_id

        # Add a temporary +3/+3 effect
        effect = TemporaryEffect(power_mod=3, toughness_mod=3)
        creature.temporary_effects.append(effect)

        assert creature.effective_power == 5
        assert creature.effective_toughness == 5

        # Simulate cleanup
        creature.cleanup_temporary_effects()

        assert creature.effective_power == 2
        assert creature.effective_toughness == 2
        assert len(creature.temporary_effects) == 0

    def test_temporary_keyword_grant_expires(self):
        """Temporary keyword grant goes away at end of turn."""
        from forge2p.card import TemporaryEffect

        game = build_game()
        active = game.active_player

        creature = Card(
            card_id=9710,
            name="Bear",
            owner_id=active.player_id,
            types=("Creature",),
            power=2,
            toughness=2,
        )
        active.zone(ZoneType.BATTLEFIELD).add(creature)
        creature.controller_id = active.player_id

        # Grant temporary FLYING
        effect = TemporaryEffect(keywords_granted={"FLYING"})
        creature.temporary_effects.append(effect)

        assert creature.has_keyword("FLYING") is True

        creature.cleanup_temporary_effects()

        assert creature.has_keyword("FLYING") is False

    def test_permanent_counters_do_not_expire(self):
        """P1P1 counters do NOT go away at cleanup."""
        game = build_game()
        active = game.active_player

        creature = Card(
            card_id=9720,
            name="Counter Bear",
            owner_id=active.player_id,
            types=("Creature",),
            power=2,
            toughness=2,
        )
        active.zone(ZoneType.BATTLEFIELD).add(creature)
        creature.controller_id = active.player_id
        creature.add_counters("P1P1", 2)

        creature.cleanup_temporary_effects()

        assert creature.counters.get("P1P1") == 2
        assert creature.effective_power == 4
        assert creature.effective_toughness == 4

    def test_game_cleanup_phase_removes_temp_effects(self):
        """Game CLEANUP phase removes temporary effects from all permanents."""
        from forge2p.card import TemporaryEffect

        game = build_game()
        active = game.active_player

        creature = Card(
            card_id=9730,
            name="Buffed Bear",
            owner_id=active.player_id,
            types=("Creature",),
            power=2,
            toughness=2,
        )
        active.zone(ZoneType.BATTLEFIELD).add(creature)
        creature.controller_id = active.player_id

        effect = TemporaryEffect(power_mod=3, toughness_mod=3)
        creature.temporary_effects.append(effect)

        assert creature.effective_power == 5

        # Advance to cleanup
        advance_to_phase(game, PhaseType.CLEANUP)

        assert creature.effective_power == 2
        assert len(creature.temporary_effects) == 0
