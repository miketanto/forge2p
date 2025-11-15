"""Gymnasium environment wrapper for the Forge2P game."""

from __future__ import annotations

from typing import Dict, List

try:  # pragma: no cover - optional dependency
    import gymnasium as gym
    from gymnasium import spaces
except ImportError:  # pragma: no cover - fallback stub
    gym = None
    spaces = None

from .game import Game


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

        def reset(self, *, seed: int | None = None, options: Dict | None = None):  # type: ignore[override]
            super().reset(seed=seed)
            if not self.game._started:  # pylint: disable=protected-access
                self.game.start()
            observation = self.game.serialize()
            self._legal_actions = self.game.legal_actions()
            return observation, {"legal_actions": self._legal_actions}

        def step(self, action: str):  # type: ignore[override]
            if isinstance(action, bytes):
                action = action.decode("utf-8")
            legal = self.game.legal_actions()
            if action not in legal:
                raise ValueError(f"Illegal action {action}. Legal options: {legal}")
            self._apply_action(action)
            observation = self.game.serialize()
            terminated = self.game.winner is not None
            reward = 0.0
            if terminated:
                reward = 1.0 if self.game.winner == self.game.active_player.player_id else -1.0
            info = {"legal_actions": self.game.legal_actions()}
            return observation, reward, terminated, False, info

        def render(self):  # pragma: no cover - simple text render
            return str(self.game.serialize())

        def _apply_action(self, action: str) -> None:
            if action.startswith("cast:"):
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
                self.game.action.cast_spell(card, controller, target=target)
                self.game.action.resolve_top_of_stack()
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
            elif action.startswith("tap-land:"):
                card_id = int(action.split(":", 1)[1])
                card = self.game.find_card(card_id)
                if card is None:
                    raise ValueError(f"Unknown card id {card_id}")
                controller = self.game.priority_player
                self.game.action.tap_for_mana(card, controller)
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
            elif action == "pass":
                self.game.pass_priority()
            else:
                raise ValueError(f"Unsupported action {action}")
            self.game.state_based_actions.check()
