"""PPO self-play training with an LSTM policy for Forge2P with imitation learning support."""

from __future__ import annotations

import argparse
import json
import math
import os
import random
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

import torch
from torch import Tensor, nn
from torch.distributions import Categorical

from .rl_self_play import DEVICE, SelfPlayEnv, compute_epsilon, encode_action, extract_features


@dataclass
class PPOSelfPlayConfig:
    """Configuration for PPO-based self-play training."""

    episodes: int = 600
    learning_rate: float = 3e-4
    clip_range: float = 0.2
    value_coef: float = 0.5
    entropy_coef: float = 0.01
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
    imitation_data: List[str] = field(default_factory=list)
    imitation_limit: Optional[int] = None
    imitation_epochs: int = 0
    imitation_batch_size: int = 32
    imitation_include_auto: bool = False
    imitation_mix_prob: float = 0.0


class RecurrentPPOPolicy(nn.Module):
    """LSTM-based actor-critic used by PPO."""

    def __init__(self, obs_dim: int, action_dim: int, hidden: int = 64, lstm_hidden: int = 128) -> None:
        super().__init__()
        self.obs_encoder = nn.Sequential(
            nn.Linear(obs_dim, hidden),
            nn.ReLU(),
            nn.Linear(hidden, hidden),
            nn.ReLU(),
        )
        self.action_encoder = nn.Sequential(
            nn.Linear(action_dim, hidden),
            nn.ReLU(),
        )
        self.core = nn.LSTMCell(hidden, lstm_hidden)
        self.policy_head = nn.Linear(lstm_hidden + hidden, 1)
        self.value_head = nn.Linear(lstm_hidden, 1)
        self.lstm_hidden = lstm_hidden
        self.action_hidden = hidden

    def initial_state(self, batch_size: int = 1, device: Optional[torch.device] = None) -> Tuple[Tensor, Tensor]:
        device = device or next(self.parameters()).device
        h = torch.zeros(batch_size, self.lstm_hidden, device=device)
        c = torch.zeros(batch_size, self.lstm_hidden, device=device)
        return h, c

    def _score_actions(self, hidden: Tensor, action_embeddings: Tensor) -> Tensor:
        hidden_state = hidden.squeeze(0)
        act_emb = self.action_encoder(action_embeddings)
        hidden_expanded = hidden_state.unsqueeze(0).expand(act_emb.size(0), -1)
        logits = self.policy_head(torch.cat([hidden_expanded, act_emb], dim=-1)).squeeze(-1)
        return logits

    def forward(
        self,
        obs: Tensor,
        state: Tuple[Tensor, Tensor],
        action_embeddings: Tensor,
    ) -> Tuple[Tensor, Tensor, Tensor, Tuple[Tensor, Tensor]]:
        if obs.dim() == 1:
            obs = obs.unsqueeze(0)
        obs_emb = self.obs_encoder(obs)
        h, c = self.core(obs_emb, state)
        value = self.value_head(h).squeeze(-1)
        logits = self._score_actions(h, action_embeddings)
        return logits, value.squeeze(0), action_embeddings, (h, c)

    def act(
        self,
        obs: Tensor,
        legal_actions: Sequence[str],
        state: Tuple[Tensor, Tensor],
        game,
        acting_player: int,
        epsilon: float = 0.0,
        deterministic: bool = False,
    ) -> Tuple[str, int, Tensor, Tensor, Tuple[Tensor, Tensor], Tensor]:
        action_feats = torch.stack(
            [encode_action(action, game, acting_player) for action in legal_actions]
        ).to(obs.device)
        logits, value, _, next_state = self.forward(obs, state, action_feats)
        log_probs = torch.log_softmax(logits, dim=0)
        if deterministic:
            idx_tensor = torch.argmax(logits)
            selected_log_prob = log_probs[idx_tensor]
        else:
            use_random = epsilon > 0.0 and random.random() < epsilon
            if use_random:
                idx_tensor = torch.randint(logits.size(0), (1,), device=logits.device)
                selected_log_prob = log_probs[idx_tensor]
            else:
                probs = torch.softmax(logits, dim=0)
                distribution = Categorical(probs)
                idx_tensor = distribution.sample()
                selected_log_prob = distribution.log_prob(idx_tensor)
        idx_value = int(idx_tensor.item())
        if selected_log_prob.dim() > 0:
            selected_log_prob = selected_log_prob.squeeze()
        return (
            legal_actions[idx_value],
            idx_value,
            selected_log_prob,
            value,
            next_state,
            action_feats,
        )

    def evaluate(
        self,
        obs: Tensor,
        state: Tuple[Tensor, Tensor],
        action_embeddings: Tensor,
    ) -> Tuple[Tensor, Tensor]:
        logits, value, _, _ = self.forward(obs, state, action_embeddings)
        return logits, value


@dataclass
class Transition:
    obs: Tensor
    action_feats: Tensor
    action_index: int
    log_prob: float
    value: float
    actor: int
    state_h: Tensor
    state_c: Tensor
    outcome: float = 0.0


@dataclass
class ImitationSample:
    obs: Tensor
    action_feats: Tensor
    state_h: Tensor
    state_c: Tensor
    target_index: int
    actor: int


@dataclass
class ImitationTrajectory:
    seed: int
    steps: List[Dict[str, object]]
    source: str


def _load_policy_state(
    path: str,
    policy: RecurrentPPOPolicy,
    optimizer: Optional[torch.optim.Optimizer] = None,
) -> int:
    state = torch.load(path, map_location=DEVICE)
    if isinstance(state, dict) and "policy_state" in state:
        policy.load_state_dict(state["policy_state"])
        if optimizer is not None and "optimizer_state" in state:
            optimizer.load_state_dict(state["optimizer_state"])
        return int(state.get("episode", 0))
    policy.load_state_dict(state)
    return 0


def _iter_imitation_files(paths: Sequence[str]) -> Iterable[Path]:
    for entry in paths:
        path = Path(entry).expanduser()
        if path.is_dir():
            # Deterministic ordering for reproducibility.
            for candidate in sorted(path.glob("*.json")):
                if candidate.is_file():
                    yield candidate
            for candidate in sorted(path.glob("*.jsonl")):
                if candidate.is_file():
                    yield candidate
        elif path.is_file():
            yield path


def _load_imitation_trajectories(paths: Sequence[str], limit: Optional[int]) -> List[ImitationTrajectory]:
    trajectories: List[ImitationTrajectory] = []
    for file_path in _iter_imitation_files(paths):
        try:
            text = file_path.read_text(encoding="utf-8")
        except OSError as exc:  # pragma: no cover - filesystem errors
            print(f"Warning: unable to read imitation file {file_path}: {exc}")
            continue
        records: List[Dict[str, object]]
        if file_path.suffix.lower() == ".jsonl":
            records = []
            for line in text.splitlines():
                stripped = line.strip()
                if not stripped:
                    continue
                try:
                    records.append(json.loads(stripped))
                except json.JSONDecodeError as exc:
                    print(f"Warning: skipping malformed JSON line in {file_path}: {exc}")
        else:
            try:
                data = json.loads(text or "{}")
            except json.JSONDecodeError as exc:
                print(f"Warning: unable to parse {file_path}: {exc}")
                continue
            if isinstance(data, dict):
                records = [data]
            elif isinstance(data, list):
                records = [item for item in data if isinstance(item, dict)]
            else:
                print(f"Warning: unsupported JSON root in {file_path}; expected object or array.")
                continue
        for record in records:
            steps = record.get("steps")
            if steps is None:
                steps = record.get("trajectory")
            if not isinstance(steps, list) or not steps:
                continue
            seed = int(record.get("seed", 0))
            trajectories.append(
                ImitationTrajectory(
                    seed=seed,
                    steps=steps,
                    source=f"{file_path}",
                )
            )
            if limit is not None and len(trajectories) >= limit:
                return trajectories[:limit]
    return trajectories


def _collect_imitation_samples(
    policy: RecurrentPPOPolicy,
    cfg: PPOSelfPlayConfig,
    trajectories: Sequence[ImitationTrajectory],
    include_auto: bool,
) -> List[ImitationSample]:
    samples: List[ImitationSample] = []
    policy.eval()
    for trajectory in trajectories:
        env = SelfPlayEnv(
            seed=trajectory.seed,
            alternate_starting_player=cfg.randomize_env,
            mirror_draws=cfg.mirror_draws,
        )
        observation, info = env.reset(seed=trajectory.seed)
        hidden_states: Dict[int, Tuple[Tensor, Tensor]] = {
            player.player_id: policy.initial_state(device=DEVICE) for player in env.game.players
        }
        try:
            for step_index, step in enumerate(trajectory.steps):
                legal_actions = list(info.get("legal_actions", []))
                if not legal_actions:
                    raise ValueError("Trajectory reached a state with no legal actions")
                action = step.get("action")
                if not isinstance(action, str):
                    raise ValueError("Trajectory step missing action string")
                if action not in legal_actions:
                    raise ValueError(
                        f"Action '{action}' not legal at step {step_index} in {trajectory.source}; legal: {legal_actions}"
                    )
                acting_player = env.game.priority_player.player_id
                state = hidden_states.setdefault(acting_player, policy.initial_state(device=DEVICE))
                obs_tensor = extract_features(observation, env.game).to(DEVICE)
                action_feats = torch.stack(
                    [encode_action(candidate, env.game, acting_player) for candidate in legal_actions]
                ).to(DEVICE)
                should_record = include_auto or bool(step.get("is_human", True))
                if should_record:
                    target_index = legal_actions.index(action)
                    samples.append(
                        ImitationSample(
                            obs=obs_tensor.detach().cpu(),
                            action_feats=action_feats.detach().cpu(),
                            state_h=state[0].detach().cpu(),
                            state_c=state[1].detach().cpu(),
                            target_index=target_index,
                            actor=acting_player,
                        )
                    )
                with torch.no_grad():
                    _, _, _, next_state = policy.forward(obs_tensor, state, action_feats)
                hidden_states[acting_player] = (next_state[0].detach(), next_state[1].detach())
                observation, _, terminated, truncated, info = env.step(action)
                if terminated or truncated:
                    break
        except ValueError as exc:
            print(f"Warning: skipping imitation trajectory {trajectory.source}: {exc}")
        finally:
            env.close()
    return samples


def _imitation_update(
    policy: RecurrentPPOPolicy,
    optimizer: torch.optim.Optimizer,
    samples: Sequence[ImitationSample],
    batch_size: int,
    epochs: int,
    max_grad_norm: float,
) -> float:
    if not samples:
        return 0.0
    # Ensure batch size is valid even for tiny datasets.
    effective_batch = max(1, min(batch_size, len(samples)))
    criterion = nn.CrossEntropyLoss()
    total_loss = 0.0
    total_batches = 0
    policy.train()
    samples_list = list(samples)
    for _ in range(max(1, epochs)):
        random.shuffle(samples_list)
        for start in range(0, len(samples_list), effective_batch):
            batch = samples_list[start : start + effective_batch]
            optimizer.zero_grad()
            losses: List[Tensor] = []
            for sample in batch:
                obs = sample.obs.to(DEVICE)
                state = (sample.state_h.to(DEVICE), sample.state_c.to(DEVICE))
                action_feats = sample.action_feats.to(DEVICE)
                logits, _ = policy.evaluate(obs, state, action_feats)
                target = torch.tensor([sample.target_index], dtype=torch.long, device=DEVICE)
                losses.append(criterion(logits.unsqueeze(0), target))
            batch_loss = torch.stack(losses).mean()
            batch_loss.backward()
            torch.nn.utils.clip_grad_norm_(policy.parameters(), max_grad_norm)
            optimizer.step()
            total_loss += float(batch_loss.detach().cpu())
            total_batches += 1
    policy.eval()
    return total_loss / max(1, total_batches)


def run_episode(
    env: SelfPlayEnv,
    policy: RecurrentPPOPolicy,
    opponent_policy: Optional[RecurrentPPOPolicy] = None,
    deterministic: bool = False,
    epsilon: float = 0.0,
    episode_seed: Optional[int] = None,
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
        obs_tensor = extract_features(observation, env.game).to(DEVICE)
        legal_actions = list(info["legal_actions"])
        acting_player = env.game.priority_player.player_id
        use_opponent = opponent_policy is not None and acting_player != agent_id
        acting_policy = opponent_policy if use_opponent else policy
        hidden_pool = hidden_opponent if use_opponent else hidden_agent
        state = hidden_pool.get(acting_player)
        if state is None:
            state = acting_policy.initial_state(device=DEVICE)
        if use_opponent:
            with torch.no_grad():
                action, _, _, _, next_state, _ = acting_policy.act(
                    obs_tensor,
                    legal_actions,
                    state,
                    env.game,
                    acting_player,
                    epsilon=0.0,
                    deterministic=deterministic,
                )
            action_index = -1
            log_prob = torch.tensor(0.0)
            value = torch.tensor(0.0)
            action_feats = None
        else:
            action, action_index, log_prob, value, next_state, action_feats = policy.act(
                obs_tensor,
                legal_actions,
                state,
                env.game,
                acting_player,
                epsilon=epsilon,
                deterministic=deterministic,
            )
        hidden_pool[acting_player] = next_state
        new_observation, reward, terminated, truncated, info = env.step(action)
        if not use_opponent:
            transitions.append(
                Transition(
                    obs=obs_tensor.detach().cpu(),
                    action_feats=action_feats.detach().cpu(),
                    action_index=action_index,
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
    for transition in transitions:
        transition.outcome = 1.0 if transition.actor == winner else -1.0
    return transitions, winner


def calculate_advantages(
    transitions: List[Transition],
    normalize: bool,
) -> Tuple[Tensor, Tensor, Tensor]:
    if not transitions:
        raise ValueError("No transitions to compute advantages from")
    returns = torch.tensor([t.outcome for t in transitions], dtype=torch.float32, device=DEVICE)
    values = torch.tensor([t.value for t in transitions], dtype=torch.float32, device=DEVICE)
    advantages = returns - values
    if normalize:
        advantages = (advantages - advantages.mean()) / (advantages.std(unbiased=False) + 1e-8)
    old_log_probs = torch.tensor([t.log_prob for t in transitions], dtype=torch.float32, device=DEVICE)
    return advantages, returns, old_log_probs


def ppo_update(
    policy: RecurrentPPOPolicy,
    optimizer: torch.optim.Optimizer,
    transitions: List[Transition],
    config: PPOSelfPlayConfig,
) -> float:
    policy.train()
    advantages, returns, old_log_probs = calculate_advantages(transitions, config.advantage_normalization)
    total_loss = 0.0
    for epoch in range(config.ppo_epochs):
        losses: List[Tensor] = []
        for idx, transition in enumerate(transitions):
            obs = transition.obs.to(DEVICE)
            state = (
                transition.state_h.to(DEVICE),
                transition.state_c.to(DEVICE),
            )
            action_feats = transition.action_feats.to(DEVICE)
            logits, value = policy.evaluate(obs, state, action_feats)
            log_probs = torch.log_softmax(logits, dim=0)
            entropy = -(torch.softmax(logits, dim=0) * log_probs).sum()
            log_prob = log_probs[transition.action_index]
            ratio = torch.exp(log_prob - old_log_probs[idx])
            advantage = advantages[idx]
            clipped_ratio = torch.clamp(ratio, 1.0 - config.clip_range, 1.0 + config.clip_range)
            policy_loss = -torch.min(ratio * advantage, clipped_ratio * advantage)
            value_loss = 0.5 * (value - returns[idx]).pow(2)
            loss = policy_loss + config.value_coef * value_loss - config.entropy_coef * entropy
            losses.append(loss)
        batch_loss = torch.stack(losses).mean()
        optimizer.zero_grad()
        batch_loss.backward()
        torch.nn.utils.clip_grad_norm_(policy.parameters(), config.max_grad_norm)
        optimizer.step()
        total_loss += float(batch_loss.detach().cpu())
    policy.eval()
    return total_loss / max(1, config.ppo_epochs)


def evaluate_head_to_head(
    policy_new: RecurrentPPOPolicy,
    policy_old: RecurrentPPOPolicy,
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
            legal_actions = list(info["legal_actions"])
            obs_tensor = extract_features(observation, env.game).to(DEVICE)
            if acting_player == new_player_id:
                policy_eval = policy_new
                states = states_new
            else:
                policy_eval = policy_old
                states = states_old
            with torch.no_grad():
                action, action_index, _, _, next_state, _ = policy_eval.act(
                    obs_tensor,
                    legal_actions,
                    states[acting_player],
                    env.game,
                    acting_player,
                    deterministic=True,
                )
            states[acting_player] = next_state
            observation, reward, terminated, truncated, info = env.step(action)
            done = terminated or truncated
        if env.game.winner == new_player_id:
            wins += 1
    env.close()
    return wins / episodes


def train_self_play(config: Optional[PPOSelfPlayConfig] = None) -> None:
    cfg = config or PPOSelfPlayConfig()
    random.seed(cfg.seed)
    torch.manual_seed(cfg.seed)
    env_seed = cfg.env_seed if cfg.env_seed is not None else cfg.seed
    env = SelfPlayEnv(
        seed=env_seed,
        alternate_starting_player=cfg.randomize_env,
        mirror_draws=cfg.mirror_draws,
    )
    obs_sample, info_sample = env.reset()
    obs_dim = extract_features(obs_sample, env.game).numel()
    action_dim = encode_action(
        info_sample["legal_actions"][0],
        env.game,
        env.game.priority_player.player_id,
    ).numel()
    policy = RecurrentPPOPolicy(obs_dim, action_dim).to(DEVICE)
    optimizer = torch.optim.Adam(policy.parameters(), lr=cfg.learning_rate)

    imitation_trajectories: List[ImitationTrajectory] = []
    imitation_samples_cache: List[ImitationSample] = []
    if cfg.imitation_data:
        imitation_trajectories = _load_imitation_trajectories(cfg.imitation_data, cfg.imitation_limit)
        if imitation_trajectories:
            print(
                f"Loaded {len(imitation_trajectories)} imitation trajectories from provided paths."
            )
            if cfg.imitation_epochs > 0:
                for epoch_idx in range(cfg.imitation_epochs):
                    samples = _collect_imitation_samples(
                        policy,
                        cfg,
                        imitation_trajectories,
                        include_auto=cfg.imitation_include_auto,
                    )
                    if not samples:
                        print("Warning: no imitation samples extracted; skipping further imitation pretraining.")
                        break
                    il_loss = _imitation_update(
                        policy,
                        optimizer,
                        samples,
                        batch_size=cfg.imitation_batch_size,
                        epochs=1,
                        max_grad_norm=cfg.max_grad_norm,
                    )
                    print(
                        f"Imitation epoch {epoch_idx + 1}/{cfg.imitation_epochs} | loss {il_loss:.4f} | samples {len(samples)}"
                    )
                if cfg.imitation_mix_prob > 0.0:
                    imitation_samples_cache = _collect_imitation_samples(
                        policy,
                        cfg,
                        imitation_trajectories,
                        include_auto=cfg.imitation_include_auto,
                    )
            elif cfg.imitation_mix_prob > 0.0:
                imitation_samples_cache = _collect_imitation_samples(
                    policy,
                    cfg,
                    imitation_trajectories,
                    include_auto=cfg.imitation_include_auto,
                )
        else:
            print("Warning: imitation data paths provided but no trajectories were found.")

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
    win_history: List[float] = []
    checkpoint_interval = max(1, cfg.checkpoint_interval)
    last_il_mix_loss: Optional[float] = None

    for episode in range(start_episode + 1, cfg.episodes + 1):
        if cfg.imitation_mix_prob > 0.0 and imitation_samples_cache:
            if random.random() < cfg.imitation_mix_prob:
                subset_size = min(len(imitation_samples_cache), cfg.imitation_batch_size)
                subset = random.sample(imitation_samples_cache, subset_size)
                last_il_mix_loss = _imitation_update(
                    policy,
                    optimizer,
                    subset,
                    batch_size=subset_size,
                    epochs=1,
                    max_grad_norm=cfg.max_grad_norm,
                )
        episode_seed = None
        if cfg.randomize_env:
            episode_seed = random.randint(0, 2**31 - 1)
        epsilon_value = compute_epsilon(cfg, episode)
        opponent_policy: Optional[RecurrentPPOPolicy] = None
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
            opponent_policy = RecurrentPPOPolicy(obs_dim, action_dim).to(DEVICE)
            _load_policy_state(opponent_path, opponent_policy)
            opponent_policy.eval()

        transitions, winner = run_episode(
            env,
            policy,
            opponent_policy=opponent_policy,
            epsilon=epsilon_value,
            episode_seed=episode_seed,
        )
        buffer.extend(transitions)
        win_history.append(1.0 if winner == env.game.players[0].player_id else 0.0)

        if len(buffer) >= cfg.min_batch_size or episode % cfg.update_every == 0:
            loss_value = ppo_update(policy, optimizer, buffer, cfg)
            buffer.clear()
        else:
            loss_value = float("nan")

        if episode % 50 == 0:
            recent = win_history[-50:]
            if recent:
                avg_win = sum(recent) / len(recent)
                printable_loss = f"{loss_value:.3f}" if not math.isnan(loss_value) else "n/a"
                extra = ""
                if last_il_mix_loss is not None:
                    extra = f" | IL {last_il_mix_loss:.3f}"
                print(
                    f"Episode {episode:04d} | Loss {printable_loss} | Recent win% {avg_win:.2%}"
                    f" | Eps {epsilon_value:.3f}{extra}"
                )

        if episode % checkpoint_interval == 0 or episode == cfg.episodes:
            checkpoint_path = f"self_play_policy_ppo_lstm_ep{episode:04d}.pt"
            checkpoint_payload = {
                "episode": episode,
                "policy_state": policy.state_dict(),
                "optimizer_state": optimizer.state_dict(),
                "config": asdict(cfg),
            }
            torch.save(checkpoint_payload, checkpoint_path)
            print(f"Checkpoint saved to {checkpoint_path}")
            if previous_checkpoint_path is not None and cfg.evaluation_games > 0:
                py_state = random.getstate()
                torch_state = torch.get_rng_state()
                cuda_states = torch.cuda.get_rng_state_all() if torch.cuda.is_available() else None

                current_eval = RecurrentPPOPolicy(obs_dim, action_dim).to(DEVICE)
                _load_policy_state(checkpoint_path, current_eval)
                current_eval.eval()
                previous_eval = RecurrentPPOPolicy(obs_dim, action_dim).to(DEVICE)
                _load_policy_state(previous_checkpoint_path, previous_eval)
                previous_eval.eval()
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
        "config": asdict(cfg),
    }
    torch.save(final_payload, "self_play_policy_ppo_lstm.pt")
    print("Training complete. Policy parameters saved to self_play_policy_ppo_lstm.pt")
    env.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Train the Forge 2P self-play policy with PPO and an LSTM core.")
    parser.add_argument("--episodes", type=int, default=PPOSelfPlayConfig.episodes, help="Episodes to train.")
    parser.add_argument(
        "--learning-rate", type=float, default=PPOSelfPlayConfig.learning_rate, help="Optimizer learning rate."
    )
    parser.add_argument(
        "--clip-range", type=float, default=PPOSelfPlayConfig.clip_range, help="PPO clipping coefficient."
    )
    parser.add_argument(
        "--ppo-epochs", type=int, default=PPOSelfPlayConfig.ppo_epochs, help="Gradient epochs per update."
    )
    parser.add_argument(
        "--update-every", type=int, default=PPOSelfPlayConfig.update_every, help="Episodes between PPO updates."
    )
    parser.add_argument(
        "--min-batch-size",
        type=int,
        default=PPOSelfPlayConfig.min_batch_size,
        help="Minimum transitions for an update batch.",
    )
    parser.add_argument(
        "--checkpoint-interval",
        type=int,
        default=PPOSelfPlayConfig.checkpoint_interval,
        help="Episodes between checkpoint saves.",
    )
    parser.add_argument(
        "--evaluation-games",
        type=int,
        default=PPOSelfPlayConfig.evaluation_games,
        help="Head-to-head games per checkpoint.",
    )
    parser.add_argument("--seed", type=int, default=PPOSelfPlayConfig.seed, help="Base random seed.")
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
        "--imitation-data",
        action="append",
        default=None,
        help="Path to JSON/JSONL trajectory files or directories (repeatable).",
    )
    parser.add_argument(
        "--imitation-limit",
        type=int,
        default=None,
        help="Maximum number of imitation trajectories to load.",
    )
    parser.add_argument(
        "--imitation-epochs",
        type=int,
        default=0,
        help="Number of imitation passes to run before PPO self-play training.",
    )
    parser.add_argument(
        "--imitation-batch-size",
        type=int,
        default=32,
        help="Batch size to use for imitation updates.",
    )
    parser.add_argument(
        "--imitation-include-auto",
        action="store_true",
        help="Include auto-play (non-human) steps when constructing imitation samples.",
    )
    parser.add_argument(
        "--imitation-mix-prob",
        type=float,
        default=0.0,
        help="Probability of injecting an imitation minibatch during each self-play episode.",
    )
    parser.add_argument(
        "--last-opponent-prob",
        type=float,
        default=PPOSelfPlayConfig.last_checkpoint_opponent_prob,
        help="Probability of facing the most recent saved checkpoint instead of pure self-play.",
    )
    parser.add_argument(
        "--random-opponent-prob",
        type=float,
        default=PPOSelfPlayConfig.random_checkpoint_opponent_prob,
        help="Probability of facing a checkpoint sampled uniformly from the older checkpoint history.",
    )
    parser.add_argument(
        "--epsilon",
        type=float,
        default=PPOSelfPlayConfig.epsilon,
        help="Minimum epsilon after decay for exploration during training.",
    )
    parser.add_argument(
        "--epsilon-start",
        type=float,
        default=PPOSelfPlayConfig.epsilon_start,
        help="Initial epsilon value before decay.",
    )
    parser.add_argument(
        "--epsilon-decay-episodes",
        type=int,
        default=PPOSelfPlayConfig.epsilon_decay_episodes,
        help="Episodes over which epsilon decays linearly (defaults to total episodes).",
    )
    args = parser.parse_args()

    total_opponent_prob = args.last_opponent_prob + args.random_opponent_prob
    if total_opponent_prob > 1.0 + 1e-6:
        parser.error("The sum of --last-opponent-prob and --random-opponent-prob must be <= 1.0")

    config = PPOSelfPlayConfig(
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
        imitation_data=args.imitation_data or [],
        imitation_limit=args.imitation_limit,
        imitation_epochs=args.imitation_epochs,
        imitation_batch_size=args.imitation_batch_size,
        imitation_include_auto=args.imitation_include_auto,
        imitation_mix_prob=args.imitation_mix_prob,
    )
    train_self_play(config)


if __name__ == "__main__":
    main()
