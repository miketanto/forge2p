"""PPO self-play trainer with an end-to-end learnable observation encoder."""

from __future__ import annotations

import argparse
import math
import os
import random
import sys
import time
from dataclasses import asdict, dataclass
from typing import Dict, List, Optional, Sequence, Set, Tuple

import numpy as np
import torch
from torch import Tensor, nn
from torch.distributions import Categorical

from forge2p.features.observation_encoder import CardTemplateVocab
from forge2p.features.sequential_encoder import SequentialObservationEncoder
from forge2p.phase import PhaseType
from forge2p.rl.aggro_bot import AggroBot
from forge2p.rl.metrics_logger import MetricsLogger, TimingMetrics
from forge2p.rl.rl_self_play import DEVICE, SelfPlayEnv, compute_epsilon


STARTING_LIFE = 20
PHASE_SEQUENCE = PhaseType.default_sequence()
ZONE_CARD_CAPACITY = {
    "HAND": 10.0,
    "BATTLEFIELD": 10.0,
    "GRAVEYARD": 20.0,
    "LIBRARY": 60.0,
}

# Number of handcrafted action features produced before concatenating with card embeddings.
ACTION_FEATURE_DIM = 16


@dataclass
class PPOSelfPlayEncoderConfig:
    """Configuration for PPO-based self-play with a learnable encoder."""

    episodes: int = 600
    learning_rate: float = 3e-4
    clip_range: float = 0.2
    value_coef: float = 0.5
    entropy_coef: float = 0.01
    entropy_coef_final: Optional[float] = None   # if set, anneal entropy_coef -> this over the run
    entropy_anneal_episodes: Optional[int] = None  # episodes over which to anneal (default: all)
    ppo_epochs: int = 4
    update_every: int = 5
    min_batch_size: int = 128
    max_grad_norm: float = 0.5
    advantage_normalization: bool = True
    seed: int = 7
    checkpoint_interval: int = 200
    evaluation_games: int = 10
    resume_from: Optional[str] = None
    env_seed: Optional[int] = None
    randomize_env: bool = False
    epsilon: float = 0.05
    epsilon_start: float = 1.0
    epsilon_decay_episodes: Optional[int] = None
    mirror_draws: bool = False
    last_checkpoint_opponent_prob: float = 0.0
    random_checkpoint_opponent_prob: float = 0.0
    card_embedding_dim: int = 32
    zone_embedding_dim: int = 64
    use_zone_cache: bool = False
    use_epsilon: bool = True
    transformer_layers: int = 1
    transformer_heads: int = 4
    metrics_dir: Optional[str] = "training_runs"
    run_name: Optional[str] = None
    gamma: float = 0.99
    gae_lambda: float = 0.95
    fixed_opponent: Optional[str] = None  # e.g. "aggro" to train vs AggroBot instead of self-play
    aggro_eval_games: int = 0  # if >0, eval win-rate vs AggroBot at each checkpoint
    critic_warmup_updates: int = 0  # first N PPO updates train the value head only (policy frozen)
    kl_coef: float = 0.0  # weight on KL(reference || current) anchor to prevent policy drift
    kl_anchor: Optional[str] = None  # checkpoint whose policy the KL term anchors to (e.g. the BC warm-start)
    decision_point_mode: bool = False  # auto-pass forced NEUTRAL windows (collapses ~86% pass-priority steps)
    scenario: str = "mirror"  # "mirror" (legacy) or "timing" (Tempo vs Aggro instant-timing study)
    main_only_instants: bool = False  # MAIN_ONLY ablation arm: suppress off-turn instant casts (sorcery speed)
    use_name_embedding: bool = True   # False -> NAME-BLIND cards (seen by what they do, not their name)
    board_pool: bool = False          # True -> pool each board's card features into the decision context
    bptt: bool = False                # True -> truncated BPTT: re-run encoder+LSTM over episode sequences
    bptt_truncation: int = 64         # detach the recurrent state every N steps (bounds the BPTT graph)
    # |B| (beatdown-index) difficulty curriculum for race_read/race_read_mf: anneal the board
    # |B| floor from race_b_start (only lopsided, unambiguous boards) down to 1 (the full set,
    # incl. the pivotal |B|=1 reads) over the first race_curriculum_frac of this run's episodes.
    race_curriculum: bool = False
    race_b_start: int = 4
    race_curriculum_frac: float = 0.5


def _build_observation_encoder(
    card_embedding_dim: int,
    global_dim: int = 64,
    use_name_embedding: bool = True,
    board_pool: bool = False,
) -> SequentialObservationEncoder:
    vocab = CardTemplateVocab()
    return SequentialObservationEncoder(
        vocab,
        starting_life=STARTING_LIFE,
        phase_order=PHASE_SEQUENCE,
        card_embedding_dim=card_embedding_dim,
        global_dim=global_dim,
        use_name_embedding=use_name_embedding,
        board_pool=board_pool,
    )


def _checkpoint_policy_metadata(path: str) -> Tuple[Optional[int], bool]:
    # Legacy support or just return defaults as we are changing architecture
    return None, False

class RecurrentPPOEncoderPolicy(nn.Module):
    """LSTM-based actor-critic for Sequential Env with learnable encoder."""

    def __init__(
        self,
        encoder: SequentialObservationEncoder,
        hidden: int = 64,
        lstm_hidden: int = 128,
    ) -> None:
        super().__init__()
        self.encoder = encoder
        
        # Encoder outputs: [Global (G)] [Slot 0 (C)] ... [Slot N (C)]
        self.global_dim = self.encoder.global_dim
        self.card_dim = self.encoder.card_dim
        self.total_slots = self.encoder.total_slots
        
        # LSTM processes the Global Context
        self.core = nn.LSTMCell(self.global_dim, lstm_hidden)
        
        # Context Projection (LSTM Hidden -> Context for Slots)
        self.context_proj = nn.Sequential(
            nn.Linear(lstm_hidden, hidden),
            nn.ReLU(),
            nn.Linear(hidden, hidden)
        )
        
        # Slot Scoring: Combine Context (Hidden) + Slot Embedding (CardDim) -> Logit
        self.slot_net = nn.Sequential(
            nn.Linear(hidden + self.card_dim, hidden),
            nn.ReLU(),
            nn.Linear(hidden, 1)
        )
        
        # Value Head (from LSTM Hidden)
        self.value_head = nn.Linear(lstm_hidden, 1)
        
        self.lstm_hidden = lstm_hidden

    @property
    def device(self) -> torch.device:
        return next(self.parameters()).device

    def initial_state(self, batch_size: int = 1, device: Optional[torch.device] = None) -> Tuple[Tensor, Tensor]:
        device = device or self.device
        h = torch.zeros(batch_size, self.lstm_hidden, device=device)
        c = torch.zeros(batch_size, self.lstm_hidden, device=device)
        return h, c

    def encode_observation(self, observation: dict, game) -> Tensor:
        features = self.encoder(observation, game)
        return features.to(self.device)
        
    def forward(
        self,
        obs: Tensor,
        state: Tuple[Tensor, Tensor],
    ) -> Tuple[Tensor, Tensor, Tuple[Tensor, Tensor]]:
        # obs: (Batch, Global + Slots*Card)
        if obs.dim() == 1:
            obs = obs.unsqueeze(0)
            
        batch_size = obs.shape[0]
        
        # Split Global and Slots
        global_features = obs[:, :self.global_dim]
        slot_features = obs[:, self.global_dim:]
        
        # LSTM Step on Global Features
        h, c = self.core(global_features, state)
        
        # Value
        value = self.value_head(h).squeeze(-1)
        
        # Policy
        # 1. Project LSTM hidden to Context
        context = self.context_proj(h) # (Batch, Hidden)
        
        # 2. Reshape Slots
        slot_features = slot_features.view(batch_size, self.total_slots, self.card_dim)
        
        # 3. Expand Context
        context_expanded = context.unsqueeze(1).expand(-1, self.total_slots, -1)
        
        # 4. Combine
        combined = torch.cat([context_expanded, slot_features], dim=-1)
        
        # 5. Score
        logits = self.slot_net(combined).squeeze(-1) # (Batch, Slots)
        
        return logits, value, (h, c)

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
        obs_tensor = self.encode_observation(observation, game)
        
        logits, value, next_state = self.forward(obs_tensor, state)
        
        # Apply Mask
        mask = torch.tensor(action_mask, device=logits.device, dtype=torch.bool)
        logits = logits.masked_fill(~mask, -1e8)
        
        log_probs = torch.log_softmax(logits, dim=1)
        
        if deterministic:
            idx_tensor = torch.argmax(logits, dim=1)
            selected_log_prob = log_probs.gather(1, idx_tensor.unsqueeze(1)).squeeze(1)
        else:
            use_random = epsilon > 0.0 and random.random() < epsilon
            if use_random:
                # Sample uniformly from valid actions
                valid_indices = torch.nonzero(mask).squeeze(1)
                if valid_indices.numel() > 0:
                    rand_idx = torch.randint(valid_indices.numel(), (1,), device=logits.device)
                    idx_tensor = valid_indices[rand_idx]
                    selected_log_prob = log_probs.gather(1, idx_tensor.unsqueeze(1)).squeeze(1) # This log_prob is from the model, not uniform
                else:
                    idx_tensor = torch.tensor([0], device=logits.device) # Fallback
                    selected_log_prob = torch.tensor([0.0], device=logits.device)
            else:
                probs = torch.softmax(logits, dim=1)
                distribution = Categorical(probs)
                idx_tensor = distribution.sample()
                selected_log_prob = distribution.log_prob(idx_tensor)
                
        idx_value = int(idx_tensor.item())
        if selected_log_prob.dim() > 0:
            selected_log_prob = selected_log_prob.squeeze()
            
        return (
            idx_value, # Action Index
            idx_value, # Same (legacy signature)
            selected_log_prob,
            value,
            next_state,
            obs_tensor, # Return encoded observation
        )

    def evaluate(
        self,
        obs_tensor: Tensor,
        state: Tuple[Tensor, Tensor],
    ) -> Tuple[Tensor, Tensor]:
        logits, value, _ = self.forward(obs_tensor, state)
        return logits, value


@dataclass
class Transition:
    observation: dict
    obs_tensor: Tensor # Added encoded observation
    action_mask: Tensor
    action_index: int
    log_prob: float
    value: float
    actor: int
    state_h: Tensor
    state_c: Tensor
    outcome: float = 0.0
    advantage: float = 0.0       # GAE advantage (computed per-episode in run_episode)
    return_target: float = 0.0   # GAE value target = advantage + value


def _load_policy_state(
    path: str,
    policy: RecurrentPPOEncoderPolicy,
    optimizer: Optional[torch.optim.Optimizer] = None,
) -> int:
    state = torch.load(path, map_location=DEVICE)
    if isinstance(state, dict) and "policy_state" in state:
        policy.load_state_dict(state["policy_state"])
        vocab_state = state.get("card_vocab_state")
        if vocab_state is not None:
            policy.encoder.vocab.load_state_dict(vocab_state)
        if optimizer is not None and "optimizer_state" in state:
            optimizer.load_state_dict(state["optimizer_state"])
        return int(state.get("episode", 0))
    policy.load_state_dict(state)
    return 0


def run_episode(
    env: SelfPlayEnv,
    policy: RecurrentPPOEncoderPolicy,
    opponent_policy: Optional[RecurrentPPOEncoderPolicy] = None,
    deterministic: bool = False,
    epsilon: float = 0.0,
    episode_seed: Optional[int] = None,
    gamma: float = 0.99,
    gae_lambda: float = 0.95,
    timing_metrics: Optional[TimingMetrics] = None,
) -> Tuple[List[Transition], int]:
    if episode_seed is not None:
        observation, info = env.reset(seed=episode_seed)
    else:
        observation, info = env.reset()
    transitions: List[Transition] = []
    agent_id = env.game.players[0].player_id
    if opponent_policy is None:
        hidden_agent: Dict[int, Tuple[Tensor, Tensor]] = {
            player.player_id: policy.initial_state(device=DEVICE) for player in env.game.players
        }
        hidden_opponent: Dict[int, Tuple[Tensor, Tensor]] = {}
    else:
        hidden_agent = {
            agent_id: policy.initial_state(device=DEVICE)
        }
        hidden_opponent = {
            player.player_id: opponent_policy.initial_state(device=DEVICE)
            for player in env.game.players
            if player.player_id != agent_id
        }
    done = False
    while not done:
        action_mask = info["action_mask"]
        acting_player = env.game.priority_player.player_id
        use_opponent = opponent_policy is not None and acting_player != agent_id
        acting_policy = opponent_policy if use_opponent else policy
        hidden_pool = hidden_opponent if use_opponent else hidden_agent
        state = hidden_pool.get(acting_player)
        if state is None:
            state = acting_policy.initial_state(device=DEVICE)
        if use_opponent:
            with torch.no_grad():
                action_idx, _, _, _, next_state, _ = acting_policy.act(
                    observation,
                    action_mask,
                    env.game,
                    state,
                    acting_player,
                    epsilon=0.0,
                    deterministic=deterministic,
                )
        else:
            action_idx, _, log_prob, value, next_state, obs_tensor = policy.act(
                observation,
                action_mask,
                env.game,
                state,
                acting_player,
                epsilon=epsilon,
                deterministic=deterministic,
            )
        hidden_pool[acting_player] = next_state
        # Behavioral instant-timing metrics: observe the AGENT's decision BEFORE it is
        # applied, while the pre-action interaction state and target are still resolvable
        # (record_step self-filters to the agent's own priority). See metrics_logger.py.
        if timing_metrics is not None and not use_opponent:
            timing_metrics.record_step(env, action_idx, agent_id)
        new_observation, _, terminated, truncated, info = env.step(action_idx)
        if not use_opponent:
            transitions.append(
                Transition(
                    observation=observation,
                    obs_tensor=obs_tensor.detach().cpu(), # Store encoded observation
                    action_mask=torch.tensor(action_mask, dtype=torch.bool, device=DEVICE),
                    action_index=action_idx,
                    log_prob=float(log_prob.detach().cpu()),
                    value=float(value.detach().cpu()),
                    actor=acting_player,
                    state_h=state[0].detach().cpu(),
                    state_c=state[1].detach().cpu(),
                )
            )
        observation = new_observation
        done = terminated or truncated
    winner = env.game.winner or env.game.priority_player.player_id

    # Proper GAE over each player's own decision-point sub-trajectory. The reward is
    # sparse-terminal (±1 from that player's perspective on the final decision), and we
    # discount by gamma and smooth by gae_lambda back through the player's own decisions
    # — NOT the old "broadcast ±1 to every step" which gave every forced pass the full
    # credit of a real decision (see docs/RESEARCH_PLAN.md). In self-play both players'
    # decisions are logged interleaved, so we group by actor before the backward pass.
    by_actor: Dict[int, List[int]] = {}
    for idx, transition in enumerate(transitions):
        by_actor.setdefault(transition.actor, []).append(idx)
    for actor, indices in by_actor.items():
        terminal_reward = 1.0 if actor == winner else -1.0
        advantage = 0.0
        next_value = 0.0  # bootstrap 0 at the player's terminal decision
        for k in reversed(range(len(indices))):
            transition = transitions[indices[k]]
            reward = terminal_reward if k == len(indices) - 1 else 0.0
            delta = reward + gamma * next_value - transition.value
            advantage = delta + gamma * gae_lambda * advantage
            transition.advantage = advantage
            transition.return_target = advantage + transition.value
            transition.outcome = terminal_reward
            next_value = transition.value
    return transitions, winner


def calculate_advantages(
    transitions: List[Transition],
    normalize: bool,
) -> Tuple[Tensor, Tensor, Tensor]:
    if not transitions:
        raise ValueError("No transitions to compute advantages from")
    advantages = torch.tensor([t.advantage for t in transitions], dtype=torch.float32, device=DEVICE)
    returns = torch.tensor([t.return_target for t in transitions], dtype=torch.float32, device=DEVICE)
    if normalize:
        advantages = (advantages - advantages.mean()) / (advantages.std(unbiased=False) + 1e-8)
    old_log_probs = torch.tensor([t.log_prob for t in transitions], dtype=torch.float32, device=DEVICE)
    return advantages, returns, old_log_probs


def ppo_update(
    policy: RecurrentPPOEncoderPolicy,
    optimizer: torch.optim.Optimizer,
    transitions: List[Transition],
    config: PPOSelfPlayEncoderConfig,
    value_only: bool = False,
    ref_policy: Optional[RecurrentPPOEncoderPolicy] = None,
) -> float:
    policy.train()
    advantages, returns, old_log_probs = calculate_advantages(transitions, config.advantage_normalization)
    
    # Prepare Batch Data
    obs_tensors = torch.stack([t.obs_tensor for t in transitions]).to(DEVICE)
    if obs_tensors.dim() == 3 and obs_tensors.shape[1] == 1:
        obs_tensors = obs_tensors.squeeze(1) # (Batch, Features)
        
    state_h = torch.stack([t.state_h for t in transitions]).to(DEVICE)
    state_c = torch.stack([t.state_c for t in transitions]).to(DEVICE)
    
    if state_h.dim() == 3 and state_h.shape[1] == 1:
        state_h = state_h.squeeze(1)
    if state_c.dim() == 3 and state_c.shape[1] == 1:
        state_c = state_c.squeeze(1)

    action_masks = torch.stack([t.action_mask for t in transitions]).to(DEVICE)
    action_indices = torch.tensor([t.action_index for t in transitions], dtype=torch.long, device=DEVICE)
    
    dataset_size = len(transitions)
    indices = list(range(dataset_size))
    batch_size = config.min_batch_size
    
    total_loss = 0.0
    updates = 0
    
    for _ in range(config.ppo_epochs):
        random.shuffle(indices)
        for start_idx in range(0, dataset_size, batch_size):
            end_idx = min(start_idx + batch_size, dataset_size)
            batch_indices = indices[start_idx:end_idx]
            
            # Mini-batch
            batch_obs = obs_tensors[batch_indices]
            batch_h = state_h[batch_indices]
            batch_c = state_c[batch_indices]
            batch_masks = action_masks[batch_indices]
            batch_actions = action_indices[batch_indices]
            batch_old_log_probs = old_log_probs[batch_indices]
            batch_advantages = advantages[batch_indices]
            batch_returns = returns[batch_indices]
            
            # Forward Pass
            logits, value = policy.evaluate(batch_obs, (batch_h, batch_c))
            
            # Apply Mask
            logits = logits.masked_fill(~batch_masks, -1e8)
            
            # Calculate Log Probs
            log_probs = torch.log_softmax(logits, dim=1)
            probs = torch.softmax(logits, dim=1)
            entropy = -(probs * log_probs).sum(dim=1).mean()
            
            # Select Log Probs for Actions Taken
            selected_log_probs = log_probs.gather(1, batch_actions.unsqueeze(1)).squeeze(1)
            
            # PPO Loss
            ratio = torch.exp(selected_log_probs - batch_old_log_probs)
            surr1 = ratio * batch_advantages
            surr2 = torch.clamp(ratio, 1.0 - config.clip_range, 1.0 + config.clip_range) * batch_advantages
            policy_loss = -torch.min(surr1, surr2).mean()
            
            value_loss = 0.5 * (value - batch_returns).pow(2).mean()

            if value_only:
                # Critic warm-up: only train the value head so GAE has a sane baseline
                # before the policy starts moving (BC leaves the value head untrained).
                loss = config.value_coef * value_loss
            else:
                loss = policy_loss + config.value_coef * value_loss - config.entropy_coef * entropy
                if ref_policy is not None and config.kl_coef > 0.0:
                    # Anchor to the reference (BC) policy: penalize KL(ref || current) so
                    # the warm-started policy does not drift off the good imitation prior
                    # (AlphaStar's persistent SL-KL penalty). Keeps fine-tuning stable.
                    with torch.no_grad():
                        ref_logits, _ = ref_policy.evaluate(batch_obs, (batch_h, batch_c))
                        ref_logits = ref_logits.masked_fill(~batch_masks, -1e8)
                        ref_log_probs = torch.log_softmax(ref_logits, dim=1)
                        ref_probs = torch.exp(ref_log_probs)
                    kl = (ref_probs * (ref_log_probs - log_probs)).sum(dim=1).mean()
                    loss = loss + config.kl_coef * kl

            optimizer.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(policy.parameters(), config.max_grad_norm)
            optimizer.step()
            
            total_loss += float(loss.detach().cpu())
            updates += 1
            
    policy.eval()
    return total_loss / max(1, updates)


def ppo_update_bptt(
    policy: RecurrentPPOEncoderPolicy,
    optimizer: torch.optim.Optimizer,
    episodes: List[List[Transition]],
    config: PPOSelfPlayEncoderConfig,
    value_only: bool = False,
    ref_policy: Optional[RecurrentPPOEncoderPolicy] = None,
) -> float:
    """Truncated-BPTT PPO update. Unlike ppo_update (which re-runs ONE LSTM step from a
    DETACHED stored encoding — leaving the encoder frozen and the recurrence un-trained),
    this RE-RUNS the full forward (encoder + LSTM) over each actor's episode sequence in
    order, threading the recurrent state WITH gradient. So it trains the encoder AND
    backprops through time. Episodes are short here; we detach the state every
    `bptt_truncation` steps as a safety bound. `episodes` is a list of per-episode
    transition lists (temporal order)."""
    policy.train()

    # Normalize advantages across all transitions in the buffer (matches the flat update).
    all_tr = [t for ep in episodes for t in ep]
    if not all_tr:
        return 0.0
    adv = torch.tensor([t.advantage for t in all_tr], dtype=torch.float32, device=DEVICE)
    if config.advantage_normalization:
        adv = (adv - adv.mean()) / (adv.std(unbiased=False) + 1e-8)
    norm_adv = {id(t): float(adv[i]) for i, t in enumerate(all_tr)}

    episodes_per_step = 4  # accumulate a few sequences per optimizer step
    total_loss = 0.0
    updates = 0
    for _ in range(config.ppo_epochs):
        order = list(range(len(episodes)))
        random.shuffle(order)
        for start in range(0, len(order), episodes_per_step):
            chunk = order[start:start + episodes_per_step]
            optimizer.zero_grad()
            loss = torch.zeros((), device=DEVICE)
            nsteps = 0
            for ei in chunk:
                # Group an episode's transitions by actor (self-play has two interleaved
                # recurrent streams; fixed-opponent has one). Thread each independently.
                by_actor: Dict[int, List[Transition]] = {}
                for t in episodes[ei]:
                    by_actor.setdefault(t.actor, []).append(t)
                for seq in by_actor.values():
                    state = policy.initial_state(device=DEVICE)
                    for step_i, t in enumerate(seq):
                        if step_i > 0 and step_i % config.bptt_truncation == 0:
                            state = (state[0].detach(), state[1].detach())  # truncate the graph
                        obs_feat = policy.encoder(t.observation, None)  # re-encode WITH grad (dict-based)
                        logits, value, state = policy.forward(obs_feat, state)
                        mask = t.action_mask.to(DEVICE).unsqueeze(0)
                        logits = logits.masked_fill(~mask, -1e8)
                        log_probs = torch.log_softmax(logits, dim=1)
                        probs = torch.softmax(logits, dim=1)
                        entropy = -(probs * log_probs).sum(dim=1).mean()
                        sel = log_probs[0, t.action_index]
                        ratio = torch.exp(sel - t.log_prob)
                        a = norm_adv[id(t)]
                        surr1 = ratio * a
                        surr2 = torch.clamp(ratio, 1.0 - config.clip_range, 1.0 + config.clip_range) * a
                        policy_loss = -torch.min(surr1, surr2)
                        value_loss = 0.5 * (value.squeeze() - t.return_target) ** 2
                        if value_only:
                            loss = loss + config.value_coef * value_loss
                        else:
                            loss = loss + policy_loss + config.value_coef * value_loss - config.entropy_coef * entropy
                        nsteps += 1
            if nsteps == 0:
                continue
            (loss / nsteps).backward()
            torch.nn.utils.clip_grad_norm_(policy.parameters(), config.max_grad_norm)
            optimizer.step()
            total_loss += float((loss / nsteps).detach().cpu())
            updates += 1
    policy.eval()
    return total_loss / max(1, updates)


def evaluate_head_to_head(
    policy_new: RecurrentPPOEncoderPolicy,
    policy_old: RecurrentPPOEncoderPolicy,
    episodes: int,
    seed: int,
    mirror_draws: bool = False,
) -> float:
    if episodes <= 0:
        return 0.0
    env = SelfPlayEnv(seed=seed, alternate_starting_player=False, mirror_draws=mirror_draws)
    new_player_id = env.game.players[0].player_id
    wins = 0
    for episode in range(episodes):
        episode_seed = seed + episode
        random.seed(episode_seed)
        torch.manual_seed(episode_seed)
        observation, info = env.reset(seed=episode_seed)
        states_new: Dict[int, Tuple[Tensor, Tensor]] = {
            player.player_id: policy_new.initial_state(device=DEVICE) for player in env.game.players
        }
        states_old: Dict[int, Tuple[Tensor, Tensor]] = {
            player.player_id: policy_old.initial_state(device=DEVICE) for player in env.game.players
        }
        done = False
        while not done:
            acting_player = env.game.priority_player.player_id
            action_mask = info["action_mask"]
            policy_eval = policy_new if acting_player == new_player_id else policy_old
            states = states_new if acting_player == new_player_id else states_old
            with torch.no_grad():
                action_idx, _, _, _, next_state, _ = policy_eval.act(
                    observation,
                    action_mask,
                    env.game,
                    states[acting_player],
                    acting_player,
                    epsilon=0.0,
                    deterministic=True,
                )
            states[acting_player] = next_state
            observation, _, terminated, truncated, info = env.step(action_idx)
            done = terminated or truncated
        if env.game.winner == new_player_id:
            wins += 1
    env.close()
    return wins / episodes


def evaluate_timing(
    policy: RecurrentPPOEncoderPolicy,
    episodes: int,
    seed: int,
    scenario: str,
    decision_point_mode: bool = True,
) -> Tuple[Dict[str, int], float]:
    """Deterministic timing-metric eval: run `policy` (argmax) vs AggroBot on `scenario`,
    accumulating TimingMetrics across games. Returns (summed counts, win_rate).

    The training-time timing.csv logs *stochastic* (sampled) episodes, which understates
    a learned skill that needs a precise multi-step sequence (the agent may win ~100%
    deterministically while its sampled CTAB stays near 0). This measures the deterministic
    policy — the same posture as WR — so CTAB/RSBT reflect what the policy actually does,
    and is the harness for the card-understanding transfer eval (Bolt vs Volt Strike).
    """
    totals: Dict[str, int] = {}
    wins = 0.0
    for episode in range(episodes):
        episode_seed = seed + episode
        random.seed(episode_seed)
        torch.manual_seed(episode_seed)
        env = SelfPlayEnv(seed=episode_seed, alternate_starting_player=False,
                          decision_point_mode=decision_point_mode, scenario=scenario)
        bot = AggroBot(env)
        policy_id = env.game.players[0].player_id  # seat 0 is the learning seat in all timing scenarios
        observation, info = env.reset(seed=episode_seed)
        tm = TimingMetrics()
        policy_state = policy.initial_state(device=DEVICE)
        done = False
        steps = 0
        while not done and steps < 4000:
            if not np.asarray(info["action_mask"], dtype=bool).any():
                break
            acting = env.game.priority_player.player_id
            if acting == policy_id:
                with torch.no_grad():
                    action_idx, _, _, _, policy_state, _ = policy.act(
                        observation, info["action_mask"], env.game, policy_state, acting,
                        epsilon=0.0, deterministic=True,
                    )
                tm.record_step(env, action_idx, policy_id)
            else:
                action_idx, *_ = bot.act(observation, info["action_mask"], env.game, (None, None), acting)
                action_idx = int(action_idx)
            observation, _, terminated, truncated, info = env.step(action_idx)
            done = terminated or truncated
            steps += 1
        if env.game.winner == policy_id:
            wins += 1.0
        for key, value in tm.finalize_episode().items():
            totals[key] = totals.get(key, 0) + value
        env.close()
    return totals, wins / episodes


def evaluate_vs_aggro(
    policy: RecurrentPPOEncoderPolicy,
    episodes: int,
    seed: int,
    decision_point_mode: bool = False,
    scenario: str = "mirror",
    main_only_instants: bool = False,
) -> float:
    """Seat-alternated deterministic win-rate of `policy` vs the fixed AggroBot baseline.

    AggroBot beats random ~93%, so this is a meaningful fixed yardstick (unlike
    self-vs-previous, which cycles non-transitively — see docs/RESEARCH_PLAN.md).
    """
    if episodes <= 0:
        return 0.0
    wins = 0.0
    for episode in range(episodes):
        episode_seed = seed + episode
        random.seed(episode_seed)
        torch.manual_seed(episode_seed)
        env = SelfPlayEnv(seed=episode_seed, alternate_starting_player=False,
                          decision_point_mode=decision_point_mode, scenario=scenario,
                          main_only_instants=main_only_instants)
        bot = AggroBot(env)
        players = env.game.players
        # The timing scenario has asymmetric decks (Tempo=players[0], Aggro=players[1]);
        # the policy is the Tempo seat and AggroBot must play the Aggro deck, so we cannot
        # alternate seats. The legacy mirror scenario is symmetric and alternates to remove
        # first-player bias.
        if scenario in ("timing", "trick_gate", "trick_gate_multi", "trick_gate_mixed", "race_read", "race_read_mf"):
            policy_id = players[0].player_id
        else:
            policy_id = players[0].player_id if (episode % 2 == 0) else players[1].player_id
        observation, info = env.reset(seed=episode_seed)
        policy_state = policy.initial_state(device=DEVICE)
        done = False
        steps = 0
        while not done and steps < 4000:
            if not np.asarray(info["action_mask"], dtype=bool).any():
                break
            acting = env.game.priority_player.player_id
            if acting == policy_id:
                with torch.no_grad():
                    action_idx, _, _, _, policy_state, _ = policy.act(
                        observation, info["action_mask"], env.game, policy_state, acting,
                        epsilon=0.0, deterministic=True,
                    )
            else:
                action_idx, *_ = bot.act(observation, info["action_mask"], env.game, (None, None), acting)
                action_idx = int(action_idx)
            observation, _, terminated, truncated, info = env.step(action_idx)
            done = terminated or truncated
            steps += 1
        if env.game.winner == policy_id:
            wins += 1.0
        env.close()
    return wins / episodes


def _policy_for_config(
    cfg: PPOSelfPlayEncoderConfig,
    action_dim_override: Optional[int] = None,
    use_card_action_embeddings: Optional[bool] = None,
) -> RecurrentPPOEncoderPolicy:
    encoder = _build_observation_encoder(
        cfg.card_embedding_dim,
        use_name_embedding=cfg.use_name_embedding,
        board_pool=cfg.board_pool,
    )
    # action_dim_override and use_card_action_embeddings are ignored as we use fixed slot architecture
    
    return RecurrentPPOEncoderPolicy(encoder).to(DEVICE)

def _policy_from_checkpoint(
    cfg: PPOSelfPlayEncoderConfig,
    checkpoint_path: str,
) -> RecurrentPPOEncoderPolicy:
    # Honor architecture-affecting flags stored in the checkpoint (esp. use_name_embedding)
    # so a name-blind checkpoint is rebuilt with the matching encoder dims.
    try:
        saved = torch.load(checkpoint_path, map_location=DEVICE)
        saved_cfg = saved.get("config", {}) if isinstance(saved, dict) else {}
        from dataclasses import replace
        if "use_name_embedding" in saved_cfg:
            cfg = replace(cfg, use_name_embedding=bool(saved_cfg["use_name_embedding"]))
        if "board_pool" in saved_cfg:
            cfg = replace(cfg, board_pool=bool(saved_cfg["board_pool"]))
    except Exception:
        pass
    policy = _policy_for_config(cfg)
    _load_policy_state(checkpoint_path, policy)
    policy.eval()
    return policy


def compute_race_abs_b_min(cfg: "PPOSelfPlayEncoderConfig", episode: int, start_episode: int) -> int:
    """|B| difficulty floor for the race curriculum at a given episode. Anneals linearly from
    cfg.race_b_start down to 1 over the first cfg.race_curriculum_frac of THIS run's episodes
    (relative to start_episode, so a warm-started run anneals over its own span), then stays 1.
    Returns 1 when the curriculum is off."""
    if not cfg.race_curriculum:
        return 1
    total = max(1, cfg.episodes - start_episode)
    span = max(1, int(cfg.race_curriculum_frac * total))
    progress = min(1.0, max(0, episode - start_episode - 1) / float(span))
    b = round(cfg.race_b_start - progress * (cfg.race_b_start - 1))
    return max(1, int(b))


def train_self_play(config: Optional[PPOSelfPlayEncoderConfig] = None) -> None:
    cfg = config or PPOSelfPlayEncoderConfig()
    random.seed(cfg.seed)
    torch.manual_seed(cfg.seed)
    env_seed = cfg.env_seed if cfg.env_seed is not None else cfg.seed
    env = SelfPlayEnv(
        seed=env_seed,
        alternate_starting_player=cfg.randomize_env,
        mirror_draws=cfg.mirror_draws,
        decision_point_mode=cfg.decision_point_mode,
        scenario=cfg.scenario,
        main_only_instants=cfg.main_only_instants,
    )
    _, info_sample = env.reset()
    
    resume_action_dim: Optional[int] = None
    resume_use_card: Optional[bool] = None
    if cfg.resume_from:
        resume_action_dim, resume_use_card = _checkpoint_policy_metadata(cfg.resume_from)

    policy = _policy_for_config(
        cfg,
        action_dim_override=resume_action_dim,
        use_card_action_embeddings=resume_use_card,
    )
    optimizer = torch.optim.Adam(policy.parameters(), lr=cfg.learning_rate)

    start_episode = 0
    previous_checkpoint_path: Optional[str] = None
    older_checkpoint_paths: List[str] = []
    older_checkpoint_set: Set[str] = set()
    if cfg.resume_from:
        resume_path = cfg.resume_from
        if not os.path.exists(resume_path):
            raise FileNotFoundError(f"Checkpoint {resume_path} does not exist")
        start_episode = _load_policy_state(resume_path, policy, optimizer)
        previous_checkpoint_path = resume_path
        print(f"Resuming from {resume_path} (episode {start_episode})")

    buffer: List[Transition] = []
    episode_buffer: List[List[Transition]] = []  # episode-grouped (for BPTT)
    buffer_len = 0
    win_history: List[float] = []
    checkpoint_interval = max(1, cfg.checkpoint_interval)

    logger: Optional[MetricsLogger] = None
    if cfg.metrics_dir:
        run_name = cfg.run_name or f"encoder_seed{cfg.seed}_{time.strftime('%Y%m%d_%H%M%S')}"
        run_dir = os.path.join(cfg.metrics_dir, run_name)
        logger = MetricsLogger(run_dir, config=asdict(cfg))
        print(f"Logging metrics to {run_dir}")

    # Optional: train against a FIXED AggroBot baseline instead of self-play. A fixed,
    # non-cycling opponent is what makes the learning curve interpretable (the plan's
    # anti-non-transitivity fix). AggroBot reads env state, so it binds to this env.
    fixed_bot = AggroBot(env) if cfg.fixed_opponent == "aggro" else None
    if fixed_bot is not None:
        print("Training against a FIXED AggroBot opponent (not self-play).")

    # Frozen reference policy for the KL anchor (defaults to the resume/warm-start checkpoint).
    ref_policy: Optional[RecurrentPPOEncoderPolicy] = None
    if cfg.kl_coef > 0.0:
        anchor_path = cfg.kl_anchor or cfg.resume_from
        if anchor_path and os.path.exists(anchor_path):
            ref_policy = _policy_from_checkpoint(cfg, anchor_path)
            for p in ref_policy.parameters():
                p.requires_grad = False
            ref_policy.eval()
            print(f"KL anchor: penalizing drift from {anchor_path} (kl_coef={cfg.kl_coef})")
        else:
            print(f"WARNING: kl_coef>0 but no usable kl_anchor/resume checkpoint; KL anchor disabled.")
    update_count = 0

    start_time = time.time()
    total_episodes_to_run = cfg.episodes - start_episode

    for episode in range(start_episode + 1, cfg.episodes + 1):
        episode_seed = None
        if cfg.randomize_env:
            episode_seed = random.randint(0, 2**31 - 1)
        epsilon_value = compute_epsilon(cfg, episode) if cfg.use_epsilon else 0.0
        # |B| difficulty curriculum: set the board-sampling floor for this episode before reset.
        if cfg.race_curriculum and cfg.scenario in ("race_read", "race_read_mf"):
            env._race_abs_b_min = compute_race_abs_b_min(cfg, episode, start_episode)
        opponent_policy: Optional[RecurrentPPOEncoderPolicy] = None
        opponent_path: Optional[str] = None
        sample_roll = random.random()
        threshold_last = cfg.last_checkpoint_opponent_prob
        threshold_random = threshold_last + cfg.random_checkpoint_opponent_prob
        if (
            previous_checkpoint_path is not None
            and cfg.last_checkpoint_opponent_prob > 0.0
            and sample_roll < threshold_last
        ):
            opponent_path = previous_checkpoint_path
        elif (
            older_checkpoint_paths
            and cfg.random_checkpoint_opponent_prob > 0.0
            and sample_roll < threshold_random
        ):
            opponent_path = random.choice(older_checkpoint_paths)
        if opponent_path is not None:
            opponent_policy = _policy_from_checkpoint(cfg, opponent_path)
        if fixed_bot is not None:
            opponent_policy = fixed_bot
            opponent_path = None

        # Behavioral instant-timing metrics only make sense on the instant-bearing decks
        # (the legacy "mirror" has no instants); skip the overhead otherwise.
        timing_metrics = TimingMetrics() if cfg.scenario in (
            "timing", "mirror_timing", "mirror_timing_transfer", "trick_gate", "trick_gate_multi", "trick_gate_mixed", "race_read", "race_read_mf") else None

        transitions, winner = run_episode(
            env,
            policy,
            opponent_policy=opponent_policy,
            epsilon=epsilon_value,
            episode_seed=episode_seed,
            gamma=cfg.gamma,
            gae_lambda=cfg.gae_lambda,
            timing_metrics=timing_metrics,
        )
        if cfg.bptt:
            episode_buffer.append(transitions)
        else:
            buffer.extend(transitions)
        buffer_len += len(transitions)
        win_history.append(1.0 if winner == env.game.players[0].player_id else 0.0)

        if buffer_len >= cfg.min_batch_size:
            update_count += 1
            value_only = update_count <= cfg.critic_warmup_updates
            if cfg.bptt:
                loss_value = ppo_update_bptt(policy, optimizer, episode_buffer, cfg,
                                             value_only=value_only, ref_policy=ref_policy)
                episode_buffer = []
            else:
                loss_value = ppo_update(policy, optimizer, buffer, cfg,
                                        value_only=value_only, ref_policy=ref_policy)
                buffer.clear()
            buffer_len = 0
        else:
            loss_value = float("nan")

        if logger is not None:
            recent_window = win_history[-50:]
            logger.log_episode(
                episode=episode,
                loss=("" if math.isnan(loss_value) else round(loss_value, 6)),
                win=win_history[-1],
                rolling_win_rate_50=round(sum(recent_window) / len(recent_window), 4),
                epsilon=round(epsilon_value, 4),
                transitions=len(transitions),
                buffer_len=buffer_len,
                opponent=("checkpoint" if opponent_path is not None else "self"),
            )
            if timing_metrics is not None:
                # Raw per-episode counts -> timing.csv (derive rates offline; see
                # docs/INSTANT_TIMING_PLAN.md step 4). win lets us correlate the
                # CTAB/RSBT learning curves with the win-rate gap (the headline figure).
                logger.log_timing(
                    episode=episode,
                    win=win_history[-1],
                    **timing_metrics.finalize_episode(),
                )

        # Progress Bar Logic
        elapsed = time.time() - start_time
        episodes_done = episode - start_episode
        avg_time = elapsed / episodes_done
        remaining = (cfg.episodes - episode) * avg_time
        
        def format_time(s):
            m, s = divmod(int(s), 60)
            h, m = divmod(m, 60)
            return f"{h:02d}:{m:02d}:{s:02d}"

        progress = episodes_done / total_episodes_to_run
        bar_length = 30
        filled_length = int(bar_length * progress)
        bar = '█' * filled_length + '-' * (bar_length - filled_length)
        
        status_str = f"\rEpisode {episode}/{cfg.episodes} [{bar}] {progress:.1%} | Elapsed: {format_time(elapsed)} | Avg: {avg_time:.2f}s/ep | ETA: {format_time(remaining)}"
        sys.stdout.write(status_str)
        sys.stdout.flush()

        if episode % 50 == 0:
            recent = win_history[-50:]
            if recent:
                avg_win = sum(recent) / len(recent)
                printable_loss = f"{loss_value:.3f}" if not math.isnan(loss_value) else "n/a"
                sys.stdout.write("\r" + " " * len(status_str) + "\r")
                print(
                    f"Episode {episode:04d} | Loss {printable_loss} | Recent win% {avg_win:.2%}"
                    f" | buffer len {buffer_len}"
                )

        if episode % checkpoint_interval == 0 or episode == cfg.episodes:
            checkpoint_path = f"self_play_policy_ppo_lstm_encoder_tf_ep{episode:04d}.pt"
            checkpoint_payload = {
                "episode": episode,
                "policy_state": policy.state_dict(),
                "optimizer_state": optimizer.state_dict(),
                "card_vocab_state": policy.encoder.vocab.state_dict(),
                "config": asdict(cfg),
            }
            torch.save(checkpoint_payload, checkpoint_path)
            sys.stdout.write("\r" + " " * len(status_str) + "\r")
            print(f"Checkpoint saved to {checkpoint_path}")
            if logger is not None:
                logger.log_event("checkpoint_saved", episode=episode, path=checkpoint_path)
            if cfg.aggro_eval_games > 0:
                py_state = random.getstate()
                torch_state = torch.get_rng_state()
                wr_aggro = evaluate_vs_aggro(
                    policy, cfg.aggro_eval_games, seed=cfg.seed + episode * 31,
                    decision_point_mode=cfg.decision_point_mode, scenario=cfg.scenario,
                    main_only_instants=cfg.main_only_instants,
                )
                random.setstate(py_state)
                torch.set_rng_state(torch_state)
                sys.stdout.write("\r" + " " * len(status_str) + "\r")
                print(f"  WR vs AggroBot over {cfg.aggro_eval_games} games: {wr_aggro:.2%}")
                if logger is not None:
                    logger.log_event("aggro_eval", episode=episode, games=cfg.aggro_eval_games,
                                     win_rate_vs_aggro=round(wr_aggro, 4))
            if previous_checkpoint_path is not None and cfg.evaluation_games > 0:
                py_state = random.getstate()
                torch_state = torch.get_rng_state()
                cuda_states = torch.cuda.get_rng_state_all() if torch.cuda.is_available() else None

                current_eval = _policy_from_checkpoint(cfg, checkpoint_path)
                previous_eval = _policy_from_checkpoint(cfg, previous_checkpoint_path)
                eval_seed = cfg.seed + episode * 19
                head_to_head = evaluate_head_to_head(
                    current_eval,
                    previous_eval,
                    cfg.evaluation_games,
                    seed=eval_seed,
                    mirror_draws=cfg.mirror_draws,
                )
                print(
                    " "
                    f"Head-to-head win rate vs previous checkpoint over {cfg.evaluation_games} games: {head_to_head:.2%}"
                )
                if logger is not None:
                    logger.log_event(
                        "checkpoint_eval",
                        episode=episode,
                        checkpoint=checkpoint_path,
                        opponent=previous_checkpoint_path,
                        games=cfg.evaluation_games,
                        win_rate_vs_previous=round(head_to_head, 4),
                    )

                random.setstate(py_state)
                torch.set_rng_state(torch_state)
                if cuda_states is not None:
                    torch.cuda.set_rng_state_all(cuda_states)
            if previous_checkpoint_path is not None and previous_checkpoint_path not in older_checkpoint_set:
                older_checkpoint_paths.append(previous_checkpoint_path)
                older_checkpoint_set.add(previous_checkpoint_path)
            previous_checkpoint_path = checkpoint_path

    final_payload = {
        "episode": cfg.episodes,
        "policy_state": policy.state_dict(),
        "optimizer_state": optimizer.state_dict(),
        "card_vocab_state": policy.encoder.vocab.state_dict(),
        "config": asdict(cfg),
    }
    torch.save(final_payload, "self_play_policy_ppo_lstm_encoder.pt")
    print("Training complete. Policy parameters saved to self_play_policy_ppo_lstm_encoder.pt")
    if logger is not None:
        logger.log_event("training_complete", episode=cfg.episodes, final_path="self_play_policy_ppo_lstm_encoder.pt")
        logger.close()
    env.close()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Train the Forge 2P self-play policy with PPO, an LSTM core, and a learnable encoder.")
    parser.add_argument("--episodes", type=int, default=PPOSelfPlayEncoderConfig.episodes, help="Episodes to train.")
    parser.add_argument(
        "--learning-rate", type=float, default=PPOSelfPlayEncoderConfig.learning_rate, help="Optimizer learning rate."
    )
    parser.add_argument(
        "--clip-range", type=float, default=PPOSelfPlayEncoderConfig.clip_range, help="PPO clipping coefficient."
    )
    parser.add_argument(
        "--ppo-epochs", type=int, default=PPOSelfPlayEncoderConfig.ppo_epochs, help="Gradient epochs per update."
    )
    parser.add_argument(
        "--update-every", type=int, default=PPOSelfPlayEncoderConfig.update_every, help="Episodes between PPO updates."
    )
    parser.add_argument(
        "--min-batch-size",
        type=int,
        default=PPOSelfPlayEncoderConfig.min_batch_size,
        help="Minimum transitions for an update batch.",
    )
    parser.add_argument(
        "--checkpoint-interval",
        type=int,
        default=PPOSelfPlayEncoderConfig.checkpoint_interval,
        help="Episodes between checkpoint saves.",
    )
    parser.add_argument(
        "--evaluation-games",
        type=int,
        default=PPOSelfPlayEncoderConfig.evaluation_games,
        help="Head-to-head games per checkpoint.",
    )
    parser.add_argument("--seed", type=int, default=PPOSelfPlayEncoderConfig.seed, help="Base random seed.")
    parser.add_argument("--resume-from", type=str, default=None, help="Path to resume checkpoint.")
    parser.add_argument(
        "--env-seed",
        type=int,
        default=None,
        help="Seed used to initialize the self-play environment (defaults to --seed).",
    )
    parser.add_argument(
        "--randomize-env",
        action="store_true",
        help="Shuffle decks and alternate starting seats using new seeds every episode.",
    )
    parser.add_argument(
        "--mirror-draws",
        action="store_true",
        help="Force both libraries to share the post-shuffle order so mirrored draws occur for all seeds.",
    )
    parser.add_argument(
        "--last-opponent-prob",
        type=float,
        default=PPOSelfPlayEncoderConfig.last_checkpoint_opponent_prob,
        help="Probability of facing the most recent saved checkpoint instead of pure self-play.",
    )
    parser.add_argument(
        "--random-opponent-prob",
        type=float,
        default=PPOSelfPlayEncoderConfig.random_checkpoint_opponent_prob,
        help="Probability of facing a checkpoint sampled uniformly from the older checkpoint history.",
    )
    parser.add_argument(
        "--epsilon",
        type=float,
        default=PPOSelfPlayEncoderConfig.epsilon,
        help="Minimum epsilon after decay for exploration during training.",
    )
    parser.add_argument(
        "--epsilon-start",
        type=float,
        default=PPOSelfPlayEncoderConfig.epsilon_start,
        help="Initial epsilon value before decay.",
    )
    parser.add_argument(
        "--epsilon-decay-episodes",
        type=int,
        default=PPOSelfPlayEncoderConfig.epsilon_decay_episodes,
        help="Episodes over which epsilon decays linearly (defaults to total episodes).",
    )
    parser.add_argument(
        "--disable-epsilon",
        action="store_true",
        help="Disable epsilon-greedy exploration; rely on entropy regularization only.",
    )
    parser.add_argument(
        "--card-embedding-dim",
        type=int,
        default=PPOSelfPlayEncoderConfig.card_embedding_dim,
        help="Dimensionality of card template embeddings inside the observation encoder.",
    )
    parser.add_argument(
        "--zone-embedding-dim",
        type=int,
        default=PPOSelfPlayEncoderConfig.zone_embedding_dim,
        help="Dimensionality of each zone encoder output.",
    )
    parser.add_argument(
        "--use-zone-cache",
        action="store_true",
        help="Cache zone descriptors to amortize repeated encoding for large battlefields.",
    )
    parser.add_argument(
        "--transformer-layers",
        type=int,
        default=PPOSelfPlayEncoderConfig.transformer_layers,
        help="Number of Transformer encoder layers used in each zone encoder (0 disables it).",
    )
    parser.add_argument(
        "--transformer-heads",
        type=int,
        default=PPOSelfPlayEncoderConfig.transformer_heads,
        help="Attention heads for the optional zone Transformer encoder.",
    )
    parser.add_argument(
        "--metrics-dir",
        type=str,
        default=PPOSelfPlayEncoderConfig.metrics_dir,
        help="Directory under which per-run metric logs (episodes.csv/events.jsonl) are written. Empty to disable.",
    )
    parser.add_argument(
        "--run-name",
        type=str,
        default=None,
        help="Name for this run's metrics subdirectory (defaults to encoder_seed<seed>_<timestamp>).",
    )
    parser.add_argument(
        "--gamma", type=float, default=PPOSelfPlayEncoderConfig.gamma,
        help="Discount factor for GAE (1.0 reproduces the old no-discount behavior).",
    )
    parser.add_argument(
        "--gae-lambda", type=float, default=PPOSelfPlayEncoderConfig.gae_lambda,
        help="GAE lambda (1.0 + gamma=1.0 reproduces the old broadcast-advantage behavior).",
    )
    parser.add_argument(
        "--fixed-opponent", choices=["aggro"], default=None,
        help="Train against a fixed opponent instead of self-play (e.g. 'aggro' = AggroBot).",
    )
    parser.add_argument(
        "--aggro-eval-games", type=int, default=PPOSelfPlayEncoderConfig.aggro_eval_games,
        help="If >0, evaluate win-rate vs the fixed AggroBot baseline at each checkpoint.",
    )
    parser.add_argument(
        "--critic-warmup-updates", type=int, default=PPOSelfPlayEncoderConfig.critic_warmup_updates,
        help="Train only the value head for the first N PPO updates (stabilizes a warm-started policy).",
    )
    parser.add_argument(
        "--kl-coef", type=float, default=PPOSelfPlayEncoderConfig.kl_coef,
        help="Weight on a KL(reference||current) anchor that keeps the policy near its warm-start.",
    )
    parser.add_argument(
        "--kl-anchor", type=str, default=None,
        help="Checkpoint the KL anchor pulls toward (defaults to --resume-from, e.g. the BC warm-start).",
    )
    parser.add_argument(
        "--decision-point-mode",
        action="store_true",
        help="Auto-pass forced NEUTRAL priority windows (collapses the ~86%% pass-priority steps; "
             "required for the instant-timing study so horizons stay short).",
    )
    parser.add_argument(
        "--scenario",
        choices=["mirror", "timing", "mirror_timing", "mirror_timing_transfer", "trick_gate", "trick_gate_multi", "trick_gate_mixed", "race_read", "race_read_mf"],
        default=PPOSelfPlayEncoderConfig.scenario,
        help="Self-play scenario: 'mirror' (legacy mono-red mirror, no instants), 'timing' "
             "(asymmetric Tempo vs Aggro), 'mirror_timing' (symmetric mono-red mirror WITH "
             "Lightning Bolt + Combat Trick instants — ~50%% baseline + real timing decisions), "
             "or 'trick_gate' (forced-timing puzzle; only winning line is the pre-confirm pump; "
             "train with --fixed-opponent aggro).",
    )
    parser.add_argument(
        "--name-blind",
        action="store_true",
        help="NAME-BLIND cards: drop the name-keyed card embedding so cards are seen purely "
             "by what they DO (effect signature + stats + targets + ownership). Forces the "
             "agent to read effects, not memorize card identities (intuition transfer).",
    )
    parser.add_argument(
        "--board-pool",
        action="store_true",
        help="Pool each board's per-card functional features into the decision context so "
             "the policy can SEE the board (not just life/mana). The net learns what to read "
             "(no life_diff/clock hardcode) — minimal fix for the board-blind decision gap.",
    )
    parser.add_argument(
        "--bptt",
        action="store_true",
        help="Truncated BPTT: re-run encoder+LSTM over each episode sequence in the update "
             "(trains the ENCODER, which is otherwise frozen at init, and backprops through "
             "the recurrence). Slower per update; the principled learning-side fix.",
    )
    parser.add_argument(
        "--main-only-instants",
        action="store_true",
        help="MAIN_ONLY ablation arm (step 5): suppress off-turn instant casts so instants "
             "degrade to sorcery speed (the control that cannot time interaction). Default off "
             "= RESPONSE_WINDOWS treatment arm.",
    )
    parser.add_argument(
        "--race-curriculum",
        action="store_true",
        help="|B| difficulty curriculum for race_read/race_read_mf: anneal the board |B| floor "
             "from --race-b-start down to 1 (full set) over the first --race-curriculum-frac of "
             "this run's episodes. Starts on lopsided, unambiguous boards; ends on the pivotal "
             "|B|=1 reads. Role 50/50 is kept at every difficulty.",
    )
    parser.add_argument("--race-b-start", type=int, default=PPOSelfPlayEncoderConfig.race_b_start,
                        help="Initial |B| floor for the race curriculum (default 4).")
    parser.add_argument("--race-curriculum-frac", type=float,
                        default=PPOSelfPlayEncoderConfig.race_curriculum_frac,
                        help="Fraction of this run's episodes over which the |B| floor anneals to 1.")
    args = parser.parse_args()

    total_opponent_prob = args.last_opponent_prob + args.random_opponent_prob
    if total_opponent_prob > 1.0 + 1e-6:
        parser.error("The sum of --last-opponent-prob and --random-opponent-prob must be <= 1.0")

    config = PPOSelfPlayEncoderConfig(
        episodes=args.episodes,
        learning_rate=args.learning_rate,
        clip_range=args.clip_range,
        ppo_epochs=args.ppo_epochs,
        update_every=args.update_every,
        min_batch_size=args.min_batch_size,
        checkpoint_interval=args.checkpoint_interval,
        evaluation_games=args.evaluation_games,
        seed=args.seed,
        resume_from=args.resume_from,
        env_seed=args.env_seed,
        randomize_env=args.randomize_env,
        mirror_draws=args.mirror_draws,
        epsilon=args.epsilon,
        epsilon_start=args.epsilon_start,
        epsilon_decay_episodes=args.epsilon_decay_episodes,
        last_checkpoint_opponent_prob=args.last_opponent_prob,
        random_checkpoint_opponent_prob=args.random_opponent_prob,
        card_embedding_dim=args.card_embedding_dim,
        zone_embedding_dim=args.zone_embedding_dim,
        use_zone_cache=args.use_zone_cache,
        use_epsilon=not args.disable_epsilon,
        transformer_layers=args.transformer_layers,
        transformer_heads=args.transformer_heads,
        metrics_dir=(args.metrics_dir or None),
        run_name=args.run_name,
        gamma=args.gamma,
        gae_lambda=args.gae_lambda,
        fixed_opponent=args.fixed_opponent,
        aggro_eval_games=args.aggro_eval_games,
        critic_warmup_updates=args.critic_warmup_updates,
        kl_coef=args.kl_coef,
        kl_anchor=args.kl_anchor,
        decision_point_mode=args.decision_point_mode,
        scenario=args.scenario,
        use_name_embedding=not args.name_blind,
        board_pool=args.board_pool,
        bptt=args.bptt,
        main_only_instants=args.main_only_instants,
        race_curriculum=args.race_curriculum,
        race_b_start=args.race_b_start,
        race_curriculum_frac=args.race_curriculum_frac,
    )
    train_self_play(config)


if __name__ == "__main__":
    main()
