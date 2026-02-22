"""Shared utilities for playthrough scripts.

Provides deck construction, action decoding, game state capture, logging,
and a generic game loop that steps through SequentialForge2PEnv.
"""

from __future__ import annotations

import os
import random
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

import torch

from forge2p.card import Card
from forge2p.game import Game
from forge2p.phase import PhaseType
from forge2p.player import Player
from forge2p.sequential_env import InteractionState, SequentialForge2PEnv
from forge2p.zone import ZoneType


# ---------------------------------------------------------------------------
# Action decoding (adapted from run_inference_lstm.py)
# ---------------------------------------------------------------------------

def _card_label(card: Card) -> str:
    """Short label for a card: name (#id)."""
    return f"{card.name} (#{card.card_id})"


def decode_action(env: SequentialForge2PEnv, action: int) -> str:
    """Map an action index to a human-readable description."""
    phase = env.game.phase_handler.current_phase

    if action == env.OFFSET_PASS:
        return "Pass Priority"
    if action == env.OFFSET_CONFIRM:
        if phase == PhaseType.DECLARE_ATTACKERS:
            return "Confirm Attackers"
        if phase == PhaseType.DECLARE_BLOCKERS:
            return "Confirm Blockers"
        return "Confirm"
    if action == env.OFFSET_SELF_PLAYER:
        return "Target Self Player"
    if action == env.OFFSET_OPP_PLAYER:
        return "Target Opponent Player"

    # Hand slots
    if env.OFFSET_HAND <= action < env.OFFSET_HAND + env.HAND_SIZE:
        slot_idx = action - env.OFFSET_HAND
        card = env._get_hand_card(slot_idx)
        if card:
            if phase == PhaseType.CLEANUP:
                return f"Discard {_card_label(card)}"
            return f"Play/Cast {_card_label(card)}"
        return f"Hand Slot {slot_idx}: <Empty>"

    # My board
    if env.OFFSET_MY_BOARD <= action < env.OFFSET_MY_BOARD + env.BOARD_SIZE:
        slot_idx = action - env.OFFSET_MY_BOARD
        card = env._get_my_board_card(slot_idx)
        if card:
            if env._interaction_state == InteractionState.SELECT_TARGET:
                return f"Target {_card_label(card)}"
            if phase == PhaseType.DECLARE_ATTACKERS:
                return f"Attack with {_card_label(card)}"
            if phase == PhaseType.DECLARE_BLOCKERS:
                return f"Block with {_card_label(card)}"
            return f"Activate {_card_label(card)}"
        return f"My Board Slot {slot_idx}: <Empty>"

    # Opponent board
    if env.OFFSET_OPP_BOARD <= action < env.OFFSET_OPP_BOARD + env.OPP_BOARD_SIZE:
        slot_idx = action - env.OFFSET_OPP_BOARD
        card = env._get_opp_board_card(slot_idx)
        if card:
            if phase == PhaseType.DECLARE_BLOCKERS:
                return f"Block Attacker {_card_label(card)}"
            return f"Target {_card_label(card)}"
        return f"Opp Board Slot {slot_idx}: <Empty>"

    return f"Unknown Action {action}"


# ---------------------------------------------------------------------------
# Game state capture
# ---------------------------------------------------------------------------

def capture_game_state(env: SequentialForge2PEnv) -> dict:
    """Snapshot current game state into a serializable dict."""
    game = env.game
    state: dict = {
        "turn": game.phase_handler.turn_number,
        "phase": game.phase_handler.current_phase.name,
        "active_player": game.active_player.name,
        "priority_player": game.priority_player.name,
        "stack_size": len(game.stack),
        "interaction_state": env._interaction_state.name,
        "players": {},
    }
    for player in game.players:
        pinfo: dict = {
            "life": player.life,
            "mana": player.mana_pool.as_dict(),
            "hand": [c.name for c in player.zone(ZoneType.HAND)],
            "battlefield": [],
            "graveyard": [c.name for c in player.zone(ZoneType.GRAVEYARD)],
        }
        for card in sorted(player.zone(ZoneType.BATTLEFIELD), key=lambda c: c.card_id):
            cinfo = {"name": card.name, "id": card.card_id, "tapped": card.tapped}
            if card.is_creature():
                cinfo["p/t"] = f"{card.power}/{card.toughness}"
            pinfo["battlefield"].append(cinfo)
        state["players"][player.name] = pinfo
    return state


# ---------------------------------------------------------------------------
# Playthrough logger
# ---------------------------------------------------------------------------

@dataclass
class StepLog:
    step: int
    turn: int
    phase: str
    player: str
    interaction_state: str
    legal_count: int
    action_slot: int
    action_desc: str
    life_p1: int
    life_p2: int
    board_p1: List[str]
    board_p2: List[str]


@dataclass
class PlaythroughResult:
    scenario_name: str
    seed: int
    winner: Optional[str]
    total_steps: int
    total_turns: int
    life_p1: int
    life_p2: int
    steps: List[StepLog] = field(default_factory=list)
    assertions: List[Tuple[bool, str]] = field(default_factory=list)

    @property
    def all_passed(self) -> bool:
        return all(ok for ok, _ in self.assertions)


class PlaythroughLogger:
    """Accumulates step logs and writes human-readable output."""

    def __init__(self, scenario_name: str, seed: int, p1_deck_desc: str, p2_deck_desc: str):
        self.scenario_name = scenario_name
        self.seed = seed
        self.p1_deck_desc = p1_deck_desc
        self.p2_deck_desc = p2_deck_desc
        self.steps: List[StepLog] = []
        self.opening_hands: Dict[str, List[str]] = {}

    def set_opening_hands(self, env: SequentialForge2PEnv) -> None:
        for player in env.game.players:
            self.opening_hands[player.name] = [
                c.name for c in player.zone(ZoneType.HAND)
            ]

    def log_step(self, env: SequentialForge2PEnv, action: int, action_desc: str) -> StepLog:
        game = env.game
        p1, p2 = game.players[0], game.players[1]
        legal_count = sum(1 for m in env._valid_mask if m)
        entry = StepLog(
            step=len(self.steps) + 1,
            turn=game.phase_handler.turn_number,
            phase=game.phase_handler.current_phase.name,
            player=game.priority_player.name,
            interaction_state=env._interaction_state.name,
            legal_count=legal_count,
            action_slot=action,
            action_desc=action_desc,
            life_p1=p1.life,
            life_p2=p2.life,
            board_p1=[c.name for c in sorted(p1.zone(ZoneType.BATTLEFIELD), key=lambda c: c.card_id)],
            board_p2=[c.name for c in sorted(p2.zone(ZoneType.BATTLEFIELD), key=lambda c: c.card_id)],
        )
        self.steps.append(entry)
        return entry

    def write(self, path: str, result: PlaythroughResult) -> None:
        lines: List[str] = []
        lines.append("=" * 60)
        lines.append(f"PLAYTHROUGH: {self.scenario_name}")
        lines.append(f"Seed: {self.seed}")
        lines.append("=" * 60)
        lines.append("")
        lines.append("--- DECKS ---")
        lines.append(f"Player 1: {self.p1_deck_desc}")
        lines.append(f"Player 2: {self.p2_deck_desc}")
        lines.append("")
        lines.append("--- OPENING HANDS ---")
        for name, cards in self.opening_hands.items():
            lines.append(f"{name}: {', '.join(cards)}")
        lines.append("")
        lines.append("=" * 10 + " GAME START " + "=" * 10)
        lines.append("")

        for s in self.steps:
            lines.append(
                f"[Step {s.step:03d}] T{s.turn} {s.phase} | {s.player} | {s.interaction_state} | Legal: {s.legal_count}"
            )
            lines.append(f"  -> slot {s.action_slot} = {s.action_desc}")
            lines.append(f"  Life: P1 {s.life_p1} | P2 {s.life_p2}")
            lines.append(f"  Board: P1 {s.board_p1} | P2 {s.board_p2}")

        lines.append("")
        lines.append("=" * 10 + " GAME OVER " + "=" * 10)
        lines.append(
            f"Winner: {result.winner or 'Draw'} | Final Life: P1 {result.life_p1} | P2 {result.life_p2}"
        )
        lines.append(f"Total Steps: {result.total_steps} | Total Turns: {result.total_turns}")
        lines.append("")
        lines.append("--- ASSERTIONS ---")
        for ok, msg in result.assertions:
            tag = "PASS" if ok else "FAIL"
            lines.append(f"[{tag}] {msg}")

        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w") as f:
            f.write("\n".join(lines) + "\n")


# ---------------------------------------------------------------------------
# Deck / game construction helpers
# ---------------------------------------------------------------------------

@dataclass
class DeckEntry:
    """Describes a card to include in a deck."""
    count: int
    name: str
    mana_cost: Optional[str] = None
    types: Tuple[str, ...] = ()
    subtypes: Tuple[str, ...] = ()
    power: Optional[int] = None
    toughness: Optional[int] = None
    mana_production: Optional[str] = None
    target_types: Tuple[str, ...] = ()
    keywords: Optional[set] = None
    flashback_cost: Optional[str] = None
    kicker_cost: Optional[str] = None


def build_player_from_deck(
    player_id: int,
    name: str,
    base_card_id: int,
    deck: List[DeckEntry],
) -> Player:
    """Create a Player with a library built from *deck* entries."""
    player = Player(player_id=player_id, name=name)
    player.ensure_zones()
    library = player.zone(ZoneType.LIBRARY)
    offset = 0

    for entry in deck:
        for _ in range(entry.count):
            kwargs: dict = {
                "name": entry.name,
                "types": entry.types,
            }
            if entry.mana_cost is not None:
                kwargs["mana_cost"] = entry.mana_cost
            if entry.subtypes:
                kwargs["subtypes"] = entry.subtypes
            if entry.power is not None:
                kwargs["power"] = entry.power
            if entry.toughness is not None:
                kwargs["toughness"] = entry.toughness
            if entry.mana_production is not None:
                kwargs["mana_production"] = entry.mana_production
            if entry.target_types:
                kwargs["target_types"] = entry.target_types
            if entry.keywords:
                kwargs["keywords"] = set(entry.keywords)
            if entry.flashback_cost is not None:
                kwargs["flashback_cost"] = entry.flashback_cost
            if entry.kicker_cost is not None:
                kwargs["kicker_cost"] = entry.kicker_cost

            library.add(Card(
                card_id=base_card_id + offset,
                owner_id=player_id,
                **kwargs,
            ))
            offset += 1
    return player


def configure_opening_hand(
    player: Player,
    hand_specs: List[dict],
    base_card_id: int,
) -> None:
    """Clear existing hand, create specific opening hand cards.

    *hand_specs* is a list of dicts passed as kwargs to ``Card()``.
    Each dict must include at least ``name`` and ``types``.
    """
    hand = player.zone(ZoneType.HAND)
    library = player.zone(ZoneType.LIBRARY)

    # Move current hand back to library
    for card in list(hand):
        hand.remove(card)
        library.add(card, position=0)

    # Add specific cards
    for i, spec in enumerate(hand_specs):
        card = Card(
            card_id=base_card_id + i,
            owner_id=player.player_id,
            **spec,
        )
        hand.add(card)


def build_game_with_decks(
    p1_deck: List[DeckEntry],
    p2_deck: List[DeckEntry],
    p1_hand: Optional[List[dict]] = None,
    p2_hand: Optional[List[dict]] = None,
    seed: int = 42,
    p1_name: str = "Alice",
    p2_name: str = "Bob",
) -> Game:
    """Construct a Game with two players from deck lists.

    Follows the pattern from ``rl_self_play.py``.
    """
    random.seed(seed)
    torch.manual_seed(seed)

    p1 = build_player_from_deck(1, p1_name, 10_000, p1_deck)
    p2 = build_player_from_deck(2, p2_name, 20_000, p2_deck)
    game = Game([p1, p2], random_seed=seed)

    # Configure opening hands if specified
    if p1_hand is not None:
        configure_opening_hand(p1, p1_hand, 30_000)
    if p2_hand is not None:
        configure_opening_hand(p2, p2_hand, 40_000)

    return game


# ---------------------------------------------------------------------------
# Game state configuration (adapted from SelfPlayEnv._configure_state)
# ---------------------------------------------------------------------------

def configure_game_state(game: Game) -> None:
    """Reset game to the start of Player 1's first main phase."""
    starting_player = game.players[0]
    game.phase_handler.reset(starting_player.player_id)
    game._active_player_id = starting_player.player_id
    game._priority_player_id = starting_player.player_id
    game._set_priority(starting_player.player_id)
    game._priority_passes = 0
    game._land_plays_remaining = game.rules.lands_per_turn
    game._untap_completed = False

    for player in game.players:
        player.life = 20
        player.mana_pool.clear()
        # Clear battlefield
        battlefield = player.zone(ZoneType.BATTLEFIELD)
        for perm in list(battlefield):
            battlefield.remove(perm)

    game.state_based_actions.check()
    while game.phase_handler.current_phase != PhaseType.MAIN_PRECOMBAT:
        game.advance_phase()
    game.state_based_actions.check()


# ---------------------------------------------------------------------------
# Generic playthrough runner
# ---------------------------------------------------------------------------

MAX_STEPS = 5000


def run_playthrough(
    env: SequentialForge2PEnv,
    bot_fn: Callable,
    scenario_name: str,
    output_dir: str,
    seed: int = 42,
    p1_deck_desc: str = "",
    p2_deck_desc: str = "",
) -> PlaythroughResult:
    """Run a full game using *bot_fn* for action selection.

    *bot_fn(env, action_mask, game, player_id) -> int* returns a legal action.

    Returns a :class:`PlaythroughResult` with step logs and validation assertions.
    """
    game = env.game
    p1, p2 = game.players[0], game.players[1]

    logger = PlaythroughLogger(scenario_name, seed, p1_deck_desc, p2_deck_desc)
    logger.set_opening_hands(env)

    # Initial observation + info
    observation = game.serialize()
    info = env._build_info()

    done = False
    step_count = 0
    all_masks_valid = True
    non_terminal_rewards_zero = True
    last_reward = 0.0

    while not done and step_count < MAX_STEPS:
        action_mask = info["action_mask"]
        legal_count = sum(1 for m in action_mask if m)

        if legal_count == 0:
            all_masks_valid = False
            break

        acting_player_id = game.priority_player.player_id
        action = bot_fn(env, action_mask, game, acting_player_id)
        action_desc = decode_action(env, action)

        # Log BEFORE stepping (so we capture pre-step state)
        logger.log_step(env, action, action_desc)

        observation, reward, terminated, truncated, info = env.step(action)
        step_count += 1
        last_reward = reward

        if not (terminated or truncated) and reward != 0.0:
            non_terminal_rewards_zero = False

        done = terminated or truncated

    winner_id = game.winner
    winner_name = game.player(winner_id).name if winner_id else None
    total_turns = game.phase_handler.turn_number

    result = PlaythroughResult(
        scenario_name=scenario_name,
        seed=seed,
        winner=winner_name,
        total_steps=step_count,
        total_turns=total_turns,
        life_p1=p1.life,
        life_p2=p2.life,
        steps=logger.steps,
    )

    # Validation assertions
    result.assertions.append((all_masks_valid, "All action masks had >=1 legal action"))
    result.assertions.append(
        (non_terminal_rewards_zero, "Rewards 0.0 for non-terminal steps")
    )
    terminal_reward_ok = done and abs(last_reward) == 1.0
    result.assertions.append(
        (terminal_reward_ok, f"Terminal reward is +/-1.0 (got {last_reward})")
    )
    result.assertions.append((done, "Game terminated normally"))
    result.assertions.append(
        (step_count < MAX_STEPS, f"Completed within {MAX_STEPS} steps (used {step_count})")
    )

    # Write output
    safe_name = scenario_name.lower().replace(" ", "_")
    out_path = os.path.join(output_dir, f"{safe_name}.txt")
    logger.write(out_path, result)

    return result


# ---------------------------------------------------------------------------
# Bot wrapper for ScriptedControlBot
# ---------------------------------------------------------------------------

def make_scripted_bot_fn(env: SequentialForge2PEnv):
    """Create a bot_fn compatible with run_playthrough using ScriptedControlBot."""
    from forge2p.rl.scripted_bot import ScriptedControlBot

    bot = ScriptedControlBot(env)
    state = bot.initial_state()

    def bot_fn(env_ref, action_mask, game, player_id):
        nonlocal state
        obs = game.serialize()
        action_idx, _, _, _, new_state, _ = bot.act(
            obs, action_mask, game, state, player_id,
            epsilon=0.0, deterministic=True,
        )
        state = new_state
        return action_idx

    return bot_fn


# ---------------------------------------------------------------------------
# Aggressive bot — plays everything, attacks with all, blocks when favorable
# ---------------------------------------------------------------------------

def _has_valid_targets(env: SequentialForge2PEnv, card: Card, game, player_id: int) -> bool:
    """Check if a targeted spell has at least one valid target on the board."""
    targets = card.target_types
    if not targets:
        return True  # No targeting needed
    can_target_player = "Player" in targets
    can_target_creature = "Creature" in targets
    if can_target_player:
        return True  # Can always target the opponent
    if can_target_creature:
        # Check if any creature exists on the board
        for p in game.players:
            for c in p.zone(ZoneType.BATTLEFIELD):
                if c.is_creature():
                    return True
        return False
    return True


def make_aggressive_bot_fn(env: SequentialForge2PEnv):
    """Bot that aggressively plays cards, attacks, and uses removal."""

    def bot_fn(env_ref: SequentialForge2PEnv, action_mask, game, player_id: int) -> int:
        legal = [i for i, m in enumerate(action_mask) if m]
        if not legal:
            return 0
        phase = game.phase_handler.current_phase
        state = env_ref._interaction_state

        # --- Interaction states ---
        if state == InteractionState.SELECT_TARGET:
            return _aggressive_choose_target(env_ref, legal, game, player_id)
        if state == InteractionState.SELECT_ATTACKER_TO_BLOCK:
            return _aggressive_choose_block_target(env_ref, legal, game)
        if state == InteractionState.ORDER_BLOCKERS:
            return legal[0]

        # DECLARE_ATTACKERS: select all attackers first, then confirm
        if phase == PhaseType.DECLARE_ATTACKERS:
            for a in legal:
                if env_ref.OFFSET_MY_BOARD <= a < env_ref.OFFSET_MY_BOARD + env_ref.BOARD_SIZE:
                    return a
            if env_ref.OFFSET_CONFIRM in legal:
                return env_ref.OFFSET_CONFIRM

        # DECLARE_BLOCKERS: select blockers when favorable, then confirm
        if phase == PhaseType.DECLARE_BLOCKERS:
            for a in legal:
                if env_ref.OFFSET_MY_BOARD <= a < env_ref.OFFSET_MY_BOARD + env_ref.BOARD_SIZE:
                    blocker = env_ref._get_my_board_card(a - env_ref.OFFSET_MY_BOARD)
                    if blocker:
                        attackers = [g.attacker for g in game.combat.groups()]
                        for att in attackers:
                            if blocker.power >= att.toughness or blocker.toughness > att.power:
                                return a
            if env_ref.OFFSET_CONFIRM in legal:
                return env_ref.OFFSET_CONFIRM

        # Generic confirm (stack resolution, etc.)
        if env_ref.OFFSET_CONFIRM in legal:
            return env_ref.OFFSET_CONFIRM

        # Play a land
        for a in legal:
            if env_ref.OFFSET_HAND <= a < env_ref.OFFSET_HAND + env_ref.HAND_SIZE:
                card = env_ref._get_hand_card(a - env_ref.OFFSET_HAND)
                if card and card.is_land():
                    return a

        # Cast removal / burn spells (only if valid targets exist)
        for a in legal:
            if env_ref.OFFSET_HAND <= a < env_ref.OFFSET_HAND + env_ref.HAND_SIZE:
                card = env_ref._get_hand_card(a - env_ref.OFFSET_HAND)
                if card and not card.is_creature() and not card.is_land():
                    if _has_valid_targets(env_ref, card, game, player_id):
                        return a

        # Cast creatures
        for a in legal:
            if env_ref.OFFSET_HAND <= a < env_ref.OFFSET_HAND + env_ref.HAND_SIZE:
                card = env_ref._get_hand_card(a - env_ref.OFFSET_HAND)
                if card and card.is_creature():
                    return a

        # Pass priority
        if env_ref.OFFSET_PASS in legal:
            return env_ref.OFFSET_PASS

        return legal[0]

    return bot_fn


def _aggressive_choose_target(
    env: SequentialForge2PEnv, legal: List[int], game, player_id: int,
) -> int:
    """For targeting: prefer opponent creatures, then opponent player."""
    # Target opponent creature with highest power
    best, best_power = None, -1
    for a in legal:
        if env.OFFSET_OPP_BOARD <= a < env.OFFSET_OPP_BOARD + env.OPP_BOARD_SIZE:
            card = env._get_opp_board_card(a - env.OFFSET_OPP_BOARD)
            if card and card.is_creature() and card.power > best_power:
                best, best_power = a, card.power
    if best is not None:
        return best
    # Target opponent player (face)
    if env.OFFSET_OPP_PLAYER in legal:
        return env.OFFSET_OPP_PLAYER
    # Target own creature (e.g. pump spells)
    for a in legal:
        if env.OFFSET_MY_BOARD <= a < env.OFFSET_MY_BOARD + env.BOARD_SIZE:
            card = env._get_my_board_card(a - env.OFFSET_MY_BOARD)
            if card and card.is_creature():
                return a
    # Self player
    if env.OFFSET_SELF_PLAYER in legal:
        return env.OFFSET_SELF_PLAYER
    return legal[0]


def _aggressive_choose_block_target(
    env: SequentialForge2PEnv, legal: List[int], game,
) -> int:
    """Pick the best attacker to block — prefer one we can kill."""
    blocker = env._pending_source
    best, best_score = None, -1
    for a in legal:
        if env.OFFSET_OPP_BOARD <= a < env.OFFSET_OPP_BOARD + env.OPP_BOARD_SIZE:
            att = env._get_opp_board_card(a - env.OFFSET_OPP_BOARD)
            if att:
                score = 0
                if blocker.power >= att.toughness:
                    score += 10
                if blocker.toughness > att.power:
                    score += 5
                if score > best_score:
                    best, best_score = a, score
    if best is not None:
        return best
    return legal[0]
