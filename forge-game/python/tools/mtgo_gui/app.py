"""MTGO-like GUI for the Forge2P MTG engine.

Launch with:
    cd python && PYTHONPATH=src:. python3 -m tools.mtgo_gui
"""

from __future__ import annotations

import json
import pathlib
import random
import webbrowser
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles

from forge2p.card import Card
from forge2p.env import Forge2PEnv
from forge2p.game import Game
from forge2p.phase import PhaseType
from forge2p.player import Player
from forge2p.zone import ZoneType

app = FastAPI(title="Forge MTGO GUI", version="0.2")

_STATIC_DIR = pathlib.Path(__file__).parent / "static"


# ---------------------------------------------------------------------------
# Deck builders — two distinct, flavorful 40-card decks
# ---------------------------------------------------------------------------

def _build_rw_aggro(player_id: int, name: str, base_card_id: int) -> Player:
    """Red/White Aggro — Haste creatures, Prowess, Soul Warden, Raid tokens, burn."""
    player = Player(player_id=player_id, name=name)
    player.ensure_zones()
    library = player.zone(ZoneType.LIBRARY)
    offset = 0

    def add(**kwargs: Any) -> None:
        nonlocal offset
        library.add(Card(card_id=base_card_id + offset, owner_id=player_id, **kwargs))
        offset += 1

    # Lands (16)
    for _ in range(8):
        add(name="Mountain", types=("Land",), mana_production="R")
    for _ in range(8):
        add(name="Plains", types=("Land",), mana_production="W")

    # Monastery Swiftspear (4) — 1/2 Haste, Prowess
    for _ in range(4):
        add(name="Monastery Swiftspear", mana_cost="R", types=("Creature",),
            subtypes=("Human", "Monk"), power=1, toughness=2,
            keywords={"HASTE"})

    # Soul Warden (4) — 1/1, ETB trigger: gain life
    for _ in range(4):
        add(name="Soul Warden", mana_cost="W", types=("Creature",),
            subtypes=("Human", "Cleric"), power=1, toughness=1)

    # Battle Rager (3) — 2/2, attack trigger: gain 1 life
    for _ in range(3):
        add(name="Battle Rager", mana_cost="1R", types=("Creature",),
            power=2, toughness=2)

    # Mardu Hordechief (2) — 3/2, Raid ETB: create 1/1 Warrior token
    for _ in range(2):
        add(name="Mardu Hordechief", mana_cost="2W", types=("Creature",),
            subtypes=("Human", "Warrior"), power=3, toughness=2)

    # Lightning Bolt (4) — R, Instant, 3 damage
    for _ in range(4):
        add(name="Lightning Bolt", mana_cost="R", types=("Instant",),
            target_types=("Player", "Creature"))

    # Swords to Plowshares (2) — W, Instant, exile creature
    for _ in range(2):
        add(name="Swords to Plowshares", mana_cost="W", types=("Instant",),
            target_types=("Creature",))

    # Burst Lightning (2) — R, Instant, 2 damage (4 if kicked)
    for _ in range(2):
        add(name="Burst Lightning", mana_cost="R", types=("Instant",),
            target_types=("Player", "Creature"), kicker_cost="4")

    # Sparring Recruit (3) — 1R, 2/2 vanilla beaters
    for _ in range(3):
        add(name="Sparring Recruit", mana_cost="1R", types=("Creature",),
            power=2, toughness=2)

    return player


def _build_br_control(player_id: int, name: str, base_card_id: int) -> Player:
    """Black/Red Control — Blood Artist, Firebrand Archer, removal, burn."""
    player = Player(player_id=player_id, name=name)
    player.ensure_zones()
    library = player.zone(ZoneType.LIBRARY)
    offset = 0

    def add(**kwargs: Any) -> None:
        nonlocal offset
        library.add(Card(card_id=base_card_id + offset, owner_id=player_id, **kwargs))
        offset += 1

    # Lands (16)
    for _ in range(8):
        add(name="Swamp", types=("Land",), mana_production="B")
    for _ in range(8):
        add(name="Mountain", types=("Land",), mana_production="R")

    # Blood Artist (4) — 1B, 0/1, trigger: when creature dies, drain 1
    for _ in range(4):
        add(name="Blood Artist", mana_cost="1B", types=("Creature",),
            subtypes=("Vampire",), power=0, toughness=1)

    # Firebrand Archer (4) — 1R, 2/1, trigger: noncreature spell → 1 dmg
    for _ in range(4):
        add(name="Firebrand Archer", mana_cost="1R", types=("Creature",),
            subtypes=("Human", "Archer"), power=2, toughness=1)

    # Shadowmage Infiltrator (3) — 1UB → use 1B, 1/3, combat damage → draw
    # (registered as triggered ability, using B cost since we have Swamps)
    for _ in range(3):
        add(name="Shadowmage Infiltrator", mana_cost="1B", types=("Creature",),
            subtypes=("Human", "Wizard"), power=1, toughness=3,
            keywords={"FEAR"})

    # Murder (3) — 1BB, destroy creature
    for _ in range(3):
        add(name="Murder", mana_cost="1BB", types=("Instant",),
            target_types=("Creature",))

    # Tragic Slip (2) — B, -1/-1 (or -13/-13 if Morbid)
    for _ in range(2):
        add(name="Tragic Slip", mana_cost="B", types=("Instant",),
            target_types=("Creature",))

    # Lightning Bolt (3) — R, 3 damage
    for _ in range(3):
        add(name="Lightning Bolt", mana_cost="R", types=("Instant",),
            target_types=("Player", "Creature"))

    # Drill Shot (2) — R, Sorcery, 3 damage
    for _ in range(2):
        add(name="Drill Shot", mana_cost="R", types=("Sorcery",),
            target_types=("Player", "Creature"))

    # Reserve Infantry (3) — 2R, 3/2 beaters
    for _ in range(3):
        add(name="Reserve Infantry", mana_cost="2R", types=("Creature",),
            power=3, toughness=2)

    return player


# Keep the old builder for goldfish mode
def _build_simple_deck(player_id: int, name: str, base_card_id: int) -> Player:
    """Simple 40-card red deck for goldfish mode."""
    player = Player(player_id=player_id, name=name)
    player.ensure_zones()
    library = player.zone(ZoneType.LIBRARY)
    offset = 0

    def add(**kwargs: Any) -> None:
        nonlocal offset
        library.add(Card(card_id=base_card_id + offset, owner_id=player_id, **kwargs))
        offset += 1

    for _ in range(16):
        add(name="Mountain", types=("Land",), mana_production="R")
    for _ in range(12):
        add(name="Sparring Recruit", mana_cost="1R", types=("Creature",), power=2, toughness=2)
    for _ in range(8):
        add(name="Training Captain", mana_cost="2R", types=("Creature",), power=2, toughness=3)
    for _ in range(4):
        add(name="Drill Shot", mana_cost="R", types=("Sorcery",), target_types=("Player", "Creature"))
    return player


# ---------------------------------------------------------------------------
# Card serialization helpers
# ---------------------------------------------------------------------------

def _serialize_card(card: Card, actions: List[str] | None = None) -> Dict[str, Any]:
    return {
        "card_id": card.card_id,
        "name": card.name,
        "mana_cost": card.mana_cost or "",
        "types": list(card.types),
        "subtypes": list(card.subtypes),
        "power": card.power,
        "toughness": card.toughness,
        "effective_power": card.effective_power if card.is_creature() else None,
        "effective_toughness": card.effective_toughness if card.is_creature() else None,
        "keywords": sorted(card.keywords),
        "tapped": card.tapped,
        "counters": dict(card.counters),
        "damage_marked": card.damage_marked,
        "mana_production": card.mana_production or "",
        "summoning_sick": card.summoning_sick,
        "actions": actions or [],
    }


def _build_card_actions(legal_actions: List[str]) -> Dict[int, List[str]]:
    """Map card_id -> list of legal actions referencing that card."""
    mapping: Dict[int, List[str]] = {}
    for action in legal_actions:
        if action == "pass":
            continue
        card_ids = _extract_card_ids_from_action(action)
        for cid in card_ids:
            mapping.setdefault(cid, []).append(action)
    return mapping


def _extract_card_ids_from_action(action: str) -> List[int]:
    """Extract card IDs that are the *source* of an action."""
    ids: List[int] = []
    try:
        if action.startswith("play-land:"):
            ids.append(int(action.split(":", 1)[1]))
        elif action.startswith("cast:"):
            card_segment = action.split("->", 1)[0]
            ids.append(int(card_segment.split(":", 1)[1]))
        elif action.startswith("discard:"):
            ids.append(int(action.split(":", 1)[1]))
        elif action.startswith("activate:"):
            payload = action.split("->", 1)[0]
            _, card_id_str, _ = payload.split(":", 2)
            ids.append(int(card_id_str))
        elif action.startswith("pay-mana:"):
            ids.append(int(action.split(":", 1)[1]))
        elif action.startswith("attack:"):
            for part in action.split(":", 1)[1].split(","):
                if part.strip():
                    ids.append(int(part.strip()))
        elif action.startswith("block:"):
            segments = action.split(":", 1)[1]
            for part in segments.split(";"):
                if not part:
                    continue
                _att, blockers = part.split("->", 1)
                for b in blockers.split(","):
                    if b.strip():
                        ids.append(int(b.strip()))
        elif action.startswith("flashback:"):
            card_segment = action.split("->", 1)[0]
            ids.append(int(card_segment.split(":", 1)[1]))
        elif action.startswith("assign-damage:"):
            payload = action.split(":", 1)[1]
            att_part = payload.split("->", 1)[0]
            ids.append(int(att_part))
    except (ValueError, IndexError):
        pass
    return ids


# ---------------------------------------------------------------------------
# GameSession — wraps Forge2PEnv with two-player + goldfish support
# ---------------------------------------------------------------------------

@dataclass
class GameSession:
    env: Forge2PEnv
    game: Game
    mode: str = "two_player"  # "two_player" or "goldfish"
    viewing_player_id: int = 1  # whose perspective the board shows
    trajectory: List[Dict[str, Any]] = field(default_factory=list)
    game_log: List[str] = field(default_factory=list)
    step_count: int = 0
    seed: int = 0
    _legal_actions: List[str] = field(default_factory=list)
    _pass_until_phase: Optional[PhaseType] = None
    _pass_until_my_turn: bool = False  # pass until it's viewing_player's turn

    @property
    def is_goldfish(self) -> bool:
        return self.mode == "goldfish"

    def get_state(self) -> Dict[str, Any]:
        """Build full state payload for the frontend."""
        game = self.game
        phase = game.phase_handler.current_phase
        legal = self._legal_actions
        card_actions = _build_card_actions(legal)

        players: Dict[int, Any] = {}
        for player in game.players:
            hand = player.zone(ZoneType.HAND)
            battlefield = player.zone(ZoneType.BATTLEFIELD)
            graveyard = player.zone(ZoneType.GRAVEYARD)
            exile = player.zone(ZoneType.EXILE)

            # In two-player mode, always show both hands (same human)
            # In goldfish, show both hands too
            hand_data = [
                _serialize_card(c, card_actions.get(c.card_id))
                for c in hand
            ]

            players[player.player_id] = {
                "name": player.name,
                "life": player.life,
                "mana_pool": player.mana_pool.as_dict(),
                "hand": hand_data,
                "battlefield": [
                    _serialize_card(c, card_actions.get(c.card_id))
                    for c in battlefield
                ],
                "graveyard": [_serialize_card(c) for c in graveyard],
                "exile": [_serialize_card(c) for c in exile],
                "library_count": len(player.zone(ZoneType.LIBRARY)),
            }

        # Combat info
        combat_info: Dict[str, Any] = {"attackers": [], "blockers": {}}
        for group in game.combat.groups():
            combat_info["attackers"].append(group.attacker.card_id)
            if group.blockers:
                combat_info["blockers"][group.attacker.card_id] = [
                    b.card_id for b in group.blockers
                ]

        # Damage assignment info (when manual assignment is pending)
        damage_assignment_info = None
        if game._damage_assignment_pending and game._damage_assignment_queue:
            att_id = game._damage_assignment_queue[0]
            att_group = game.combat._attackers.get(att_id)
            if att_group:
                att_card = att_group.attacker
                living_blockers = [
                    b for b in att_group.blockers
                    if b.zone is not None and b.zone.zone_type == ZoneType.BATTLEFIELD
                ]
                damage_assignment_info = {
                    "attacker_id": att_card.card_id,
                    "attacker_name": att_card.name,
                    "attacker_power": att_card.effective_power,
                    "has_trample": att_card.has_keyword("TRAMPLE"),
                    "blockers": [
                        {
                            "card_id": b.card_id,
                            "name": b.name,
                            "toughness": b.effective_toughness,
                            "damage_marked": b.damage_marked,
                        }
                        for b in living_blockers
                    ],
                    "defender_player_id": att_group.defender.player_id,
                }

        # Stack (include caster + target info, handles spells AND abilities)
        stack_items = []
        for so in game.stack.stack_objects():
            if so.object_type == "spell":
                card = so.source_card
                entry = _serialize_card(card)
                entry["controller_id"] = card.controller_id or card.owner_id
                entry["object_type"] = "spell"
                target = game.action._pending_targets.get(card.card_id)
                if target is not None:
                    if isinstance(target, Card):
                        entry["target_desc"] = target.name
                    elif isinstance(target, Player):
                        entry["target_desc"] = target.name
                    else:
                        entry["target_desc"] = str(target)
                else:
                    entry["target_desc"] = None
            else:
                # Activated or triggered ability
                entry = {
                    "card_id": so.source_card.card_id if so.source_card else 0,
                    "name": so.description or f"{so.source_card.name} ability",
                    "object_type": so.object_type,
                    "source_card_name": so.source_card.name if so.source_card else "Unknown",
                    "controller_id": so.controller_id,
                    "description": so.description,
                    "ability_key": so.ability_key,
                    "target_desc": None,
                    "types": [],
                    "mana_cost": "",
                }
                if so.target is not None:
                    if isinstance(so.target, Card):
                        entry["target_desc"] = so.target.name
                    elif isinstance(so.target, Player):
                        entry["target_desc"] = so.target.name
                    else:
                        entry["target_desc"] = str(so.target)
            stack_items.append(entry)

        # Trigger ordering info
        trigger_ordering = None
        if game._trigger_ordering_pending:
            trigger_ordering = [
                {
                    "index": i,
                    "description": pt.trigger.description,
                    "source_card_id": pt.trigger.source_card_id,
                }
                for i, pt in enumerate(game._trigger_ordering_pending)
            ]

        # In two-player mode, viewing_player tracks priority
        if not self.is_goldfish:
            self.viewing_player_id = game._priority_player_id

        return {
            "turn": game.phase_handler.turn_number,
            "phase": phase.name,
            "active_player": game._active_player_id,
            "priority_player": game._priority_player_id,
            "viewing_player_id": self.viewing_player_id,
            "mode": self.mode,
            "players": players,
            "stack": stack_items,
            "combat": combat_info,
            "legal_actions": legal,
            "card_actions": {str(k): v for k, v in card_actions.items()},
            "trigger_ordering": trigger_ordering,
            "damage_assignment": damage_assignment_info,
            "game_log": self.game_log[-50:],
            "game_over": game.winner is not None,
            "winner": game.winner,
        }

    def execute_action(self, action_str: str) -> Dict[str, Any]:
        """Execute an action and auto-advance through boring phases."""
        if action_str not in self._legal_actions:
            return {"type": "error", "message": f"Illegal action: {action_str}"}

        self._record_step(action_str)
        self._log_action(action_str, self.game._priority_player_id)

        try:
            obs, reward, terminated, truncated, info = self.env.step(action_str)
        except Exception as e:
            return {"type": "error", "message": str(e)}

        self._legal_actions = list(info.get("legal_actions", []))

        if terminated:
            return {"type": "game_over", "winner": self.game.winner, "state": self.get_state()}

        # Auto-advance through boring phases
        result = self._auto_advance()
        if result:
            return result

        return {"type": "state", **self.get_state()}

    def pass_until(self, target: str) -> Dict[str, Any]:
        """Set pass-until mode and auto-advance."""
        phase_map = {
            "UPKEEP": PhaseType.UPKEEP,
            "MAIN_PRECOMBAT": PhaseType.MAIN_PRECOMBAT,
            "BEGIN_COMBAT": PhaseType.BEGIN_COMBAT,
            "DECLARE_ATTACKERS": PhaseType.DECLARE_ATTACKERS,
            "MAIN_POSTCOMBAT": PhaseType.MAIN_POSTCOMBAT,
            "END": PhaseType.END,
            "CLEANUP": PhaseType.CLEANUP,
        }
        if target == "MY_TURN":
            self._pass_until_my_turn = True
            self._pass_until_phase = None
            self.game_log.append("Auto-passing until your next turn...")
        elif target in phase_map:
            self._pass_until_phase = phase_map[target]
            self._pass_until_my_turn = False
            self.game_log.append(f"Auto-passing until {target.replace('_', ' ').title()}...")
        else:
            return {"type": "error", "message": f"Unknown phase: {target}"}

        result = self._auto_advance()
        if result:
            return result
        return {"type": "state", **self.get_state()}

    def _auto_advance(self) -> Optional[Dict[str, Any]]:
        """Auto-pass through phases where there's no meaningful decision.

        Works for BOTH two-player and goldfish modes:
        - Skip boring phases (UNTAP, UPKEEP, DRAW, etc.) when only "pass" is legal
        - In goldfish: also auto-pass for the opponent entirely
        - Stop at main/combat phases on the active player's turn
        - When pass_until is set, auto-pass even with choices until target reached
        """
        ALWAYS_STOP_PHASES = {
            PhaseType.MAIN_PRECOMBAT,
            PhaseType.MAIN_POSTCOMBAT,
        }
        max_iterations = 500
        iterations = 0
        while self.game.winner is None and iterations < max_iterations:
            iterations += 1
            legal = self._legal_actions
            if not legal:
                break

            priority_id = self.game._priority_player_id
            active_id = self.game._active_player_id
            is_active_player = priority_id == active_id
            current_phase = self.game.phase_handler.current_phase

            # Check if pass-until target is reached
            if self._pass_until_phase is not None:
                if current_phase == self._pass_until_phase and is_active_player:
                    self._pass_until_phase = None
                    break
                # Must stop for mandatory choices (trigger ordering, damage assignment)
                if any(a.startswith("order-trigger:") for a in legal):
                    self._pass_until_phase = None
                    break
                if any(a.startswith("assign-damage:") for a in legal):
                    self._pass_until_phase = None
                    break
                # Auto-pass
                if "pass" in legal:
                    action = "pass"
                    self._record_step(action)
                    self._log_action(action, priority_id)
                else:
                    # Can't pass — need user input, cancel pass-until
                    self._pass_until_phase = None
                    break

            elif self._pass_until_my_turn:
                if active_id == self.viewing_player_id and current_phase == PhaseType.MAIN_PRECOMBAT:
                    self._pass_until_my_turn = False
                    break
                if any(a.startswith("order-trigger:") for a in legal):
                    self._pass_until_my_turn = False
                    break
                if any(a.startswith("assign-damage:") for a in legal):
                    self._pass_until_my_turn = False
                    break
                if "pass" in legal:
                    action = "pass"
                    self._record_step(action)
                    self._log_action(action, priority_id)
                else:
                    self._pass_until_my_turn = False
                    break

            elif self.is_goldfish and priority_id != self.viewing_player_id:
                # Goldfish: opponent always auto-passes
                action = "pass" if "pass" in legal else legal[0]
                self._record_step(action)
                self._log_action(action, priority_id)
            else:
                # Two-player or human in goldfish: auto-advance boring phases
                if len(legal) > 1:
                    break
                # Stop if there are items on the stack — let the user see triggers/abilities
                if len(self.game.stack) > 0:
                    break
                if is_active_player and current_phase in ALWAYS_STOP_PHASES:
                    break
                action = legal[0]
                self._record_step(action)

            try:
                obs, reward, terminated, truncated, info = self.env.step(action)
            except Exception:
                break

            self._legal_actions = list(info.get("legal_actions", []))

            if terminated:
                return {"type": "game_over", "winner": self.game.winner, "state": self.get_state()}

        return None

    def _record_step(self, action: str) -> None:
        self.trajectory.append({
            "step": self.step_count,
            "turn": self.game.phase_handler.turn_number,
            "phase": self.game.phase_handler.current_phase.name,
            "priority_player": self.game._priority_player_id,
            "legal_actions": list(self._legal_actions),
            "action": action,
            "is_human": True,
        })
        self.step_count += 1

    def _log_action(self, action: str, player_id: int) -> None:
        player = self.game.player(player_id)
        name = player.name

        if action == "pass":
            self.game_log.append(f"{name} passes priority")
        elif action.startswith("play-land:"):
            card_id = int(action.split(":", 1)[1])
            card = self.game.find_card(card_id)
            card_name = card.name if card else f"#{card_id}"
            self.game_log.append(f"{name} plays {card_name}")
        elif action.startswith("cast:"):
            card_segment = action.split("->", 1)[0]
            card_id = int(card_segment.split(":", 1)[1])
            card = self.game.find_card(card_id)
            card_name = card.name if card else f"#{card_id}"
            target_str = ""
            if "->" in action:
                target_str = " -> " + action.split("->", 1)[1]
            self.game_log.append(f"{name} casts {card_name}{target_str}")
        elif action.startswith("activate:"):
            payload = action.split("->", 1)[0]
            _, card_id_str, key = payload.split(":", 2)
            card = self.game.find_card(int(card_id_str))
            card_name = card.name if card else f"#{card_id_str}"
            self.game_log.append(f"{name} activates {card_name} ({key})")
        elif action.startswith("attack:"):
            ids = action.split(":", 1)[1]
            self.game_log.append(f"{name} attacks with {ids}")
        elif action.startswith("block:"):
            self.game_log.append(f"{name} blocks: {action.split(':', 1)[1]}")
        elif action.startswith("discard:"):
            card_id = int(action.split(":", 1)[1])
            card = self.game.find_card(card_id)
            card_name = card.name if card else f"#{card_id}"
            self.game_log.append(f"{name} discards {card_name}")
        elif action.startswith("order-trigger:"):
            index = int(action.split(":", 1)[1])
            if index < len(self.game._trigger_ordering_pending):
                pt = self.game._trigger_ordering_pending[index]
                self.game_log.append(f"{name} orders trigger: {pt.trigger.description}")
        elif action.startswith("pay-mana:"):
            card_id = int(action.split(":", 1)[1])
            card = self.game.find_card(card_id)
            card_name = card.name if card else f"#{card_id}"
            self.game_log.append(f"{name} taps {card_name} for mana")
        elif action.startswith("assign-damage:"):
            payload = action.split(":", 1)[1]
            att_part = payload.split("->", 1)[0]
            att_card = self.game.find_card(int(att_part))
            att_name = att_card.name if att_card else f"#{att_part}"
            targets_str = payload.split("->", 1)[1] if "->" in payload else ""
            self.game_log.append(f"{name} assigns {att_name}'s damage: {targets_str}")
        else:
            self.game_log.append(f"{name}: {action}")

    def export_trajectory(self) -> str:
        """Export trajectory as JSONL."""
        lines = [json.dumps(step) for step in self.trajectory]
        return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Session management
# ---------------------------------------------------------------------------

_SESSION: Optional[GameSession] = None


def _create_session(seed: int = 42, mode: str = "two_player") -> GameSession:
    random.seed(seed)

    if mode == "two_player":
        p1 = _build_rw_aggro(1, "Chandra", 10_000)
        p2 = _build_br_control(2, "Liliana", 20_000)
    else:
        p1 = _build_simple_deck(1, "Player 1", 10_000)
        p2 = _build_simple_deck(2, "Opponent", 20_000)

    game = Game([p1, p2], random_seed=seed)
    game.enable_stack_abilities()
    env = Forge2PEnv(game)
    obs, info = env.reset(seed=seed)
    legal = list(info.get("legal_actions", []))

    session = GameSession(
        env=env,
        game=game,
        mode=mode,
        viewing_player_id=1,
        seed=seed,
        _legal_actions=legal,
    )

    session.game_log.append(f"--- Game started (seed={seed}, mode={mode}) ---")
    session.game_log.append(f"Turn {game.phase_handler.turn_number} - {game.phase_handler.current_phase.name}")

    # Auto-advance through boring opening phases
    session._auto_advance()

    return session


# ---------------------------------------------------------------------------
# REST endpoints
# ---------------------------------------------------------------------------

@app.get("/", response_class=HTMLResponse)
async def index() -> HTMLResponse:
    html_path = _STATIC_DIR / "index.html"
    return HTMLResponse(content=html_path.read_text(encoding="utf-8"))


@app.get("/api/trajectory")
async def download_trajectory() -> Response:
    if _SESSION is None:
        return Response(content="No active session", status_code=404)
    payload = _SESSION.export_trajectory()
    headers = {"Content-Disposition": "attachment; filename=trajectory.jsonl"}
    return Response(content=payload, media_type="application/jsonl", headers=headers)


# ---------------------------------------------------------------------------
# WebSocket handler
# ---------------------------------------------------------------------------

@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket) -> None:
    global _SESSION
    await ws.accept()
    try:
        while True:
            data = await ws.receive_json()
            msg_type = data.get("type", "")

            if msg_type == "start":
                seed = data.get("seed", 42)
                mode = data.get("mode", "two_player")
                _SESSION = _create_session(seed=seed, mode=mode)
                state = _SESSION.get_state()
                await ws.send_json({"type": "state", **state})

            elif msg_type == "action":
                if _SESSION is None:
                    await ws.send_json({"type": "error", "message": "No active game. Send start first."})
                    continue
                action_str = data.get("action", "")
                result = _SESSION.execute_action(action_str)
                await ws.send_json(result)

            elif msg_type == "pass_until":
                if _SESSION is None:
                    await ws.send_json({"type": "error", "message": "No active game."})
                    continue
                target = data.get("target", "")
                result = _SESSION.pass_until(target)
                await ws.send_json(result)

            elif msg_type == "get_state":
                if _SESSION is None:
                    await ws.send_json({"type": "error", "message": "No active game."})
                    continue
                state = _SESSION.get_state()
                await ws.send_json({"type": "state", **state})

            else:
                await ws.send_json({"type": "error", "message": f"Unknown message type: {msg_type}"})

    except WebSocketDisconnect:
        pass
    except Exception as e:
        try:
            await ws.send_json({"type": "error", "message": str(e)})
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import os
    import sys

    _src_dir = os.path.join(os.path.dirname(__file__), "../../src")
    if _src_dir not in sys.path:
        sys.path.insert(0, os.path.abspath(_src_dir))

    import uvicorn

    port = 8080
    print(f"Starting Forge MTGO GUI on http://localhost:{port}")
    webbrowser.open(f"http://localhost:{port}")
    uvicorn.run("tools.mtgo_gui.app:app", host="0.0.0.0", port=port, log_level="info")
