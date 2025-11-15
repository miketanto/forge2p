"""PPO self-play training with an LSTM policy for Forge2P."""

from __future__ import annotations

import argparse
import math
import os
import random
from dataclasses import asdict, dataclass
from typing import Dict, List, Optional, Sequence, Tuple

import torch
from torch import Tensor, nn
from torch.distributions import Categorical

from .rl_self_play import DEVICE, SelfPlayEnv, encode_action, extract_features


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
        deterministic: bool = False,
    ) -> Tuple[str, int, Tensor, Tensor, Tuple[Tensor, Tensor], Tensor]:
        action_feats = torch.stack([encode_action(action) for action in legal_actions]).to(obs.device)
        logits, value, _, next_state = self.forward(obs, state, action_feats)
        log_probs = torch.log_softmax(logits, dim=0)
        if deterministic:
            idx = torch.argmax(log_probs)
        else:
            probs = torch.softmax(logits, dim=0)
            distribution = Categorical(probs)
            idx = distribution.sample()
        return (
            legal_actions[int(idx.item())],
            int(idx.item()),
            log_probs[idx],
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


def run_episode(env: SelfPlayEnv, policy: RecurrentPPOPolicy, deterministic: bool = False) -> Tuple[List[Transition], int]:
    observation, info = env.reset()
    transitions: List[Transition] = []
    hidden_states: Dict[int, Tuple[Tensor, Tensor]] = {
        player.player_id: policy.initial_state(device=DEVICE) for player in env.game.players
    }
    done = False
    while not done:
        obs_tensor = extract_features(observation, env.game).to(DEVICE)
        legal_actions = list(info["legal_actions"])
        acting_player = env.game.priority_player.player_id
        state = hidden_states.setdefault(acting_player, policy.initial_state(device=DEVICE))
        action, action_index, log_prob, value, next_state, action_feats = policy.act(
            obs_tensor,
            legal_actions,
            state,
            deterministic=deterministic,
        )
        hidden_states[acting_player] = next_state
        new_observation, reward, terminated, truncated, info = env.step(action)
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
) -> float:
    if episodes <= 0:
        return 0.0
    env = SelfPlayEnv(seed=seed)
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
    env = SelfPlayEnv(seed=cfg.seed)
    obs_sample, info_sample = env.reset()
    obs_dim = extract_features(obs_sample, env.game).numel()
    action_dim = encode_action(info_sample["legal_actions"][0]).numel()
    policy = RecurrentPPOPolicy(obs_dim, action_dim).to(DEVICE)
    optimizer = torch.optim.Adam(policy.parameters(), lr=cfg.learning_rate)

    start_episode = 0
    previous_checkpoint_path: Optional[str] = None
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

    for episode in range(start_episode + 1, cfg.episodes + 1):
        transitions, winner = run_episode(env, policy)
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
                print(f"Episode {episode:04d} | Loss {printable_loss} | Recent win% {avg_win:.2%}")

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
                )
                print(
                    " "
                    f"Head-to-head win rate vs previous checkpoint over {cfg.evaluation_games} games: {head_to_head:.2%}"
                )

                random.setstate(py_state)
                torch.set_rng_state(torch_state)
                if cuda_states is not None:
                    torch.cuda.set_rng_state_all(cuda_states)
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
    args = parser.parse_args()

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
    )
    train_self_play(config)


if __name__ == "__main__":
    main()
