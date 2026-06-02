"""Play a game from the terminal against a trained policy.

You and the policy each pilot the deterministic mono-red training deck
(Mountains, Sparring Recruit 2/2, Training Captain 2/3, Reserve Infantry 3/2,
Drill Shot burn) on the 54-slot `SequentialForge2PEnv`. On your turn you pick
from a menu of *legal* actions; forced single-option windows (the ~85% of steps
that are just "pass priority") are auto-resolved so you only decide when it
matters. The policy plays the other seat.

Usage::

    cd forge-game
    PYTHONPATH=python/src .venv/bin/python -m forge2p.rl.inference.play_vs_policy \
        --checkpoint policy_stabilized_B_ep650.pt

Options: --human-second (let the AI play first), --sample (AI samples instead of
playing its best move), --seed N, --auto (no input — AI vs random, for testing).
"""

from __future__ import annotations

import argparse
import random
import sys

import numpy as np
import torch

from forge2p.rl.rl_self_play import DEVICE, SelfPlayEnv
from forge2p.rl.training.rl_self_play_ppo_lstm_encoder import (
    PPOSelfPlayEncoderConfig,
    _policy_from_checkpoint,
)
from forge2p.sequential_env import InteractionState, SequentialForge2PEnv
from forge2p.phase import PhaseType
from forge2p.zone import ZoneType

E = SequentialForge2PEnv  # for OFFSET_* constants


def card_label(c) -> str:
    if c is None:
        return "?"
    if c.is_land():
        tap = " [tapped]" if getattr(c, "tapped", False) else ""
        return f"{c.name}{tap}"
    pt = f" {c.power}/{c.toughness}" if c.is_creature() else ""
    cost = f" {{{c.mana_cost}}}" if c.mana_cost else ""
    tap = " [tapped]" if getattr(c, "tapped", False) else ""
    return f"{c.name}{pt}{cost}{tap}"


def describe(env: SequentialForge2PEnv, action: int) -> str:
    g = env.game
    st = env._interaction_state
    phase = g.phase_handler.current_phase
    if action == E.OFFSET_PASS:
        return "Pass priority"
    if action == E.OFFSET_CONFIRM:
        if phase == PhaseType.DECLARE_ATTACKERS:
            return "Done declaring attackers"
        if phase == PhaseType.DECLARE_BLOCKERS:
            return "Done declaring blocks"
        return "Confirm"
    if action == E.OFFSET_OPP_PLAYER:
        return "the OPPONENT (face)"
    if action == E.OFFSET_SELF_PLAYER:
        return "YOURSELF (face)"
    if E.OFFSET_HAND <= action < E.OFFSET_HAND + E.HAND_SIZE:
        card = env._get_hand_card(action - E.OFFSET_HAND)
        if st != InteractionState.NEUTRAL:
            return f"choose {card_label(card)}"
        if card and card.is_land():
            return f"Play land — {card_label(card)}"
        return f"Cast — {card_label(card)}"
    if E.OFFSET_MY_BOARD <= action < E.OFFSET_MY_BOARD + E.BOARD_SIZE:
        card = env._get_my_board_card(action - E.OFFSET_MY_BOARD)
        if phase == PhaseType.DECLARE_ATTACKERS:
            return f"Attack with {card_label(card)}"
        if phase == PhaseType.DECLARE_BLOCKERS:
            return f"Block with {card_label(card)}"
        return f"Use {card_label(card)}"
    if E.OFFSET_OPP_BOARD <= action < E.OFFSET_OPP_BOARD + E.OPP_BOARD_SIZE:
        card = env._get_opp_board_card(action - E.OFFSET_OPP_BOARD)
        return f"{card_label(card)} (opponent's)"
    return f"action {action}"


def render(env: SequentialForge2PEnv, human_id: int) -> None:
    g = env.game
    me = g.player(human_id)
    opp = g.opponents(human_id)[0]
    phase = g.phase_handler.current_phase
    turn_owner = "YOU" if g.active_player.player_id == human_id else "AI"
    print("\n" + "=" * 64)
    print(f"  {turn_owner}'s turn   |   phase: {phase.name}")
    print(f"  YOU: {me.life} life   (hand {len(me.zone(ZoneType.HAND))}, "
          f"library {len(me.zone(ZoneType.LIBRARY))})")
    print(f"  AI : {opp.life} life   (hand {len(opp.zone(ZoneType.HAND))}, "
          f"library {len(opp.zone(ZoneType.LIBRARY))})")

    def board(player):
        cards = sorted(player.zone(ZoneType.BATTLEFIELD), key=lambda c: c.card_id)
        return ", ".join(card_label(c) for c in cards) or "(empty)"

    print(f"  AI board : {board(opp)}")
    print(f"  Your board: {board(me)}")
    hand = me.zone(ZoneType.HAND)
    print(f"  Your hand : " + (", ".join(card_label(c) for c in hand) or "(empty)"))
    print("-" * 64)


def ask(n: int) -> int | None:
    while True:
        try:
            raw = input(f"  Pick [0-{n - 1}] (q to quit): ").strip().lower()
        except EOFError:
            return None
        if raw in ("q", "quit", "exit"):
            return None
        if raw.isdigit() and 0 <= int(raw) < n:
            return int(raw)
        print("    not a valid choice")


def main() -> None:
    p = argparse.ArgumentParser(description="Play against a trained forge2p policy.")
    p.add_argument("--checkpoint", default="policy_stabilized_B_ep650.pt", help="Policy checkpoint to face.")
    p.add_argument("--seed", type=int, default=None, help="Game seed (random each run if omitted).")
    p.add_argument("--human-second", action="store_true", help="Let the AI take the first turn.")
    p.add_argument("--sample", action="store_true", help="AI samples its move instead of playing its best.")
    p.add_argument("--auto", action="store_true", help="No input: your seat plays random (for testing).")
    args = p.parse_args()

    seed = args.seed if args.seed is not None else random.randint(0, 2**31 - 1)
    random.seed(seed)
    torch.manual_seed(seed)

    policy = _policy_from_checkpoint(PPOSelfPlayEncoderConfig(), args.checkpoint)
    env = SelfPlayEnv(seed=seed, alternate_starting_player=False)
    observation, info = env.reset(seed=seed)
    human_id = env.game.players[1].player_id if args.human_second else env.game.players[0].player_id
    ai_state = policy.initial_state(device=DEVICE)

    print(f"\nFacing checkpoint: {args.checkpoint}   (seed {seed})")
    print("Deck: mono-red aggro mirror. You win by getting the AI to 0 life.")

    steps = 0
    quit_game = False
    while env.game.winner is None and steps < 6000 and not quit_game:
        mask = np.asarray(info["action_mask"], dtype=bool)
        legal = list(np.nonzero(mask)[0])
        if not legal:
            break
        acting = env.game.priority_player.player_id

        if acting == human_id:
            if args.auto:
                action = int(random.choice(legal))
            elif len(legal) == 1:
                action = legal[0]  # forced — auto-resolve, no prompt
            else:
                render(env, human_id)
                if env._interaction_state == InteractionState.SELECT_TARGET:
                    print("  Choose a TARGET:")
                elif env._interaction_state != InteractionState.NEUTRAL:
                    print(f"  ({env._interaction_state.name}):")
                for i, a in enumerate(legal):
                    print(f"    [{i}] {describe(env, a)}")
                choice = ask(len(legal))
                if choice is None:
                    quit_game = True
                    break
                action = legal[choice]
        else:
            with torch.no_grad():
                action, _, _, _, ai_state, _ = policy.act(
                    observation, info["action_mask"], env.game, ai_state, acting,
                    epsilon=0.0, deterministic=not args.sample,
                )
            action = int(action)
            if len(legal) > 1:  # only narrate real AI decisions, not forced passes
                print(f"  🤖 AI: {describe(env, action)}")

        observation, _, terminated, truncated, info = env.step(action)
        steps += 1

    print("\n" + "=" * 64)
    if quit_game:
        print("  Quit.")
    elif env.game.winner == human_id:
        print("  🏆 YOU WIN.")
    elif env.game.winner is not None:
        print("  💀 The AI wins.")
    else:
        print("  Draw / step cap reached.")
    print("=" * 64)


if __name__ == "__main__":
    main()
