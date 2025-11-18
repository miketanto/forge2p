"""Curated game flows illustrating engine behaviour."""

from __future__ import annotations

from typing import Iterable, List

from .card import Card
from .game import Game
from .phase import PhaseType
from .player import Player
from .zone import ZoneType


def _build_player(player_id: int, name: str, base_card_id: int) -> Player:
    player = Player(player_id=player_id, name=name)
    player.ensure_zones()
    library = player.zone(ZoneType.LIBRARY)
    for offset in range(40):
        filler = Card(
            card_id=base_card_id + offset,
            name=f"Filler {player_id}-{offset}",
            owner_id=player_id,
            mana_cost="3",
            types=("Creature",),
            power=2,
            toughness=2,
        )
        library.add(filler)
    return player


def _prepare_red_hand(player: Player, card_id_base: int) -> List[Card]:
    hand = player.zone(ZoneType.HAND)
    library = player.zone(ZoneType.LIBRARY)
    for existing in list(hand.cards):
        hand.remove(existing)
        library.add(existing, position=0)

    cards = [
        Card(
            card_id=card_id_base + 1,
            name="Mountain",
            owner_id=player.player_id,
            types=("Land",),
            mana_production="R",
        ),
        Card(
            card_id=card_id_base + 2,
            name="Mountain",
            owner_id=player.player_id,
            types=("Land",),
            mana_production="R",
        ),
        Card(
            card_id=card_id_base + 3,
            name="Mountain",
            owner_id=player.player_id,
            types=("Land",),
            mana_production="R",
        ),
        Card(
            card_id=card_id_base + 4,
            name="Drill Shot",
            owner_id=player.player_id,
            mana_cost="R",
            types=("Sorcery",),
            target_types=("Player", "Creature"),
        ),
        Card(
            card_id=card_id_base + 5,
            name="Sparring Recruit",
            owner_id=player.player_id,
            mana_cost="1R",
            types=("Creature",),
            power=2,
            toughness=2,
        ),
        Card(
            card_id=card_id_base + 6,
            name="Training Captain",
            owner_id=player.player_id,
            mana_cost="2R",
            types=("Creature",),
            power=2,
            toughness=3,
        ),
        Card(
            card_id=card_id_base + 7,
            name="Reserve Infantry",
            owner_id=player.player_id,
            mana_cost="2R",
            types=("Creature",),
            power=3,
            toughness=2,
        ),
    ]

    for card in cards:
        hand.add(card)
    return cards


def _advance_to(game: Game, phase: PhaseType) -> None:
    while game.phase_handler.current_phase != phase:
        game.advance_phase()


def _print_zone(label: str, cards: Iterable[Card]) -> None:
    names = ", ".join(card.name for card in cards) or "(empty)"
    print(f"{label}: {names}")


def _print_actions(game: Game, label: str) -> None:
    actions = ", ".join(game.legal_actions())
    print(f"{label}: {actions}")


def _print_land_status(player: Player, label: str) -> None:
    lands = [card for card in player.zone(ZoneType.BATTLEFIELD) if card.is_land()]
    summary = ", ".join(f"{card.name} ({'tapped' if card.tapped else 'untapped'})" for card in lands)
    print(f"{label}: {summary or '(no lands)'}")


def run_red_mirror_sample() -> None:
    """Play through a short red mirror showcasing land, instant, and sorcery timing."""

    player_a = _build_player(1, "Chandra", 10_000)
    player_b = _build_player(2, "Koth", 20_000)
    game = Game([player_a, player_b], random_seed=1)
    game.start()

    hand_a = _prepare_red_hand(player_a, 30_000)
    hand_b = _prepare_red_hand(player_b, 40_000)

    print("--- Opening Hands ---")
    _print_zone("Chandra", hand_a)
    _print_zone("Koth", hand_b)
    print()

    _advance_to(game, PhaseType.MAIN_PRECOMBAT)

    print("Chandra's main phase begins with priority.")
    _print_actions(game, "Legal actions (no mana floating yet)")

    mountain_a = next(card for card in player_a.zone(ZoneType.HAND) if card.name == "Mountain")
    game.action.play_land(mountain_a, player_a)
    print(f"Chandra plays {mountain_a.name}.")
    _print_actions(game, "Legal actions")

    game.action.tap_for_mana(mountain_a, player_a)
    _print_actions(game, "Legal actions after tapping for mana")
    goblin = next(card for card in player_a.zone(ZoneType.HAND) if card.name == "Goblin Guide")
    game.action.cast_spell(goblin, player_a)
    game.action.resolve_top_of_stack()
    print("Chandra taps Mountain for R and casts Goblin Guide.")
    _print_zone("Battlefield", player_a.zone(ZoneType.BATTLEFIELD))
    _print_actions(game, "Legal actions")

    _advance_to(game, PhaseType.CLEANUP)
    game.advance_phase()  # Start of Koth's turn

    print()
    print("Untap step automatically readies the new active player's permanents before upkeep and draw.")
    print("Koth's first main phase begins.")
    _advance_to(game, PhaseType.MAIN_PRECOMBAT)
    mountain_b = next(card for card in player_b.zone(ZoneType.HAND) if card.name == "Mountain")
    game.action.play_land(mountain_b, player_b)
    game.action.tap_for_mana(mountain_b, player_b)
    koth_pyro = next(card for card in player_b.zone(ZoneType.HAND) if card.name == "Viashino Pyromancer")
    game.action.cast_spell(koth_pyro, player_b)
    game.action.resolve_top_of_stack()
    print("Koth matches with a Mountain and drops Viashino Pyromancer to defend.")
    _print_zone("Koth battlefield", player_b.zone(ZoneType.BATTLEFIELD))

    _advance_to(game, PhaseType.CLEANUP)
    game.advance_phase()  # Start of Chandra's second turn

    print()
    print("Untap step refreshes Chandra's tapped permanents at the start of the new turn.")
    _print_land_status(player_a, "Chandra lands entering the main phase")
    print("Chandra's second main phase begins with Lightning Bolt waiting in hand.")
    _advance_to(game, PhaseType.MAIN_PRECOMBAT)
    second_mountain = next(card for card in player_a.zone(ZoneType.HAND) if card.name == "Mountain")
    game.action.play_land(second_mountain, player_a)
    _print_zone("Chandra battlefield", player_a.zone(ZoneType.BATTLEFIELD))
    _print_actions(game, "Legal actions before adding mana")

    bolt = next(card for card in player_a.zone(ZoneType.HAND) if card.name == "Lightning Bolt")

    _advance_to(game, PhaseType.BEGIN_COMBAT)
    game.advance_phase()  # DECLARE_ATTACKERS
    attackers = [card for card in player_a.zone(ZoneType.BATTLEFIELD) if card.can_attack()]
    game.action.declare_attackers(player_a, attackers)
    print("Chandra swings with Goblin Guide.")

    game.pass_priority()
    game.pass_priority()  # Move to declare blockers
    blocker = next(card for card in player_b.zone(ZoneType.BATTLEFIELD) if card.name == "Viashino Pyromancer")
    game.declare_blocker(goblin.card_id, blocker.card_id)
    print("Koth blocks with Viashino Pyromancer.")

    game.pass_priority()  # Priority back to Chandra after blocks

    untapped_land = next(land for land in player_a.zone(ZoneType.BATTLEFIELD) if land.is_land() and not land.tapped)
    game.action.tap_for_mana(untapped_land, player_a)
    _print_actions(game, "Legal actions after tapping (casts now available)")
    game.action.cast_spell(bolt, player_a, target=blocker)
    print(
        "Chandra fires Lightning Bolt at the blocker:",
        f"cast:{bolt.card_id}->{game.format_target(blocker)}",
    )
    game.action.resolve_top_of_stack()
    _print_zone("Koth graveyard", player_b.zone(ZoneType.GRAVEYARD))

    _advance_to(game, PhaseType.COMBAT_DAMAGE)
    pre_damage_life = player_b.life
    game.advance_phase()
    print("Combat damage steps resolve: Goblin Guide stays blocked, so Koth takes 0 damage.")
    print(f"Koth life: {player_b.life} (started at {pre_damage_life})")
    _print_zone("Chandra battlefield", player_a.zone(ZoneType.BATTLEFIELD))

    print("--- Sample complete ---")


if __name__ == "__main__":
    run_red_mirror_sample()
