import pytest

from forge2p.card import Card
from forge2p.game import Game
from forge2p.player import Player
from forge2p.rules import GameRules
from forge2p.phase import PhaseType
from forge2p.zone import ZoneType


def build_player(pid: int, name: str) -> Player:
    player = Player(player_id=pid, name=name)
    player.ensure_zones()
    for idx in range(40):
        card = Card(card_id=pid * 100 + idx, name=f"Card {idx}", owner_id=pid, mana_cost="2")
        player.zone(ZoneType.LIBRARY).add(card)
    return player


def build_game() -> Game:
    p1 = build_player(1, "P1")
    p2 = build_player(2, "P2")
    game = Game(players=[p1, p2], rules=GameRules())
    game.start()
    return game


def advance_to_phase(game: Game, target: PhaseType) -> None:
    while game.phase_handler.current_phase != target:
        game.advance_phase()


def test_cast_creature_moves_to_battlefield():
    game = build_game()
    player = game.active_player
    creature = Card(
        card_id=999,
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
    resolved = game.action.resolve_top_of_stack()

    assert resolved is creature
    assert creature.zone.zone_type is ZoneType.BATTLEFIELD
    assert creature.summoning_sick is True
    assert creature.controller_id == player.player_id


def test_legal_actions_include_land_and_tap():
    game = build_game()
    advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
    player = game.active_player
    hand_land = Card(
        card_id=4000,
        name="Forest",
        owner_id=player.player_id,
        types=("Land",),
        mana_production="G",
    )
    battlefield_land = Card(
        card_id=4001,
        name="Island",
        owner_id=player.player_id,
        types=("Land",),
        mana_production="U",
    )
    player.zone(ZoneType.HAND).add(hand_land)
    player.zone(ZoneType.BATTLEFIELD).add(battlefield_land)
    battlefield_land.controller_id = player.player_id
    battlefield_land.summoning_sick = False

    spell = Card(
        card_id=4002,
        name="Unsummon",
        owner_id=player.player_id,
        mana_cost="U",
        types=("Instant",),
    )
    player.zone(ZoneType.HAND).add(spell)

    actions = game.legal_actions()

    assert f"play-land:{hand_land.card_id}" in actions
    assert f"tap-land:{battlefield_land.card_id}" in actions


def test_attack_action_subsets():
    game = build_game()
    player = game.active_player
    creature_a = Card(
        card_id=4100,
        name="Attacker A",
        owner_id=player.player_id,
        types=("Creature",),
        power=2,
        toughness=2,
    )
    creature_b = Card(
        card_id=4101,
        name="Attacker B",
        owner_id=player.player_id,
        types=("Creature",),
        power=3,
        toughness=3,
    )
    player.zone(ZoneType.BATTLEFIELD).add(creature_a)
    player.zone(ZoneType.BATTLEFIELD).add(creature_b)
    for creature in (creature_a, creature_b):
        creature.controller_id = player.player_id
        creature.summoning_sick = False

    advance_to_phase(game, PhaseType.DECLARE_ATTACKERS)

    actions = game.legal_actions()

    assert f"attack:{creature_a.card_id}" in actions
    assert f"attack:{creature_b.card_id}" in actions
    assert f"attack:{creature_a.card_id},{creature_b.card_id}" in actions


def test_play_land_consumes_land_play():
    game = build_game()
    advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
    player = game.active_player
    hand_land = Card(
        card_id=4200,
        name="Forest",
        owner_id=player.player_id,
        types=("Land",),
        mana_production="G",
    )
    player.zone(ZoneType.HAND).add(hand_land)

    initial_actions = game.legal_actions()
    assert f"play-land:{hand_land.card_id}" in initial_actions

    game.action.play_land(hand_land, player)

    subsequent_actions = game.legal_actions()
    assert f"play-land:{hand_land.card_id}" not in subsequent_actions


def test_cast_action_requires_floating_mana():
    game = build_game()
    advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
    player = game.active_player

    creature = Card(
        card_id=4250,
        name="Ash Zealot",
        owner_id=player.player_id,
        mana_cost="R",
        types=("Creature",),
        power=2,
        toughness=2,
    )
    player.zone(ZoneType.HAND).add(creature)

    mountain = Card(
        card_id=4251,
        name="Mountain",
        owner_id=player.player_id,
        types=("Land",),
        mana_production="R",
    )
    mountain.controller_id = player.player_id
    player.zone(ZoneType.BATTLEFIELD).add(mountain)

    actions_before = game.legal_actions()
    assert f"cast:{creature.card_id}" not in actions_before

    game.action.tap_for_mana(mountain, player)

    actions_after = game.legal_actions()
    assert f"cast:{creature.card_id}" in actions_after


def test_auto_untap_triggers_before_main_phase():
    game = build_game()
    player = game.active_player
    land = Card(
        card_id=4255,
        name="Mountain",
        owner_id=player.player_id,
        types=("Land",),
        mana_production="R",
    )
    player.zone(ZoneType.BATTLEFIELD).add(land)
    land.controller_id = player.player_id
    land.tapped = True

    game._untap_completed = False  # pylint: disable=protected-access
    game._land_plays_remaining = 0  # pylint: disable=protected-access
    game._on_phase_start(PhaseType.MAIN_PRECOMBAT)  # pylint: disable=protected-access

    assert land.tapped is False
    assert game.can_play_land()


def test_combat_damage_with_blocker():
    game = build_game()
    attacker = Card(
        card_id=1000,
        name="Attacker",
        owner_id=game.active_player.player_id,
        types=("Creature",),
        power=3,
        toughness=3,
    )
    defender_card = Card(
        card_id=2000,
        name="Defender",
        owner_id=game.opponents(game.active_player.player_id)[0].player_id,
        types=("Creature",),
        power=2,
        toughness=2,
    )
    game.active_player.zone(ZoneType.BATTLEFIELD).add(attacker)
    attacker.controller_id = game.active_player.player_id
    attacker.summoning_sick = False

    defending_player = game.opponents(game.active_player.player_id)[0]
    defending_player.zone(ZoneType.BATTLEFIELD).add(defender_card)
    defender_card.controller_id = defending_player.player_id
    defender_card.summoning_sick = False

    while game.phase_handler.current_phase != PhaseType.DECLARE_ATTACKERS:
        game.advance_phase()

    game.declare_attackers([attacker.card_id])
    game.advance_phase()  # to declare blockers
    game.declare_blocker(attacker.card_id, defender_card.card_id)
    while game.phase_handler.current_phase != PhaseType.COMBAT_DAMAGE:
        game.advance_phase()

    game.advance_phase()  # resolves combat damage processing

    assert defender_card.zone.zone_type is ZoneType.GRAVEYARD
    assert attacker.zone.zone_type is ZoneType.BATTLEFIELD
    assert defending_player.life == game.rules.starting_life


def test_unblocked_attacker_deals_damage():
    game = build_game()
    attacker = Card(
        card_id=1100,
        name="Attacker",
        owner_id=game.active_player.player_id,
        types=("Creature",),
        power=4,
        toughness=3,
    )
    game.active_player.zone(ZoneType.BATTLEFIELD).add(attacker)
    attacker.controller_id = game.active_player.player_id
    attacker.summoning_sick = False

    defending_player = game.opponents(game.active_player.player_id)[0]

    while game.phase_handler.current_phase != PhaseType.DECLARE_ATTACKERS:
        game.advance_phase()

    game.declare_attackers([attacker.card_id])
    starting_life = defending_player.life
    while game.phase_handler.current_phase != PhaseType.COMBAT_DAMAGE:
        game.advance_phase()

    assert defending_player.life == starting_life - (attacker.power or 0)


def test_state_based_actions_end_game():
    game = build_game()
    loser = game.opponents(game.active_player.player_id)[0]
    loser.life = 0
    game.state_based_actions.check()
    assert game.winner == game.active_player.player_id


def test_second_player_draws_extra_card():
    game = build_game()
    first = game.players[0]
    second = game.players[1]

    assert len(first.zone(ZoneType.HAND)) == game.rules.starting_hand_size
    assert len(second.zone(ZoneType.HAND)) == game.rules.starting_hand_size + 1


def test_mana_pool_clears_between_phases():
    game = build_game()
    advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
    player = game.active_player

    land = Card(
        card_id=4600,
        name="Mountain",
        owner_id=player.player_id,
        types=("Land",),
        mana_production="R",
    )
    player.zone(ZoneType.BATTLEFIELD).add(land)
    land.controller_id = player.player_id
    land.summoning_sick = False

    game.action.tap_for_mana(land, player)
    assert player.mana_pool.as_dict() != {}

    game.pass_priority()
    game.pass_priority()

    assert player.mana_pool.as_dict() == {}


def test_cleanup_forces_discard_to_hand_size():
    game = build_game()
    active = game.active_player
    extras = [
        Card(
            card_id=4700 + idx,
            name=f"Extra {idx}",
            owner_id=active.player_id,
            mana_cost="1",
        )
        for idx in range(2)
    ]
    for card in extras:
        active.zone(ZoneType.HAND).add(card)

    advance_to_phase(game, PhaseType.CLEANUP)

    actions = game.legal_actions()
    assert all(action.startswith("discard:") for action in actions)
    assert len(actions) == len(active.zone(ZoneType.HAND))

    game.action.discard_card(extras[0], active)
    actions_after_first = game.legal_actions()
    if len(active.zone(ZoneType.HAND)) > game.rules.max_hand_size:
        assert all(action.startswith("discard:") for action in actions_after_first)

    game.action.discard_card(extras[1], active)
    while len(active.zone(ZoneType.HAND)) > game.rules.max_hand_size:
        card_to_discard = active.zone(ZoneType.HAND).cards[0]
        game.action.discard_card(card_to_discard, active)

    actions_after_second = game.legal_actions()
    assert "pass" in actions_after_second
    assert all(not action.startswith("discard:") for action in actions_after_second)


def test_tap_land_omitted_when_no_mana_sink():
    game = build_game()
    advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
    player = game.active_player

    player.zone(ZoneType.HAND).cards.clear()

    land = Card(
        card_id=4610,
        name="Mountain",
        owner_id=player.player_id,
        types=("Land",),
        mana_production="R",
    )
    player.zone(ZoneType.BATTLEFIELD).add(land)
    land.controller_id = player.player_id
    land.summoning_sick = False

    actions = game.legal_actions()

    assert f"tap-land:{land.card_id}" not in actions


def test_tap_land_available_when_spell_needs_mana():
    game = build_game()
    advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
    player = game.active_player

    player.zone(ZoneType.HAND).cards.clear()

    bolt = Card(
        card_id=4611,
        name="Lightning Bolt",
        owner_id=player.player_id,
        mana_cost="R",
        types=("Instant",),
    )
    player.zone(ZoneType.HAND).add(bolt)

    land = Card(
        card_id=4612,
        name="Mountain",
        owner_id=player.player_id,
        types=("Land",),
        mana_production="R",
    )
    player.zone(ZoneType.BATTLEFIELD).add(land)
    land.controller_id = player.player_id
    land.summoning_sick = False

    actions = game.legal_actions()

    assert f"tap-land:{land.card_id}" in actions


def test_block_action_present_for_defender_priority():
    game = build_game()
    attacker = Card(
        card_id=4300,
        name="Attacker",
        owner_id=game.active_player.player_id,
        types=("Creature",),
        power=2,
        toughness=2,
    )
    blocker = Card(
        card_id=4301,
        name="Blocker",
        owner_id=game.opponents(game.active_player.player_id)[0].player_id,
        types=("Creature",),
        power=2,
        toughness=2,
    )
    game.active_player.zone(ZoneType.BATTLEFIELD).add(attacker)
    attacker.controller_id = game.active_player.player_id
    attacker.summoning_sick = False

    defender = game.opponents(game.active_player.player_id)[0]
    defender.zone(ZoneType.BATTLEFIELD).add(blocker)
    blocker.controller_id = defender.player_id
    blocker.summoning_sick = False

    advance_to_phase(game, PhaseType.DECLARE_ATTACKERS)
    game.declare_attackers([attacker.card_id])
    game.pass_priority()  # active player passes priority
    game.pass_priority()  # defending player passes, move to declare blockers

    assert game.phase_handler.current_phase == PhaseType.DECLARE_BLOCKERS
    assert game.serialize()["priority_player"] == defender.player_id

    actions = game.legal_actions()
    assert f"block:{attacker.card_id}->{blocker.card_id}" in actions


def test_multi_block_combinations_surface():
    game = build_game()
    attacker = Card(
        card_id=4400,
        name="Attacker",
        owner_id=game.active_player.player_id,
        types=("Creature",),
        power=3,
        toughness=3,
    )
    blockers = [
        Card(
            card_id=4401 + i,
            name=f"Blocker {i}",
            owner_id=game.opponents(game.active_player.player_id)[0].player_id,
            types=("Creature",),
            power=2,
            toughness=2,
        )
        for i in range(2)
    ]

    game.active_player.zone(ZoneType.BATTLEFIELD).add(attacker)
    attacker.controller_id = game.active_player.player_id
    attacker.summoning_sick = False

    defender = game.opponents(game.active_player.player_id)[0]
    for card in blockers:
        defender.zone(ZoneType.BATTLEFIELD).add(card)
        card.controller_id = defender.player_id
        card.summoning_sick = False

    advance_to_phase(game, PhaseType.DECLARE_ATTACKERS)
    game.declare_attackers([attacker.card_id])
    game.pass_priority()
    game.pass_priority()

    actions = game.legal_actions()
    assert f"block:{attacker.card_id}->{blockers[0].card_id},{blockers[1].card_id}" in actions


def test_decking_out_causes_loss():
    game = build_game()
    active = game.active_player
    opponent = game.opponents(active.player_id)[0]
    active.zone(ZoneType.LIBRARY).cards.clear()

    advance_to_phase(game, PhaseType.DRAW)

    assert game.winner == opponent.player_id


def test_sorcery_speed_restriction_and_instant_responses():
    game = build_game()
    advance_to_phase(game, PhaseType.MAIN_PRECOMBAT)
    active = game.active_player
    opponent = game.opponents(active.player_id)[0]

    instant = Card(
        card_id=4500,
        name="Lightning Bolt",
        owner_id=active.player_id,
        mana_cost="R",
        types=("Instant",),
        target_types=("Player", "Creature"),
    )
    sorcery = Card(
        card_id=4501,
        name="Flame Burst",
        owner_id=active.player_id,
        mana_cost="1R",
        types=("Sorcery",),
    )

    active.zone(ZoneType.HAND).add(instant)
    active.zone(ZoneType.HAND).add(sorcery)
    active.add_mana("R", 4)

    actions_main = game.legal_actions()
    assert any(action.startswith(f"cast:{instant.card_id}->") for action in actions_main)
    assert f"cast:{sorcery.card_id}" in actions_main

    game.action.cast_spell(instant, active, target=opponent)

    actions_with_stack = game.legal_actions()
    assert f"cast:{sorcery.card_id}" not in actions_with_stack

    game.pass_priority()  # opponent priority while bolt on stack
    actions_opponent = game.legal_actions()
    assert f"cast:{sorcery.card_id}" not in actions_opponent

    opp_instant = Card(
        card_id=4502,
        name="Opponent Bolt",
        owner_id=opponent.player_id,
        mana_cost="R",
        types=("Instant",),
        target_types=("Player", "Creature"),
    )
    opponent.zone(ZoneType.HAND).add(opp_instant)
    opponent.add_mana("R", 1)

    opp_actions = game.legal_actions()
    assert any(action.startswith(f"cast:{opp_instant.card_id}->") for action in opp_actions)


def test_targeted_spell_requires_target():
    game = build_game()
    active = game.active_player
    bolt = Card(
        card_id=4600,
        name="Lightning Bolt",
        owner_id=active.player_id,
        mana_cost="R",
        types=("Instant",),
        target_types=("Player", "Creature"),
    )
    active.zone(ZoneType.HAND).add(bolt)
    active.add_mana("R", 1)

    with pytest.raises(ValueError):
        game.action.cast_spell(bolt, active)

    assert active.mana_pool.total_mana() == 1


def test_lightning_bolt_eliminates_blocker_before_damage():
    game = build_game()
    active = game.active_player
    defender = game.opponents(active.player_id)[0]

    goblin = Card(
        card_id=4700,
        name="Goblin Guide",
        owner_id=active.player_id,
        types=("Creature",),
        power=2,
        toughness=2,
    )
    goblin.summoning_sick = False
    goblin.controller_id = active.player_id
    active.zone(ZoneType.BATTLEFIELD).add(goblin)

    mountain = Card(
        card_id=4701,
        name="Mountain",
        owner_id=active.player_id,
        types=("Land",),
        mana_production="R",
    )
    mountain.controller_id = active.player_id
    active.zone(ZoneType.BATTLEFIELD).add(mountain)

    bolt = Card(
        card_id=4702,
        name="Lightning Bolt",
        owner_id=active.player_id,
        mana_cost="R",
        types=("Instant",),
        target_types=("Player", "Creature"),
    )
    active.zone(ZoneType.HAND).add(bolt)

    blocker = Card(
        card_id=4703,
        name="Pyromancer",
        owner_id=defender.player_id,
        types=("Creature",),
        power=2,
        toughness=2,
    )
    blocker.controller_id = defender.player_id
    blocker.summoning_sick = False
    defender.zone(ZoneType.BATTLEFIELD).add(blocker)

    advance_to_phase(game, PhaseType.DECLARE_ATTACKERS)
    game.declare_attackers([goblin.card_id])
    game.pass_priority()
    game.pass_priority()
    game.declare_blocker(goblin.card_id, blocker.card_id)
    game.pass_priority()

    game.action.tap_for_mana(mountain, active)
    game.action.cast_spell(bolt, active, target=blocker)
    game.action.resolve_top_of_stack()

    assert blocker.zone.zone_type is ZoneType.GRAVEYARD

    while game.phase_handler.current_phase != PhaseType.COMBAT_DAMAGE:
        game.advance_phase()
    starting_life = defender.life
    game.advance_phase()

    assert defender.life == starting_life
    assert goblin.zone.zone_type is ZoneType.BATTLEFIELD
