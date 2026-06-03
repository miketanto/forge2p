"""Sequential (Slot-based) Gymnasium environment for Forge2P."""

from __future__ import annotations

from enum import Enum, auto
from typing import Dict, List, Optional, Set, Tuple, Union

import numpy as np

try:
    import gymnasium as gym
    from gymnasium import spaces
except ImportError:
    gym = None
    spaces = None

from .card import Card
from .game import Game
from .player import Player
from .zone import ZoneType
from .phase import PhaseType
from .mana import ManaCost
from .game_action_util import get_activated_ability


class InteractionState(Enum):
    NEUTRAL = auto()
    SELECT_TARGET = auto()
    SELECT_ATTACKER_TO_BLOCK = auto()
    ORDER_BLOCKERS = auto()
    PAY_MANA = auto()
    SELECT_CHARM_MODE = auto()
    SELECT_DIG_CARD = auto()
    SELECT_SURVEIL_CARD = auto()


class SequentialForge2PEnv(gym.Env):
    """
    A slot-based environment wrapper for Forge2P.
    
    Action Space (Discrete 54):
    0-9:   Hand Slots (Play/Cast/Discard)
    10-29: My Battlefield Slots (Activate/Attack/Block/Tap for Mana)
    30-49: Opponent Battlefield Slots (Target/Select Attacker to Block)
    50:    Opponent Player (Target)
    51:    Self Player (Target)
    52:    Confirm/Submit (Declare Attackers/Blockers)
    53:    Pass Priority
    """

    metadata = {"render_modes": ["ansi"]}

    # Slot Configuration
    HAND_SIZE = 10
    BOARD_SIZE = 20
    OPP_BOARD_SIZE = 20
    
    # Offsets
    OFFSET_HAND = 0
    OFFSET_MY_BOARD = 10
    OFFSET_OPP_BOARD = 30
    OFFSET_OPP_PLAYER = 50
    OFFSET_SELF_PLAYER = 51
    OFFSET_CONFIRM = 52
    OFFSET_PASS = 53
    
    TOTAL_ACTIONS = 54

    def __init__(self, game: Game, manual_mana_tapping: bool = False, debug_mode: bool = False, monotonic_attacker_selection: bool = False, forbid_selection_cancellation: bool = False, decision_point_mode: bool = False, main_only_instants: bool = False) -> None:
        if gym is None:
            raise ImportError("gymnasium is required")

        super().__init__()
        self.game = game
        self.manual_mana_tapping = manual_mana_tapping
        self.debug_mode = debug_mode
        self.monotonic_attacker_selection = monotonic_attacker_selection
        self.forbid_selection_cancellation = forbid_selection_cancellation
        # When True, auto-pass through NEUTRAL windows whose only legal action is PASS,
        # collapsing the ~770 forced-pass steps so the agent is only queried at real
        # decision points (incl. genuine cast-vs-pass when holding an instant). See
        # docs/INSTANT_TIMING_PLAN.md. Default off so the legacy mono-red mirror is
        # unaffected.
        self.decision_point_mode = decision_point_mode
        # MAIN_ONLY ablation arm (docs/INSTANT_TIMING_PLAN.md step 5): when True,
        # off-turn hand-cast slots for Instant-typed cards are suppressed in
        # _mask_neutral, degrading instants to sorcery speed. The treatment arm
        # (RESPONSE_WINDOWS) leaves this off so off-turn casting is permitted as
        # the engine allows. Both arms run on the same decision-point wrapper so
        # the credit-assignment horizon is identical; only WHEN instants may be
        # cast differs. Default off.
        self.main_only_instants = main_only_instants
        self.action_space = spaces.Discrete(self.TOTAL_ACTIONS)
        # Observation space will be defined by the encoder wrapper, 
        # but we provide a raw dict here.
        self.observation_space = spaces.Dict({})
        
        # Internal State Machine
        self._interaction_state = InteractionState.NEUTRAL
        self._pending_source: Optional[Union[Card, Tuple[Card, str]]] = None  # Card or (Card, ability_key)
        self._pending_target_selection: Optional[object] = None # Target for the pending spell/ability
        self._pending_attackers: Set[int] = set()  # Set of Card IDs
        self._pending_blocks: Dict[int, int] = {} # Blocker ID -> Attacker ID
        self._ordered_groups: Set[int] = set() # Attacker IDs that have been ordered
        
        self._valid_mask = np.zeros(self.TOTAL_ACTIONS, dtype=bool)

        # Dig/Surveil card selection state
        self._pending_dig: Optional[object] = None  # PendingDig from ability_engine
        self._pending_surveil: Optional[object] = None  # PendingSurveil from ability_engine
        # Set up interactive dig/surveil callbacks on game
        game._dig_callback = self._on_dig_callback
        game._surveil_callback = self._on_surveil_callback

        # Phase tracking
        self._last_phase = None
        self._blocks_declared = False
        self._attackers_declared = False

    def reset(self, *, seed: int | None = None, options: Dict | None = None):
        super().reset(seed=seed)
        if options and "manual_mana_tapping" in options:
            self.manual_mana_tapping = options["manual_mana_tapping"]

        if not self.game._started:
            self.game.start()
            
        self._reset_interaction_state()
        self._pending_attackers.clear()
        self._pending_blocks.clear()
        self._ordered_groups.clear()
        self._update_mask()

        return self._observation(), self._build_info()

    def step(self, action: int):
        reward = 0.0
        terminated = False
        truncated = False
        
        # Validate action against mask
        if not self._valid_mask[action]:
            # In a real training loop with MaskablePPO, this shouldn't happen.
            # For safety, we can treat it as a no-op or raise error.
            # We'll raise error to be strict during dev.
            raise ValueError(f"Illegal action {action} selected in state {self._interaction_state}")

        # Execute Logic based on State
        if self._interaction_state == InteractionState.NEUTRAL:
            self._handle_neutral_step(action)
        elif self._interaction_state == InteractionState.SELECT_TARGET:
            self._handle_target_step(action)
        elif self._interaction_state == InteractionState.SELECT_ATTACKER_TO_BLOCK:
            self._handle_block_step(action)
        elif self._interaction_state == InteractionState.ORDER_BLOCKERS:
            self._handle_ordering_step(action)
        elif self._interaction_state == InteractionState.PAY_MANA:
            self._handle_pay_mana_step(action)
        elif self._interaction_state == InteractionState.SELECT_CHARM_MODE:
            self._handle_charm_mode_step(action)
        elif self._interaction_state == InteractionState.SELECT_DIG_CARD:
            self._handle_dig_step(action)
        elif self._interaction_state == InteractionState.SELECT_SURVEIL_CARD:
            self._handle_surveil_step(action)

        # Update Mask for next step. This also auto-resolves pending combat-damage
        # assignment and triggers, which can END the game (e.g. lethal combat damage).
        # The winner MUST therefore be checked AFTER this, not before — otherwise a game
        # that ends during damage resolution returns terminated=False with an empty mask,
        # and the next step() validates against it and raises "Illegal action".
        self._update_mask()

        # Check Game Over (after _update_mask, which may have just ended the game).
        if self.game.winner is not None:
            terminated = True
            reward = 1.0 if self.game.winner == self.game.active_player.player_id else -1.0

        return self._observation(), reward, terminated, truncated, self._build_info()

    def _observation(self) -> dict:
        """game.serialize() augmented with the pending-action context the encoder needs.

        During SELECT_TARGET the policy is choosing a target FOR a specific spell, but
        nothing in the raw serialization says which spell — so the agent learns a
        spell-independent targeting habit (e.g. "always target my own creature", learned
        from Combat Trick) and mis-applies it (e.g. self-burns Lightning Bolt). We surface
        the pending source's identity + the interaction state so the encoder can condition
        target scoring on what the spell actually does. See features/sequential_encoder.py.
        """
        obs = self.game.serialize()
        pending = self._pending_source
        card = None
        if isinstance(pending, Card):
            card = pending
        elif isinstance(pending, tuple) and pending and isinstance(pending[0], Card):
            card = pending[0]
        obs["pending_action"] = {
            "interaction_state": self._interaction_state.name,
            "card_id": card.card_id if card is not None else None,
        }
        # Stack-top: the spell on top of the stack awaiting a response (what's being done TO
        # the agent), with its target — so the encoder can surface "opponent damage spell aimed
        # at my creature" and the policy can learn to respond (e.g. pump to survive a Bolt). The
        # card data is embedded (not just an id) so it re-encodes identically under BPTT replay.
        obs["stack_top"] = None
        top_card = self.game.stack.top_card()
        if top_card is not None:
            tgt = self.game.action._pending_targets.get(top_card.card_id)
            target_card_id = getattr(tgt, "card_id", None)
            target_player_id = None
            if target_card_id is None and tgt is not None:
                target_player_id = getattr(tgt, "player_id", None)
            obs["stack_top"] = {
                "card": top_card.export_public_view(),
                "controller_id": top_card.controller_id,
                "target_card_id": target_card_id,
                "target_player_id": target_player_id,
            }
        return obs

    def _reset_interaction_state(self):
        self._interaction_state = InteractionState.NEUTRAL
        self._pending_source = None
        self._pending_target_selection = None
        self._pending_ordering = []
        # Do NOT clear pending attackers/blocks here, as we might be in the middle of declaring them.
        # They are cleared on Confirm or Reset.

    def _handle_neutral_step(self, action: int):
        # 1. Pass
        if action == self.OFFSET_PASS:
            # Check for Ordering Interception
            # Choosing the damage-assignment order is a mandatory turn-based action for the
            # attacker once blocks are locked (MTG 509.2). Under faithful priority the active
            # player passes FIRST in the post-block round, so trigger ordering whenever the
            # active player passes with an unordered multi-blocker group (not only on the
            # round's final pass).
            if (self.game.phase_handler.current_phase == PhaseType.DECLARE_BLOCKERS and
                self.game.priority_player.player_id == self.game.active_player.player_id and
                len(self.game.stack) == 0):
                
                # Check if any attacker has multiple blockers and needs ordering
                for group in self.game.combat.groups():
                    valid_blockers = [b for b in group.blockers if b.zone and b.zone.zone_type == ZoneType.BATTLEFIELD]
                    if len(valid_blockers) > 1 and group.attacker.card_id not in self._ordered_groups:
                        # Enter Ordering Mode
                        self._pending_source = group.attacker
                        self._pending_ordering = []
                        self._interaction_state = InteractionState.ORDER_BLOCKERS
                        return # Do NOT pass priority yet.

            # Clear pending selections if we pass without confirming
            # (Note: PASS should be masked if pending selections exist, but we clear for safety)
            phase = self.game.phase_handler.current_phase
            if phase == PhaseType.DECLARE_ATTACKERS:
                self._pending_attackers.clear()
            elif phase == PhaseType.DECLARE_BLOCKERS:
                self._pending_blocks.clear()

            self.game.pass_priority()
            return

        # 2. Confirm (Attack/Block)
        if action == self.OFFSET_CONFIRM:
            phase = self.game.phase_handler.current_phase
            if phase == PhaseType.DECLARE_ATTACKERS:
                self.game.declare_attackers(self._pending_attackers)
                self._pending_attackers.clear()
                self._attackers_declared = True
                # Declaring attackers is a turn-based action, NOT a priority pass: the active
                # player then receives priority (MTG 508.2 / 117.3c), opening the post-attack
                # priority round (active, then defender) before blockers are declared.
                self.game._register_action(self.game.active_player.player_id)
            elif phase == PhaseType.DECLARE_BLOCKERS:
                # Convert Blocker->Attacker to Attacker->[Blockers]
                assignments: Dict[int, List[int]] = {}
                for blocker_id, attacker_id in self._pending_blocks.items():
                    if attacker_id not in assignments:
                        assignments[attacker_id] = []
                    assignments[attacker_id].append(blocker_id)
                self.game.declare_blocks(assignments)
                self._pending_blocks.clear()
                self._blocks_declared = True
                # Declaring blocks is a turn-based action, NOT a priority pass: after blocks
                # the ACTIVE player receives priority first (MTG 509.3 / 117.3c), opening the
                # post-block priority round where EITHER player may cast with the blocks known
                # — the combat-trick blow-out window. Combat damage waits until both pass.
                self.game._register_action(self.game.active_player.player_id)
            return

        # 3. Hand Interaction (Play Land / Cast Spell)
        if self.OFFSET_HAND <= action < self.OFFSET_HAND + self.HAND_SIZE:
            slot_idx = action - self.OFFSET_HAND
            card = self._get_hand_card(slot_idx)
            if not card:
                return # Should be masked out
                
            if self.game.phase_handler.current_phase == PhaseType.CLEANUP:
                # Discard
                if self.game.priority_player.player_id == self.game.active_player.player_id:
                    self.game.action.discard_card(card, self.game.priority_player)
                return

            if card.is_land():
                self.game.action.play_land(card, self.game.priority_player)
            else:
                # Cast Spell
                if card.target_types:
                    self._pending_source = card
                    self._interaction_state = InteractionState.SELECT_TARGET
                else:
                    # Check Manual Mana
                    if self._check_manual_mana(card):
                        return
                    # Cast immediately
                    self.game.action.cast_spell(card, self.game.priority_player, None)
            return

        # 4. Battlefield Interaction (Activate / Attack / Block)
        if self.OFFSET_MY_BOARD <= action < self.OFFSET_MY_BOARD + self.BOARD_SIZE:
            slot_idx = action - self.OFFSET_MY_BOARD
            card = self._get_my_board_card(slot_idx)
            if not card:
                return

            phase = self.game.phase_handler.current_phase
            
            # Attack Declaration
            if phase == PhaseType.DECLARE_ATTACKERS:
                if card.card_id in self._pending_attackers:
                    if not self.monotonic_attacker_selection:
                        self._pending_attackers.remove(card.card_id)
                else:
                    self._pending_attackers.add(card.card_id)
                return

            # Block Declaration
            if phase == PhaseType.DECLARE_BLOCKERS:
                # If Active Player (Attacker) has priority, they might be ordering blockers
                if self.game.priority_player.player_id == self.game.active_player.player_id:
                    # Check if this card is an attacker with multiple blockers
                    # If so, enter ordering mode
                    # We need to find the combat group for this attacker
                    for group in self.game.combat.groups():
                        if group.attacker.card_id == card.card_id:
                            if len(group.blockers) > 1:
                                self._pending_source = card # Store attacker being ordered
                                self._pending_ordering = []
                                self._interaction_state = InteractionState.ORDER_BLOCKERS
                            break
                    return

                # Start blocking assignment (Defender)
                self._pending_source = card # Using pending_source to store the blocker temporarily
                self._interaction_state = InteractionState.SELECT_ATTACKER_TO_BLOCK
                return

            # Activate Ability (Main Phase / Instant Speed)
            # Simplified: Assume first ability for now or check if ability exists
            # In a full implementation, we might need sub-menus for multiple abilities.
            # For this env, we'll assume 1 relevant activated ability or auto-select.
            from .game import activated_abilities_for_card
            abilities = activated_abilities_for_card(card)
            if abilities:
                ability = abilities[0] # Pick first
                if ability.target_type:
                    self._pending_source = (card, ability.key)
                    self._interaction_state = InteractionState.SELECT_TARGET
                else:
                    # Check Manual Mana
                    if self._check_manual_mana((card, ability.key)):
                        return
                    self.game.action.activate_ability(card, ability.key, self.game.priority_player, None)
            return

    def _handle_target_step(self, action: int):
        target = self._resolve_target(action)
        if not target:
            # Cancel? For now, assume mask prevents invalid selection.
            return

        # Check Manual Mana
        if self._check_manual_mana(self._pending_source, target):
            return

        if isinstance(self._pending_source, Card):
            # Casting Spell
            self.game.action.cast_spell(self._pending_source, self.game.priority_player, target)
        elif isinstance(self._pending_source, tuple):
            # Activating Ability
            card, ability_key = self._pending_source
            self.game.action.activate_ability(card, ability_key, self.game.priority_player, target)
            
        self._reset_interaction_state()

    def _handle_block_step(self, action: int):
        if action == self.OFFSET_PASS:
            self._reset_interaction_state()
            return

        # We are selecting an attacker to block with the previously selected blocker
        blocker = self._pending_source
        if not isinstance(blocker, Card):
            self._reset_interaction_state()
            return
            
        attacker = self._resolve_target(action) # Re-use resolve target to get the card
        if isinstance(attacker, Card):
            self._pending_blocks[blocker.card_id] = attacker.card_id
            
        self._reset_interaction_state()

    def _handle_ordering_step(self, action: int):
        # We are selecting the next blocker in the damage assignment order
        blocker = self._resolve_target(action)
        if not isinstance(blocker, Card):
            return # Should be masked
            
        self._pending_ordering.append(blocker.card_id)
        
        # Check if we are done ordering for this attacker
        attacker = self._pending_source
        group = None
        for g in self.game.combat.groups():
            if g.attacker.card_id == attacker.card_id:
                group = g
                break
                
        if group and len(self._pending_ordering) == len(group.blockers):
            # Done ordering
            group.damage_assignment_order = list(self._pending_ordering)
            self._ordered_groups.add(attacker.card_id)
            self._reset_interaction_state()

    def _handle_pay_mana_step(self, action: int):
        # We are selecting a mana source to tap
        source = self._resolve_target(action)
        if not isinstance(source, Card):
            return # Should be masked
            
        # Tap for mana
        if source.produces_mana() and not source.tapped:
            self.game.action.tap_for_mana(source, self.game.priority_player)
            
        # Check if we can pay now
        # Re-check cost
        cost_str = None
        if isinstance(self._pending_source, Card):
            cost_str = self._pending_source.mana_cost
        elif isinstance(self._pending_source, tuple):
            card, key = self._pending_source
            template = get_activated_ability(card, key)
            if template:
                cost_str = template.mana_cost
                
        if cost_str:
            cost = ManaCost.parse(cost_str)
            if self.game.priority_player.mana_pool.can_pay(cost):
                # Can pay! Proceed with action.
                target = self._pending_target_selection
                if isinstance(self._pending_source, Card):
                    self.game.action.cast_spell(self._pending_source, self.game.priority_player, target)
                elif isinstance(self._pending_source, tuple):
                    card, key = self._pending_source
                    self.game.action.activate_ability(card, key, self.game.priority_player, target)
                
                self._reset_interaction_state()
                return
        
        # If still not enough, stay in PAY_MANA
        pass

    def _handle_charm_mode_step(self, action: int):
        """Handle mode selection for a pending Charm spell."""
        pending = getattr(self.game, "_pending_charm", None)
        if not pending:
            self._reset_interaction_state()
            return

        mode_idx = action - self.OFFSET_HAND  # hand slot 0 = mode 1
        modes = pending["modes"]
        if mode_idx < 0 or mode_idx >= len(modes):
            return

        svar_name = modes[mode_idx]
        svars = pending["svars"]
        svar_value = svars.get(svar_name, "")

        if svar_value:
            from .card_script.ability_engine import build_default_engine
            engine = build_default_engine()
            engine.resolve_svar(
                svar_value,
                self.game,
                pending["controller"],
                pending["card"],
                pending["target"],
            )

        # Track chosen mode
        pending["chosen_modes"].append(mode_idx)
        pending["remaining_picks"] -= 1

        if pending["remaining_picks"] <= 0:
            # All modes picked — clear pending charm
            self.game._pending_charm = None
            self._reset_interaction_state()
        # Otherwise stay in SELECT_CHARM_MODE for next pick (mask updates in _update_mask)

    def _on_dig_callback(self, pending_dig: object) -> None:
        """Called by the Dig handler when interactive mode is active."""
        self._pending_dig = pending_dig
        self._interaction_state = InteractionState.SELECT_DIG_CARD

    def _handle_dig_step(self, action: int) -> None:
        """Handle card selection during Dig."""
        from .card_script.ability_engine import _finalize_dig

        if self._pending_dig is None:
            self._reset_interaction_state()
            return

        pending = self._pending_dig

        # Confirm = done picking (when player has picked at least something or no valid picks left)
        if action == self.OFFSET_CONFIRM:
            _finalize_dig(
                pending.controller,
                pending.revealed,
                pending.picked,
                pending.dest_zone_str,
                pending.rest_zone_str,
            )
            self._pending_dig = None
            self._reset_interaction_state()
            return

        # Hand slot selected — pick that revealed card
        if self.OFFSET_HAND <= action < self.OFFSET_HAND + self.HAND_SIZE:
            slot_idx = action - self.OFFSET_HAND
            if slot_idx < len(pending.revealed):
                card = pending.revealed[slot_idx]
                if card in pending.valid_picks and card not in pending.picked:
                    pending.picked.append(card)

                    # If we've picked enough, auto-finalize
                    if len(pending.picked) >= pending.change_num:
                        _finalize_dig(
                            pending.controller,
                            pending.revealed,
                            pending.picked,
                            pending.dest_zone_str,
                            pending.rest_zone_str,
                        )
                        self._pending_dig = None
                        self._reset_interaction_state()

    def _on_surveil_callback(self, pending_surveil: object) -> None:
        """Called by the Surveil handler when interactive mode is active."""
        self._pending_surveil = pending_surveil
        self._interaction_state = InteractionState.SELECT_SURVEIL_CARD

    def _handle_surveil_step(self, action: int) -> None:
        """Handle card selection during Surveil.

        Select a card = send to graveyard. Confirm = done (rest stay on top).
        """
        from .card_script.ability_engine import _finalize_surveil

        if self._pending_surveil is None:
            self._reset_interaction_state()
            return

        pending = self._pending_surveil

        # Confirm = done picking cards to mill
        if action == self.OFFSET_CONFIRM:
            _finalize_surveil(
                pending.controller,
                pending.revealed,
                pending.to_graveyard,
            )
            self._pending_surveil = None
            self._reset_interaction_state()
            return

        # Hand slot selected — mark that card for graveyard
        if self.OFFSET_HAND <= action < self.OFFSET_HAND + self.HAND_SIZE:
            slot_idx = action - self.OFFSET_HAND
            if slot_idx < len(pending.revealed):
                card = pending.revealed[slot_idx]
                if card not in pending.to_graveyard:
                    pending.to_graveyard.append(card)

                    # If all cards have been selected for graveyard, auto-finalize
                    if len(pending.to_graveyard) >= len(pending.revealed):
                        _finalize_surveil(
                            pending.controller,
                            pending.revealed,
                            pending.to_graveyard,
                        )
                        self._pending_surveil = None
                        self._reset_interaction_state()

    def _check_manual_mana(self, source: Union[Card, Tuple[Card, str]], target: Optional[object] = None) -> bool:
        if not self.manual_mana_tapping:
            return False
            
        cost_str = None
        if isinstance(source, Card):
            cost_str = source.mana_cost
        elif isinstance(source, tuple):
            card, key = source
            template = get_activated_ability(card, key)
            if template:
                cost_str = template.mana_cost
        
        if not cost_str:
            return False
            
        cost = ManaCost.parse(cost_str)
        if self.game.priority_player.mana_pool.can_pay(cost):
            return False
            
        # Need to pay manually
        self._pending_source = source
        self._pending_target_selection = target
        self._interaction_state = InteractionState.PAY_MANA
        return True

    # --- Helpers ---

    def _get_hand_card(self, idx: int) -> Optional[Card]:
        hand = self.game.priority_player.zone(ZoneType.HAND)
        if 0 <= idx < len(hand.cards):
            return hand.cards[idx]
        return None

    def _get_my_board_card(self, idx: int) -> Optional[Card]:
        # We need a stable sort for slots to be meaningful
        board = self.game.priority_player.zone(ZoneType.BATTLEFIELD)
        sorted_board = sorted(board, key=lambda c: c.card_id)
        if 0 <= idx < len(sorted_board):
            return sorted_board[idx]
        return None

    def _get_opp_board_card(self, idx: int) -> Optional[Card]:
        opp = self.game.opponents(self.game.priority_player.player_id)[0]
        board = opp.zone(ZoneType.BATTLEFIELD)
        sorted_board = sorted(board, key=lambda c: c.card_id)
        if 0 <= idx < len(sorted_board):
            return sorted_board[idx]
        return None

    def _resolve_target(self, action: int) -> Union[Card, Player, None]:
        if action == self.OFFSET_OPP_PLAYER:
            return self.game.opponents(self.game.priority_player.player_id)[0]
        if action == self.OFFSET_SELF_PLAYER:
            return self.game.priority_player
        
        if self.OFFSET_MY_BOARD <= action < self.OFFSET_MY_BOARD + self.BOARD_SIZE:
            return self._get_my_board_card(action - self.OFFSET_MY_BOARD)
            
        if self.OFFSET_OPP_BOARD <= action < self.OFFSET_OPP_BOARD + self.OPP_BOARD_SIZE:
            return self._get_opp_board_card(action - self.OFFSET_OPP_BOARD)
            
        return None

    def _build_info(self) -> dict:
        return {
            "action_mask": self._valid_mask,
            "interaction_state": self._interaction_state.name
        }

    def _compute_mask(self):
        """Build self._valid_mask for the current game/interaction state (one pass)."""
        self._valid_mask = np.zeros(self.TOTAL_ACTIONS, dtype=bool)

        # Phase Tracking
        current_phase = self.game.phase_handler.current_phase
        if current_phase != self._last_phase:
            self._last_phase = current_phase
            self._blocks_declared = False
            self._attackers_declared = False
            self._pending_attackers.clear()
            self._pending_blocks.clear()
            self._ordered_groups.clear()

        # Auto-resolve trigger ordering (RL uses default order)
        while self.game._trigger_ordering_pending:
            self.game.select_trigger_order(0)

        # Auto-resolve manual damage assignment (RL uses auto-assignment)
        if getattr(self.game, "_damage_assignment_pending", False):
            self._auto_resolve_damage_assignment()

        # If game over, no actions
        if self.game.winner is not None:
            if self.debug_mode:
                print("Game Over in _update_mask")
            return

        # Check for pending charm before any other state
        pending = getattr(self.game, "_pending_charm", None)
        if pending and pending.get("remaining_picks", 0) > 0:
            self._interaction_state = InteractionState.SELECT_CHARM_MODE

        if self._interaction_state == InteractionState.NEUTRAL:
            self._mask_neutral()
        elif self._interaction_state == InteractionState.SELECT_TARGET:
            self._mask_targets()
        elif self._interaction_state == InteractionState.SELECT_ATTACKER_TO_BLOCK:
            self._mask_block_targets()
        elif self._interaction_state == InteractionState.ORDER_BLOCKERS:
            self._mask_ordering_targets()
        elif self._interaction_state == InteractionState.PAY_MANA:
            self._mask_pay_mana_targets()
        elif self._interaction_state == InteractionState.SELECT_CHARM_MODE:
            self._mask_charm_modes()
        elif self._interaction_state == InteractionState.SELECT_DIG_CARD:
            self._mask_dig_targets()
        elif self._interaction_state == InteractionState.SELECT_SURVEIL_CARD:
            self._mask_surveil_targets()

    def _update_mask(self):
        self._compute_mask()

        # Decision-point gate: collapse NEUTRAL windows whose ONLY legal action is PASS
        # (the ~770 forced passes) by auto-passing until a real decision exists — a
        # non-Pass option (incl. a genuine cast-vs-pass when holding an instant), a
        # multi-step interaction, or game end. Bounded to avoid any pathological loop.
        # See docs/INSTANT_TIMING_PLAN.md. Off by default (legacy env unaffected).
        if self.decision_point_mode:
            for _ in range(64):
                if self.game.winner is not None or self._interaction_state != InteractionState.NEUTRAL:
                    break
                legal = np.nonzero(self._valid_mask)[0]
                if legal.size != 1 or legal[0] != self.OFFSET_PASS:
                    break  # a real decision (or empty mask -> backstop below)
                self.game.pass_priority()
                self._compute_mask()

        # Backstop: a non-terminal priority holder must always have a legal action. The
        # known cause of an empty mask (game ending during damage resolution) is handled
        # by checking the winner after _update_mask in step(); this guards any other path
        # by clearing stale selections and allowing Pass — you can always pass priority.
        # A selection sub-state (SELECT_ATTACKER_TO_BLOCK, etc.) can also legitimately have
        # no valid choice; rather than hand the policy an empty mask (which forces it to
        # sample an illegal action), abandon the half-made selection and fall back to
        # NEUTRAL, where Pass is always available.
        if self.game.winner is None and not self._valid_mask.any():
            if self._interaction_state != InteractionState.NEUTRAL:
                self._interaction_state = InteractionState.NEUTRAL
                self._pending_source = None
                self._compute_mask()
            if not self._valid_mask.any():
                self._pending_attackers.clear()
                self._pending_blocks.clear()
                self._valid_mask[self.OFFSET_PASS] = True

    def _auto_resolve_damage_assignment(self):
        """Auto-resolve all pending damage assignments using default logic.

        For RL training, the default auto-assignment (lethal damage in blocker
        order, trample excess to player) is used instead of prompting the agent.
        Uses the established damage_assignment_order from blocker ordering.
        """
        while self.game._damage_assignment_pending and self.game._damage_assignment_queue:
            att_id = self.game._damage_assignment_queue[0]
            group = self.game.combat._attackers.get(att_id)
            if group is None:
                self.game._damage_assignment_queue.pop(0)
                continue
            attacker = group.attacker
            power = attacker.effective_power
            has_trample = attacker.has_keyword("TRAMPLE")
            # Use the resolved blocker order (respects ordering from ORDER_BLOCKERS)
            ordered_blockers = self.game.combat._resolve_blocker_order(group)
            assignments: Dict[int, int] = {}
            remaining = power
            for blocker in ordered_blockers:
                lethal = self.game.combat._lethal_for_blocker(attacker, blocker)
                assign = min(remaining, lethal)
                assignments[blocker.card_id] = assign
                remaining -= assign
            if has_trample and remaining > 0:
                assignments[-1] = remaining
            elif remaining > 0 and ordered_blockers:
                # Assign leftover to last blocker in order (no trample)
                last = ordered_blockers[-1]
                assignments[last.card_id] = assignments.get(last.card_id, 0) + remaining
            self.game.assign_damage(att_id, assignments)

    def _mask_pay_mana_targets(self):
        # Mask all untapped mana sources on my board
        board = sorted(self.game.priority_player.zone(ZoneType.BATTLEFIELD), key=lambda c: c.card_id)
        for i, card in enumerate(board):
            if i >= self.BOARD_SIZE: break
            
            if card.produces_mana() and not card.tapped:
                self._valid_mask[self.OFFSET_MY_BOARD + i] = True

    def _mask_charm_modes(self):
        """Mask only hand slots corresponding to available charm modes."""
        pending = getattr(self.game, "_pending_charm", None)
        if not pending:
            return
        modes = pending["modes"]
        chosen = pending.get("chosen_modes", [])
        for i in range(len(modes)):
            if i not in chosen:
                self._valid_mask[self.OFFSET_HAND + i] = True

    def _mask_dig_targets(self):
        """Mask for SELECT_DIG_CARD: revealed cards mapped to hand slots 0-9."""
        if self._pending_dig is None:
            return

        pending = self._pending_dig
        for i, card in enumerate(pending.revealed):
            if i >= self.HAND_SIZE:
                break
            # Only valid picks that haven't been picked yet
            if card in pending.valid_picks and card not in pending.picked:
                self._valid_mask[self.OFFSET_HAND + i] = True

        # Allow confirm if player has picked at least one, or no valid picks remain
        remaining_valid = [c for c in pending.valid_picks if c not in pending.picked]
        if pending.picked or not remaining_valid:
            self._valid_mask[self.OFFSET_CONFIRM] = True

    def _mask_surveil_targets(self):
        """Mask for SELECT_SURVEIL_CARD: all revealed cards + confirm."""
        if self._pending_surveil is None:
            return

        pending = self._pending_surveil
        for i, card in enumerate(pending.revealed):
            if i >= self.HAND_SIZE:
                break
            # Cards not yet selected for graveyard are selectable
            if card not in pending.to_graveyard:
                self._valid_mask[self.OFFSET_HAND + i] = True

        # Confirm is always available (player can keep all on top)
        self._valid_mask[self.OFFSET_CONFIRM] = True

    def _mask_ordering_targets(self):
        # We are ordering blockers for a specific attacker (self._pending_source)
        # Valid targets are blockers assigned to this attacker that are NOT yet in _pending_ordering
        attacker = self._pending_source
        if not isinstance(attacker, Card):
            return
            
        # Find the combat group
        group = None
        for g in self.game.combat.groups():
            if g.attacker.card_id == attacker.card_id:
                group = g
                break
        
        if not group:
            return
            
        # Blockers are on Opponent's Board (relative to Active Player)
        # So we mask OPP_BOARD slots
        opp = self.game.opponents(self.game.priority_player.player_id)[0]
        board = sorted(opp.zone(ZoneType.BATTLEFIELD), key=lambda c: c.card_id)
        
        for i, card in enumerate(board):
            if i >= self.OPP_BOARD_SIZE: break
            
            # Check if this card is blocking our attacker
            # The combat group contains the attacker card
            is_blocking = False
            for blocker in group.blockers:
                if blocker.card_id == card.card_id:
                    is_blocking = True
                    break
            
            if is_blocking and card.card_id not in self._pending_ordering:
                self._valid_mask[self.OFFSET_OPP_BOARD + i] = True

    def _mask_neutral(self):
        phase = self.game.phase_handler.current_phase
        player = self.game.priority_player
        
        # Pass Priority Logic
        # Mask Pass if we have pending selections that must be confirmed or cancelled
        can_pass = True
        if phase == PhaseType.DECLARE_ATTACKERS and self._pending_attackers:
            can_pass = False
        elif phase == PhaseType.DECLARE_BLOCKERS and self._pending_blocks:
            can_pass = False
            
        if can_pass:
            self._valid_mask[self.OFFSET_PASS] = True

        # Hand Actions
        hand = player.zone(ZoneType.HAND)
        for i, card in enumerate(hand):
            if i >= self.HAND_SIZE: break
            
            if phase == PhaseType.CLEANUP:
                if len(hand) > self.game.rules.max_hand_size and player.player_id == self.game.active_player.player_id:
                    self._valid_mask[self.OFFSET_HAND + i] = True
            elif self.game._can_cast_card(card, player, phase):
                # MAIN_ONLY ablation arm: suppress off-turn instant casts so instants
                # degrade to sorcery speed (the control that CANNOT time interaction).
                # See docs/INSTANT_TIMING_PLAN.md step 5.
                off_turn = player.player_id != self.game.active_player.player_id
                if self.main_only_instants and off_turn and card.is_type("INSTANT"):
                    continue
                # A spell that requires a target may only be cast if a legal target exists
                # (MTG rule 601.2c). Without this, casting a creature-only spell (Murder /
                # Combat Trick) with no creatures in play enters SELECT_TARGET with an empty
                # mask and the episode dead-ends. Untargeted spells are always offered.
                if not card.target_types or self.game.valid_targets(card):
                    self._valid_mask[self.OFFSET_HAND + i] = True
            else:
                if self.debug_mode:
                    print(f"DEBUG: Cannot cast {card.name}. Phase: {phase}. Mana: {player.mana_pool.as_dict()}. Cost: {card.mana_cost}")
                pass
            
            if card.is_land() and phase in {PhaseType.MAIN_PRECOMBAT, PhaseType.MAIN_POSTCOMBAT}:
                 if self.game._land_plays_remaining > 0 and player.player_id == self.game.active_player.player_id:
                     self._valid_mask[self.OFFSET_HAND + i] = True

        # Enable Confirm for Combat Phases
        if phase == PhaseType.DECLARE_ATTACKERS and player.player_id == self.game.active_player.player_id:
             if not self._attackers_declared:
                 self._valid_mask[self.OFFSET_CONFIRM] = True
        elif phase == PhaseType.DECLARE_BLOCKERS and player.player_id != self.game.active_player.player_id:
             if not self._blocks_declared:
                 self._valid_mask[self.OFFSET_CONFIRM] = True

        # Battlefield Actions
        board = sorted(player.zone(ZoneType.BATTLEFIELD), key=lambda c: c.card_id)
        for i, card in enumerate(board):
            if i >= self.BOARD_SIZE: break
            
            if phase == PhaseType.DECLARE_ATTACKERS and player.player_id == self.game.active_player.player_id:
                if not self._attackers_declared and card.can_attack():
                    if not self.monotonic_attacker_selection or card.card_id not in self._pending_attackers:
                        self._valid_mask[self.OFFSET_MY_BOARD + i] = True
            
            elif phase == PhaseType.DECLARE_BLOCKERS and player.player_id != self.game.active_player.player_id:
                # Only allow blocking if there are attackers AND blocks not yet declared
                has_attackers = len(self.game.combat.groups()) > 0
                if has_attackers and not self._blocks_declared:
                    if card.can_block() and card.card_id not in self._pending_blocks:
                        self._valid_mask[self.OFFSET_MY_BOARD + i] = True

            else:
                # Activated Abilities
                from .game import activated_abilities_for_card, activated_ability_available, ActivatedAbilityContext
                context = ActivatedAbilityContext(game=self.game, source=card, controller=player)
                abilities = activated_abilities_for_card(card)
                # Check if any ability is usable
                for ability in abilities:
                    if activated_ability_available(context, ability):
                        self._valid_mask[self.OFFSET_MY_BOARD + i] = True
                        break

    def _mask_targets(self):
        # Pending source is set. We need to check what targets are valid for it.
        source = self._pending_source
        if isinstance(source, tuple):
            card, _ = source
        else:
            card = source
            
        # Use game.valid_targets logic but map to slots
        # This is a bit expensive, we might want to optimize later.
        valid_targets = self.game.valid_targets(card)
        
        for target in valid_targets:
            if isinstance(target, Player):
                if target.player_id == self.game.priority_player.player_id:
                    self._valid_mask[self.OFFSET_SELF_PLAYER] = True
                else:
                    self._valid_mask[self.OFFSET_OPP_PLAYER] = True
            elif isinstance(target, Card):
                # Find which slot this card is in
                # Check My Board
                my_board = sorted(self.game.priority_player.zone(ZoneType.BATTLEFIELD), key=lambda c: c.card_id)
                try:
                    idx = my_board.index(target)
                    if idx < self.BOARD_SIZE:
                        self._valid_mask[self.OFFSET_MY_BOARD + idx] = True
                except ValueError:
                    pass
                
                # Check Opp Board
                opp = self.game.opponents(self.game.priority_player.player_id)[0]
                opp_board = sorted(opp.zone(ZoneType.BATTLEFIELD), key=lambda c: c.card_id)
                try:
                    idx = opp_board.index(target)
                    if idx < self.OPP_BOARD_SIZE:
                        self._valid_mask[self.OFFSET_OPP_BOARD + idx] = True
                except ValueError:
                    pass

    def _mask_block_targets(self):
        # We need to select an attacker to block.
        # Attackers are in Opponent's Battlefield (usually, or in Combat state)
        # In Forge2P, attackers are marked in Combat object.
        
        # Allow Cancel (Pass)
        if not self.forbid_selection_cancellation:
            self._valid_mask[self.OFFSET_PASS] = True
        
        # We iterate opponent's board, check if they are attacking.
        opp = self.game.opponents(self.game.priority_player.player_id)[0]
        opp_board = sorted(opp.zone(ZoneType.BATTLEFIELD), key=lambda c: c.card_id)
        
        for i, card in enumerate(opp_board):
            if i >= self.OPP_BOARD_SIZE: break
            
            # Check if card is attacking
            # The combat group contains the attacker card
            is_attacking = False
            for group in self.game.combat.groups():
                if group.attacker.card_id == card.card_id:
                    is_attacking = True
                    break
            
            if is_attacking:
                self._valid_mask[self.OFFSET_OPP_BOARD + i] = True

        # Escape hatch: if no attacker is selectable (e.g. every attacker sorts past the
        # OPP_BOARD_SIZE slot limit on a wide board), the agent must still be able to back
        # out of the block selection — otherwise the mask is empty and the policy is forced
        # to sample an illegal action. Pass cancels the selection (see _handle_block_step).
        if not self._valid_mask[self.OFFSET_OPP_BOARD:self.OFFSET_OPP_BOARD + self.OPP_BOARD_SIZE].any():
            self._valid_mask[self.OFFSET_PASS] = True
