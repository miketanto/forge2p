"""Self-play training variant using an LSTM-based policy for Forge2P."""

from __future__ import annotations

import argparse
import os
import random
from dataclasses import asdict
from typing import Dict, List, Optional, Sequence, Tuple

import torch
from torch import Tensor, nn
from torch.distributions import Categorical

from .rl_self_play import SelfPlayConfig, SelfPlayEnv, encode_action, extract_features, DEVICE


class RecurrentSelfPlayPolicy(nn.Module):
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
        self.lstm_input = hidden
        self.lstm_hidden = lstm_hidden
        self.core = nn.LSTMCell(hidden, lstm_hidden)
        self.scorer = nn.Linear(lstm_hidden + hidden, 1)

    def initial_state(self, batch_size: int = 1, device: Optional[torch.device] = None) -> Tuple[Tensor, Tensor]:
        device = device or next(self.parameters()).device
        h = torch.zeros(batch_size, self.lstm_hidden, device=device)
        c = torch.zeros(batch_size, self.lstm_hidden, device=device)
        return h, c

    def forward(
        self,
        obs: Tensor,
        state: Tuple[Tensor, Tensor],
        action_embeddings: Tensor,
    ) -> Tuple[Tensor, Tuple[Tensor, Tensor]]:
        if obs.dim() == 1:
            obs = obs.unsqueeze(0)
        obs_emb = self.obs_encoder(obs)
        h, c = self.core(obs_emb, state)
        hidden = h.squeeze(0)
        act_emb = self.action_encoder(action_embeddings)
        hidden_expanded = hidden.unsqueeze(0).expand(act_emb.size(0), -1)
        logits = self.scorer(torch.cat([hidden_expanded, act_emb], dim=-1)).squeeze(-1)
        return logits, (h, c)

    def select_action(
        self,
        obs: Tensor,
        legal_actions: Sequence[str],
        state: Optional[Tuple[Tensor, Tensor]] = None,
        deterministic: bool = False,
    ) -> Tuple[str, Tensor, Tuple[Tensor, Tensor]]:
        if state is None:
            state = self.initial_state(device=obs.device)
        action_feats = torch.stack([encode_action(action) for action in legal_actions]).to(obs.device)
        logits, next_state = self.forward(obs, state, action_feats)
        if deterministic:
            idx = torch.argmax(logits)
            log_prob = torch.log_softmax(logits, dim=0)[idx]
        else:
            probs = torch.softmax(logits, dim=0)
            distribution = Categorical(probs)
            idx = distribution.sample()
            log_prob = distribution.log_prob(idx)
        return legal_actions[int(idx.item())], log_prob, next_state


def reinforce_update(
    log_probs: List[Tensor],
    actors: List[int],
    winner: int,
    optimizer: torch.optim.Optimizer,
) -> float:
    if not log_probs:
        return 0.0
    loss = torch.tensor(0.0, device=DEVICE)
    for log_prob, player_id in zip(log_probs, actors):
        outcome = 1.0 if player_id == winner else -1.0
        loss = loss - log_prob * outcome
    optimizer.zero_grad()
    loss.backward()
    optimizer.step()
    return loss.detach().cpu().item()


def load_policy_state(
    path: str,
    policy: RecurrentSelfPlayPolicy,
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


def run_episode(env: SelfPlayEnv, policy: RecurrentSelfPlayPolicy) -> Tuple[List[Tensor], List[int]]:
    observation, info = env.reset()
    log_probs: List[Tensor] = []
    actors: List[int] = []
    hidden_states: Dict[int, Tuple[Tensor, Tensor]] = {
        player.player_id: policy.initial_state(device=DEVICE) for player in env.game.players
    }
    done = False
    while not done:
        obs_tensor = extract_features(observation).to(DEVICE)
        legal_actions = info["legal_actions"]
        acting_player = env.game.priority_player.player_id
        state = hidden_states.setdefault(acting_player, policy.initial_state(device=DEVICE))
        action, log_prob, next_state = policy.select_action(obs_tensor, legal_actions, state)
        hidden_states[acting_player] = next_state
        observation, reward, terminated, truncated, info = env.step(action)
        log_probs.append(log_prob)
        actors.append(acting_player)
        done = terminated or truncated
        if done:
            break
        next_player = env.game.priority_player.player_id
        hidden_states.setdefault(next_player, policy.initial_state(device=DEVICE))
    return log_probs, actors


def evaluate_head_to_head(
    policy_new: RecurrentSelfPlayPolicy,
    policy_old: RecurrentSelfPlayPolicy,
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
            obs_tensor = extract_features(observation).to(DEVICE)
            if acting_player == new_player_id:
                policy = policy_new
                states = states_new
            else:
                policy = policy_old
                states = states_old
            with torch.no_grad():
                action, _, next_state = policy.select_action(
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


def train_self_play(config: Optional[SelfPlayConfig] = None) -> None:
    cfg = config or SelfPlayConfig()
    env = SelfPlayEnv(seed=cfg.seed)
    obs_sample, _ = env.reset()
    obs_dim = extract_features(obs_sample).numel()
    action_dim = encode_action("pass").numel()
    policy = RecurrentSelfPlayPolicy(obs_dim, action_dim).to(DEVICE)
    optimizer = torch.optim.Adam(policy.parameters(), lr=cfg.learning_rate)

    start_episode = 0
    previous_checkpoint_path: Optional[str] = None
    if cfg.resume_from:
        resume_path = cfg.resume_from
        if not os.path.exists(resume_path):
            raise FileNotFoundError(f"Checkpoint {resume_path} does not exist")
        start_episode = load_policy_state(resume_path, policy, optimizer)
        previous_checkpoint_path = resume_path
        print(f"Resuming from {resume_path} (episode {start_episode})")

    if start_episode >= cfg.episodes:
        print("Resume episode meets or exceeds configured total episodes; no training performed.")
        checkpoint = {
            "episode": start_episode,
            "policy_state": policy.state_dict(),
            "optimizer_state": optimizer.state_dict(),
            "config": asdict(cfg),
        }
        torch.save(checkpoint, "self_play_policy_lstm.pt")
        env.close()
        return

    win_rates: List[float] = []
    checkpoint_interval = max(1, cfg.checkpoint_interval)
    for episode in range(start_episode + 1, cfg.episodes + 1):
        log_probs, actors = run_episode(env, policy)
        winner = env.game.winner or env.game.priority_player.player_id
        loss_value = reinforce_update(log_probs, actors, winner, optimizer)
        win = 1.0 if winner == env.game.players[0].player_id else 0.0
        win_rates.append(win)
        if episode % 50 == 0:
            recent = win_rates[-50:]
            avg_win = sum(recent) / len(recent)
            print(f"Episode {episode:04d} | Loss {loss_value:.3f} | Recent win% {avg_win:.2%}")

        if episode % checkpoint_interval == 0 or episode == cfg.episodes:
            checkpoint_path = f"self_play_policy_lstm_ep{episode:04d}.pt"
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

                current_eval = RecurrentSelfPlayPolicy(obs_dim, action_dim).to(DEVICE)
                load_policy_state(checkpoint_path, current_eval)
                current_eval.eval()
                previous_eval = RecurrentSelfPlayPolicy(obs_dim, action_dim).to(DEVICE)
                load_policy_state(previous_checkpoint_path, previous_eval)
                previous_eval.eval()
                eval_seed = cfg.seed + episode * 17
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
    torch.save(final_payload, "self_play_policy_lstm.pt")
    print("Training complete. Policy parameters saved to self_play_policy_lstm.pt")
    env.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Train the Forge 2P self-play policy with an LSTM core.")
    parser.add_argument("--episodes", type=int, default=SelfPlayConfig.episodes, help="Total episodes to train.")
    parser.add_argument(
        "--learning-rate", type=float, default=SelfPlayConfig.learning_rate, help="Optimizer learning rate."
    )
    parser.add_argument("--seed", type=int, default=SelfPlayConfig.seed, help="Base random seed.")
    parser.add_argument(
        "--checkpoint-interval",
        type=int,
        default=SelfPlayConfig.checkpoint_interval,
        help="Episodes between checkpoint saves.",
    )
    parser.add_argument(
        "--evaluation-games",
        type=int,
        default=SelfPlayConfig.evaluation_games,
        help="Number of games for checkpoint head-to-head evaluation.",
    )
    parser.add_argument(
        "--resume-from",
        type=str,
        default=None,
        help="Path to a checkpoint to resume from.",
    )
    args = parser.parse_args()

    config = SelfPlayConfig(
        episodes=args.episodes,
        learning_rate=args.learning_rate,
        seed=args.seed,
        checkpoint_interval=args.checkpoint_interval,
        evaluation_games=args.evaluation_games,
        resume_from=args.resume_from,
    )
    train_self_play(config)


if __name__ == "__main__":
    main()
