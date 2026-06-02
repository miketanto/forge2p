"""Gymnasium environment wrapper for the Forge2P game."""

from __future__ import annotations

from typing import Dict, List, Optional, cast

try:  # pragma: no cover - optional dependency
    import gymnasium as gym
    from gymnasium import spaces
except ImportError:  # pragma: no cover - fallback stub
    gym = None
    spaces = None

from .card import Card
from .game import Game
from .mana import ManaCost
from .player import Player
from .zone import ZoneType


if gym is None or spaces is None:  # pragma: no cover - provide informative stub

    class Forge2PEnv:  # type: ignore[misc]
        """Placeholder when gymnasium is not available."""

        def __init__(self, *_, **__):
            raise ImportError("gymnasium is required to use Forge2PEnv")

else:

    class Forge2PEnv(gym.Env):  # type: ignore[misc]
        """Wraps a :class:`Game` instance with a Gym-compatible interface."""

        metadata = {"render_modes": ["ansi"]}

        def __init__(self, game: Game) -> None:
            super().__init__()
            self.game = game
            self.action_space = spaces.Text(max_length=64)
            self.observation_space = spaces.Dict({})
            self._legal_actions: List[str] = []
            self._pending_cast: Optional[Dict[str, object]] = None

        def reset(self, *, seed: int | None = None, options: Dict | None = None):  # type: ignore[override]
            super().reset(seed=seed)
            if not self.game._started:  # pylint: disable=protected-access
                self.game.start()
            self._pending_cast = None
            observation = self.game.serialize()
            self._update_legal_actions()
            return observation, {"legal_actions": self._legal_actions}

        def step(self, action: str):  # type: ignore[override]
            if isinstance(action, bytes):
                action = action.decode("utf-8")
            if action not in self._legal_actions:
                raise ValueError(f"Illegal action {action}. Legal options: {self._legal_actions}")
            self._apply_action(action)
            observation = self.game.serialize()
            terminated = self.game.winner is not None
            reward = 0.0
            if terminated:
                reward = 1.0 if self.game.winner == self.game.active_player.player_id else -1.0
            self._update_legal_actions()
            info = {"legal_actions": self._legal_actions}
            return observation, reward, terminated, False, info

        def render(self):  # pragma: no cover - simple text render
            return str(self.game.serialize())

        def _apply_action(self, action: str) -> None:
            if self._pending_cast is not None:
                self._apply_pending_payment(action)
            elif action.startswith("cast:"):
                self._start_cast(action)
            elif action.startswith("play-land:"):
                card_id = int(action.split(":", 1)[1])
                card = self.game.find_card(card_id)
                if card is None:
                    raise ValueError(f"Unknown card id {card_id}")
                controller = self.game.priority_player
                self.game.action.play_land(card, controller)
            elif action.startswith("discard:"):
                card_id = int(action.split(":", 1)[1])
                card = self.game.find_card(card_id)
                if card is None:
                    raise ValueError(f"Unknown card id {card_id}")
                controller = self.game.priority_player
                self.game.action.discard_card(card, controller)
            elif action.startswith("activate:"):
                payload, *target_spec = action.split("->", 1)
                _, card_id_str, ability_key = payload.split(":", 2)
                card = self.game.find_card(int(card_id_str))
                if card is None:
                    raise ValueError(f"Unknown card id {card_id_str}")
                controller = self.game.priority_player
                target = None
                if target_spec:
                    target = self.game.resolve_target_spec(target_spec[0])
                self.game.action.activate_ability(card, ability_key, controller, target)
            elif action.startswith("attack:"):
                ids_segment = action.split(":", 1)[1]
                attackers = [int(part) for part in ids_segment.split(",") if part]
                self.game.declare_attackers(attackers)
            elif action.startswith("block:"):
                assignments: Dict[int, List[int]] = {}
                segments = action.split(":", 1)[1]
                if segments:
                    for part in segments.split(";"):
                        if not part:
                            continue
                        attacker_str, blockers_str = part.split("->", 1)
                        blocker_ids = [int(token) for token in blockers_str.split(",") if token]
                        assignments[int(attacker_str)] = blocker_ids
                self.game.declare_blocks(assignments)
            elif action.startswith("assign-damage:"):
                self._apply_damage_assignment(action)
            elif action.startswith("order-trigger:"):
                index = int(action.split(":", 1)[1])
                self.game.select_trigger_order(index)
            elif action == "pass":
                self.game.pass_priority()
            else:
                raise ValueError(f"Unsupported action {action}")
            self.game.state_based_actions.check()
            if self.game._stack_abilities_enabled:
                self.game._flush_pending_triggers()

        def _apply_damage_assignment(self, action: str) -> None:
            """Parse and apply an assign-damage: action string.

            Format: assign-damage:{att_id}->{target1}:{amount},{target2}:{amount}
            Targets are either card_id:amount or player:{pid}:{amount}
            """
            payload = action.split(":", 1)[1]  # strip "assign-damage:"
            att_part, targets_part = payload.split("->", 1)
            attacker_id = int(att_part)
            assignments: Dict[int, int] = {}
            for segment in targets_part.split(","):
                if not segment:
                    continue
                if segment.startswith("player:"):
                    # player:{pid}:{amount}
                    parts = segment.split(":")
                    amount = int(parts[2])
                    assignments[-1] = amount
                else:
                    # {card_id}:{amount}
                    card_id_str, amount_str = segment.split(":")
                    assignments[int(card_id_str)] = int(amount_str)
            self.game.assign_damage(attacker_id, assignments)

        def _start_cast(self, action: str) -> None:
            card_segment = action.split("->", 1)[0]
            card_id = int(card_segment.split(":", 1)[1])
            target = None
            if "->" in action:
                target_spec = action.split("->", 1)[1]
                target = self.game.resolve_target_spec(target_spec)
            card = self.game.find_card(card_id)
            if card is None:
                raise ValueError(f"Unknown card id {card_id}")
            controller = self.game.priority_player
            cost = ManaCost.parse(card.mana_cost)
            if controller.mana_pool.can_pay(cost):
                self.game.action.cast_spell(card, controller, target=target)
                return
            self._pending_cast = {
                "card": card,
                "controller": controller,
                "cost": cost,
                "target": target,
            }

        def _apply_pending_payment(self, action: str) -> None:
            if not action.startswith("pay-mana:"):
                raise ValueError("Only mana payments are allowed while resolving a cast")
            if self._pending_cast is None:
                raise ValueError("No pending cast to pay for")
            source_id = int(action.split(":", 1)[1])
            card = self.game.find_card(source_id)
            if card is None:
                raise ValueError(f"Unknown mana source id {source_id}")
            controller = cast(Player, self._pending_cast["controller"])
            if card.tapped:
                raise ValueError("Cannot pay with an already tapped source")
            self.game.action.tap_for_mana(card, controller)
            cost = cast(ManaCost, self._pending_cast["cost"])
            if controller.mana_pool.can_pay(cost):
                self._complete_pending_cast(controller)

        def _complete_pending_cast(self, controller: Player) -> None:
            if self._pending_cast is None:
                return
            cost = cast(ManaCost, self._pending_cast["cost"])
            if not controller.mana_pool.can_pay(cost):
                raise ValueError("Unable to pay spell cost after generating mana")
            card = cast(Card, self._pending_cast["card"])
            target = self._pending_cast["target"]
            self.game.action.cast_spell(card, controller, target=target)
            self._pending_cast = None

        def _available_mana_sources(self) -> List[int]:
            if self._pending_cast is None:
                return []
            controller = cast(Player, self._pending_cast["controller"])
            battlefield = controller.zone(ZoneType.BATTLEFIELD)
            return [card.card_id for card in battlefield if card.produces_mana() and not card.tapped]

        def _current_legal_actions(self) -> List[str]:
            if self._pending_cast is not None:
                return [f"pay-mana:{card_id}" for card_id in self._available_mana_sources()]
            return self.game.legal_actions()

        def _update_legal_actions(self) -> None:
            self._legal_actions = self._current_legal_actions()
