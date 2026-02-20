import random
from typing import Tuple, Sequence, Optional

import torch
from torch import Tensor

from forge2p.sequential_env import SequentialForge2PEnv, InteractionState
from forge2p.phase import PhaseType
from forge2p.zone import ZoneType
from forge2p.card import Card
from forge2p.player import Player

class ScriptedControlBot:
    """
    A scripted bot that plays a Control strategy.
    It prioritizes:
    1. Playing lands.
    2. Killing creatures with removal (saving it for threats).
    3. Blocking profitably (killing attacker or surviving).
    4. Attacking only when safe.
    """
    def __init__(self, env: SequentialForge2PEnv):
        self.env = env

    def initial_state(self, batch_size: int = 1, device: Optional[torch.device] = None) -> Tuple[Tensor, Tensor]:
        # Dummy state for compatibility with the training loop
        return torch.zeros(1), torch.zeros(1)

    def act(
        self,
        observation: dict,
        action_mask: Sequence[bool],
        game,
        state: Tuple[Tensor, Tensor],
        acting_player: int,
        epsilon: float = 0.0,
        deterministic: bool = False,
    ) -> Tuple[int, int, Tensor, Tensor, Tuple[Tensor, Tensor], Tensor]:
        
        # 1. Get Legal Actions
        legal_actions = [i for i, m in enumerate(action_mask) if m]
        if not legal_actions:
            # Should not happen if env is correct
            return 0, 0, torch.tensor(0.0), torch.tensor(0.0), state, torch.zeros(1)
            
        # 2. Determine Best Action
        action_idx = self._choose_action(legal_actions, game, acting_player)
        
        # 3. Return dummy values for the rest
        return (
            action_idx,
            action_idx,
            torch.tensor(0.0), # log_prob
            torch.tensor(0.0), # value
            state,
            torch.zeros(1) # obs_tensor
        )

    def _choose_action(self, legal_actions: list[int], game, player_id: int) -> int:
        env = self.env
        phase = game.phase_handler.current_phase
        state = env._interaction_state
        
        # --- Interaction States ---
        
        if state == InteractionState.SELECT_TARGET:
            return self._choose_target(legal_actions, game, player_id)
            
        if state == InteractionState.SELECT_ATTACKER_TO_BLOCK:
            return self._choose_attacker_to_block(legal_actions, game, player_id)
            
        if state == InteractionState.ORDER_BLOCKERS:
            # Just pick the first available blocker (default order)
            return legal_actions[0]

        # --- Neutral State (Main Logic) ---
        
        # Priority 1: Confirm (if we are done with a phase)
        if env.OFFSET_CONFIRM in legal_actions:
            if phase == PhaseType.DECLARE_ATTACKERS:
                # Attack with everything? 
                # For Control, maybe only attack if we have a clear board or evasion?
                # Let's be simple: Attack if we have creatures and opponent has none, or if we have lethal.
                # Otherwise, hold back to block.
                # Actually, let's just confirm. The attack declaration happens via clicking creatures.
                # If we haven't clicked any, this means "No Attacks".
                # If we have clicked some, this means "Confirm Attacks".
                return env.OFFSET_CONFIRM
            if phase == PhaseType.DECLARE_BLOCKERS:
                # If we have declared our blocks, confirm.
                return env.OFFSET_CONFIRM

        # Priority 2: Play Land
        # Check hand slots
        for action in legal_actions:
            if env.OFFSET_HAND <= action < env.OFFSET_HAND + env.HAND_SIZE:
                card = env._get_hand_card(action - env.OFFSET_HAND)
                if card and card.is_land():
                    return action

        # Priority 3: Cast Removal (Drill Shot / Shock) on Creature
        # If we cast it, we enter SELECT_TARGET.
        # We should only cast if there is a valid creature target.
        for action in legal_actions:
            if env.OFFSET_HAND <= action < env.OFFSET_HAND + env.HAND_SIZE:
                card = env._get_hand_card(action - env.OFFSET_HAND)
                if card and card.name in ["Drill Shot", "Shock"]:
                    # Check if opponent has creatures
                    opp = game.opponents(player_id)[0]
                    opp_creatures = [c for c in opp.zone(ZoneType.BATTLEFIELD) if c.is_creature()]
                    
                    # Smart Control Logic:
                    # 1. Always kill high-value threats (Power >= 4)
                    threats = [c for c in opp_creatures if c.power >= 4]
                    if threats:
                        return action
                        
                    # 2. If under pressure (Life <= 12), kill anything to survive
                    me = game.player(player_id)
                    if me.life <= 12 and opp_creatures:
                        return action
                        
                    # 3. If opponent is low, maybe cast face?
                    if opp.life <= 3:
                        return action
                        
                    # Otherwise, HOLD removal for better targets.

        # Priority 3.5: Cast Battlegrowth (Pump)
        # Only if we have a creature
        for action in legal_actions:
            if env.OFFSET_HAND <= action < env.OFFSET_HAND + env.HAND_SIZE:
                card = env._get_hand_card(action - env.OFFSET_HAND)
                if card and card.name == "Battlegrowth":
                    me = game.player(player_id)
                    my_creatures = [c for c in me.zone(ZoneType.BATTLEFIELD) if c.is_creature()]
                    if my_creatures:
                        return action

        # Priority 4: Cast Creatures (Main Phase)
        # Always cast creatures if possible to build board presence
        for action in legal_actions:
            if env.OFFSET_HAND <= action < env.OFFSET_HAND + env.HAND_SIZE:
                card = env._get_hand_card(action - env.OFFSET_HAND)
                if card and card.is_creature():
                    return action

        # Priority 5: Declare Blockers (Combat)
        if phase == PhaseType.DECLARE_BLOCKERS:
            # We are in NEUTRAL state, so we need to select a blocker (My Board)
            # Iterate through legal blockers and see if any have a good block.
            best_blocker_action = None
            best_block_score = -100
            
            for action in legal_actions:
                if env.OFFSET_MY_BOARD <= action < env.OFFSET_MY_BOARD + env.BOARD_SIZE:
                    blocker = env._get_my_board_card(action - env.OFFSET_MY_BOARD)
                    if blocker:
                        # Check potential blocks for this blocker
                        # We can't see exactly which attacker we *will* pick, but we can guess.
                        # This is a bit tricky because the action just selects the blocker.
                        # We should select a blocker IF there exists an attacker it can block profitably.
                        
                        # Find attackers
                        attackers = [g.attacker for g in game.combat.groups()]
                        can_kill_something = False
                        can_survive = False
                        
                        for attacker in attackers:
                            # Simple combat math
                            if blocker.power >= attacker.toughness:
                                can_kill_something = True
                            if blocker.toughness > attacker.power:
                                can_survive = True
                        
                        score = 0
                        if can_kill_something and can_survive: score = 10
                        elif can_kill_something: score = 5 # Trade
                        elif can_survive: score = 2 # Chump/Bounce (if 0 power) - actually if survive and not kill, it's a stall.
                        
                        if score > best_block_score:
                            best_block_score = score
                            best_blocker_action = action
            
            if best_blocker_action and best_block_score > 0:
                return best_blocker_action

        # Priority 6: Declare Attackers (Combat)
        if phase == PhaseType.DECLARE_ATTACKERS:
            # Select attackers.
            # Control bot: Attack if safe.
            # For now, let's just attack with everything that has power > 0 if opponent has no blockers.
            opp = game.opponents(player_id)[0]
            opp_blockers = [c for c in opp.zone(ZoneType.BATTLEFIELD) if c.is_creature() and not c.tapped]
            
            for action in legal_actions:
                if env.OFFSET_MY_BOARD <= action < env.OFFSET_MY_BOARD + env.BOARD_SIZE:
                    attacker = env._get_my_board_card(action - env.OFFSET_MY_BOARD)
                    if attacker and attacker.power > 0:
                        if not opp_blockers:
                            return action
                        # If they have blockers, maybe don't attack?
                        # Or attack if our toughness > their max power?
                        max_opp_power = max([c.power for c in opp_blockers]) if opp_blockers else 0
                        if attacker.toughness > max_opp_power:
                            return action

        # Priority 7: Pass Priority
        if env.OFFSET_PASS in legal_actions:
            return env.OFFSET_PASS
            
        # Fallback: Random legal action
        return random.choice(legal_actions)

    def _choose_target(self, legal_actions: list[int], game, player_id: int) -> int:
        env = self.env
        source = env._pending_source
        if isinstance(source, tuple): source = source[0]
        
        # If Drill Shot or Shock
        if source.name in ["Drill Shot", "Shock"]:
            # Target best creature
            best_target = None
            best_power = -1
            
            for action in legal_actions:
                if env.OFFSET_OPP_BOARD <= action < env.OFFSET_OPP_BOARD + env.OPP_BOARD_SIZE:
                    target = env._get_opp_board_card(action - env.OFFSET_OPP_BOARD)
                    if target and target.is_creature():
                        # Bonus for killing threats
                        priority = target.power
                        if target.power >= 4:
                            priority += 100
                            
                        if priority > best_power:
                            best_power = priority
                            best_target = action
            
            if best_target:
                return best_target
                
            # If no creature, target the opponent face
            if env.OFFSET_OPP_PLAYER in legal_actions:
                return env.OFFSET_OPP_PLAYER

        # If Battlegrowth
        if source.name == "Battlegrowth":
            # Target our best creature (highest power)
            best_target = None
            best_power = -1
            
            for action in legal_actions:
                if env.OFFSET_MY_BOARD <= action < env.OFFSET_MY_BOARD + env.BOARD_SIZE:
                    target = env._get_my_board_card(action - env.OFFSET_MY_BOARD)
                    if target and target.is_creature():
                        if target.power > best_power:
                            best_power = target.power
                            best_target = action
            if best_target:
                return best_target
                    
        # Default: Random valid target
        return random.choice(legal_actions)

    def _choose_attacker_to_block(self, legal_actions: list[int], game, player_id: int) -> int:
        env = self.env
        blocker = env._pending_source # The blocker we selected
        
        best_attacker = None
        best_score = -100
        
        for action in legal_actions:
            if env.OFFSET_OPP_BOARD <= action < env.OFFSET_OPP_BOARD + env.OPP_BOARD_SIZE:
                attacker = env._get_opp_board_card(action - env.OFFSET_OPP_BOARD)
                if attacker:
                    score = 0
                    # Kill attacker?
                    if blocker.power >= attacker.toughness:
                        score += 10
                    # Survive?
                    if blocker.toughness > attacker.power:
                        score += 5
                    # Trade? (Kill + Die) -> Score 10
                    # Free kill? (Kill + Survive) -> Score 15
                    # Chump? (Die + No Kill) -> Score 0
                    # Bounce? (Survive + No Kill) -> Score 5
                    
                    if score > best_score:
                        best_score = score
                        best_attacker = action
                        
        if best_attacker:
            return best_attacker
            
        return random.choice(legal_actions)
