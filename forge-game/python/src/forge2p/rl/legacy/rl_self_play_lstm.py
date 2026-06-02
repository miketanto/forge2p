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

from .features import ObservationEncoder
from .rl_self_play import (
    DEVICE,
    SelfPlayConfig,
    SelfPlayEnv,
    _build_observation_encoder,
    _set_active_encoder,
    compute_epsilon,
    encode_action,
)

class RecurrentSelfPlayPolicy(nn.Module):
    def __init__(
        self,
        obs_dim: int,
        action_dim: int,
        encoder: ObservationEncoder | None = None,
        hidden: int = 64,
        lstm_hidden: int = 128,
    ) -> None:
        super().__init__()
        self.encoder = encoder if encoder is not None else _build_observation_encoder()
        _set_active_encoder(self.encoder)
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

    def reset_cache(self) -> None:
        if hasattr(self.encoder, "clear_cache"):
            self.encoder.clear_cache()

    def state_dict(self, destination=None, prefix: str = "", keep_vars: bool = False):  # type: ignore[override]
        state = super().state_dict(destination=destination, prefix=prefix, keep_vars=keep_vars)
        key = f"{prefix}encoder_vocab_state" if prefix else "encoder_vocab_state"
        state[key] = self.encoder.vocab.state_dict()
        return state

    def load_state_dict(self, state_dict, strict: bool = True):  # type: ignore[override]
        vocab_key = None
        for key in list(state_dict.keys()):
            if key.endswith("encoder_vocab_state"):
                vocab_key = key
                break
        vocab_state = None
        if vocab_key is not None:
            vocab_state = state_dict.pop(vocab_key)
        result = super().load_state_dict(state_dict, strict=strict)
        if vocab_state is not None:
            self.encoder.vocab.load_state_dict(vocab_state)
        _set_active_encoder(self.encoder)
        return result

    def initial_state(self, batch_size: int = 1, device: Optional[torch.device] = None) -> Tuple[Tensor, Tensor]:
        device = device or next(self.parameters()).device
        h = torch.zeros(batch_size, self.lstm_hidden, device=device)
        c = torch.zeros(batch_size, self.lstm_hidden, device=device)
        return h, c

    def encode_observation(self, observation: dict, game) -> Tensor:
        features = self.encoder(observation, game)
        return features.to(self.scorer.weight.device)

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
        observation: dict,
        legal_actions: Sequence[str],
        game,
        state: Optional[Tuple[Tensor, Tensor]] = None,
        deterministic: bool = False,
        epsilon: float = 0.0,
    ) -> Tuple[str, Tensor, Tuple[Tensor, Tensor]]:
        obs = self.encode_observation(observation, game)
        if state is None:
            state = self.initial_state(device=obs.device)
        acting_player_id = game.priority_player.player_id if game is not None else None
        action_feats = torch.stack(
            [encode_action(action, game, acting_player_id) for action in legal_actions]
        ).to(obs.device)
        logits, next_state = self.forward(obs, state, action_feats)
        log_probs = torch.log_softmax(logits, dim=0)
        if deterministic:
            idx = torch.argmax(logits).item()
            log_prob = log_probs[idx]
        else:
            use_random = epsilon > 0.0 and random.random() < epsilon
            if use_random:
                idx = int(torch.randint(logits.size(0), (1,), device=logits.device).item())
                log_prob = log_probs[idx]
            else:
                distribution = Categorical(logits=logits)
                sample = distribution.sample()
                idx = int(sample.item())
                log_prob = distribution.log_prob(sample)
        return legal_actions[idx], log_prob, next_state


def batched_reinforce_update(
    batch: Sequence[Tuple[List[Tensor], List[int], int]],
    optimizer: torch.optim.Optimizer,
    outcome_weight: float = 1.0,
) -> float:
    total_actions = sum(len(log_probs) for log_probs, _, _ in batch)
    if total_actions == 0:
        return 0.0
    loss = torch.tensor(0.0, device=DEVICE)
    for log_probs, actors, winner in batch:
        for log_prob, player_id in zip(log_probs, actors):
            outcome = outcome_weight if player_id == winner else -outcome_weight
            loss = loss - log_prob * outcome
    loss = loss / float(total_actions)
    optimizer.zero_grad()
    loss.backward()
    optimizer.step()
    return loss.detach().cpu().item()


def reinforce_update(
    log_probs: List[Tensor],
    actors: List[int],
    winner: int,
    optimizer: torch.optim.Optimizer,
    outcome_weight: float = 1.0,
) -> float:
    if not log_probs:
        return 0.0
    return batched_reinforce_update([(log_probs, actors, winner)], optimizer, outcome_weight)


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


def run_episode(
    env: SelfPlayEnv,
    policy: RecurrentSelfPlayPolicy,
    opponent_policy: Optional[RecurrentSelfPlayPolicy] = None,
    epsilon: float = 0.0,
    episode_seed: Optional[int] = None,
) -> Tuple[List[Tensor], List[int]]:
    if episode_seed is not None:
        observation, info = env.reset(seed=episode_seed)
    else:
        observation, info = env.reset()
    policy.reset_cache()
    if opponent_policy is not None:
        opponent_policy.reset_cache()
    log_probs: List[Tensor] = []
    actors: List[int] = []
    agent_id = env.game.players[0].player_id
    hidden_states_agent: Dict[int, Tuple[Tensor, Tensor]] = {
        player.player_id: policy.initial_state(device=DEVICE)
        for player in env.game.players
        if player.player_id == agent_id
    }
    hidden_states_opponent: Dict[int, Tuple[Tensor, Tensor]] = {}
    if opponent_policy is not None:
        opponent_id = next(player.player_id for player in env.game.players if player.player_id != agent_id)
        hidden_states_opponent[opponent_id] = opponent_policy.initial_state(device=DEVICE)
    done = False
    while not done:
        legal_actions = info["legal_actions"]
        acting_player = env.game.priority_player.player_id
        use_opponent = opponent_policy is not None and acting_player != agent_id
        acting_net = opponent_policy if use_opponent else policy
        hidden_pool = hidden_states_opponent if use_opponent else hidden_states_agent
        state = hidden_pool.get(acting_player)
        if state is None:
            state = acting_net.initial_state(device=DEVICE)
        if use_opponent:
            with torch.no_grad():
                action, _, next_state = acting_net.select_action(
                    observation,
                    legal_actions,
                    env.game,
                    state,
                )
        else:
            action, log_prob, next_state = acting_net.select_action(
                observation,
                legal_actions,
                env.game,
                state,
                epsilon=epsilon,
            )
        hidden_pool[acting_player] = next_state
        observation, reward, terminated, truncated, info = env.step(action)
        if not use_opponent:
            log_probs.append(log_prob)
            actors.append(acting_player)
        done = terminated or truncated
        if done:
            break
        next_player = env.game.priority_player.player_id
        next_uses_opponent = opponent_policy is not None and next_player != agent_id
        next_net = opponent_policy if next_uses_opponent else policy
        next_pool = hidden_states_opponent if next_uses_opponent else hidden_states_agent
        next_pool.setdefault(next_player, next_net.initial_state(device=DEVICE))
    return log_probs, actors


def evaluate_head_to_head(
    policy_new: RecurrentSelfPlayPolicy,
    policy_old: RecurrentSelfPlayPolicy,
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
        policy_new.reset_cache()
        policy_old.reset_cache()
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
            if acting_player == new_player_id:
                policy = policy_new
                states = states_new
            else:
                policy = policy_old
                states = states_old
            with torch.no_grad():
                action, _, next_state = policy.select_action(
                    observation,
                    legal_actions,
                    env.game,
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
    random.seed(cfg.seed)
    torch.manual_seed(cfg.seed)
    env_seed = cfg.env_seed if cfg.env_seed is not None else cfg.seed
    env = SelfPlayEnv(
        seed=env_seed,
        alternate_starting_player=cfg.randomize_env,
        mirror_draws=cfg.mirror_draws,
    )
    obs_sample, _ = env.reset()
    encoder = _build_observation_encoder(cfg.cache_zone_embeddings)
    obs_dim = encoder(obs_sample, env.game).numel()
    action_dim = encode_action("pass").numel()
    policy = RecurrentSelfPlayPolicy(obs_dim, action_dim, encoder=encoder).to(DEVICE)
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
    batch_limit = max(1, cfg.batch_size)
    batch_data: List[Tuple[List[Tensor], List[int], int]] = []
    loss_value = 0.0
    for episode in range(start_episode + 1, cfg.episodes + 1):
        opponent_policy: Optional[RecurrentSelfPlayPolicy] = None
        use_previous = (
            previous_checkpoint_path is not None
            and cfg.previous_opponent_prob > 0.0
            and random.random() < cfg.previous_opponent_prob
        )
        if use_previous:
            opponent_policy = RecurrentSelfPlayPolicy(
                obs_dim,
                action_dim,
                encoder=_build_observation_encoder(cfg.cache_zone_embeddings),
            ).to(DEVICE)
            load_policy_state(previous_checkpoint_path, opponent_policy)
            opponent_policy.eval()
        episode_seed = None
        if cfg.randomize_env:
            episode_seed = random.randint(0, 2**31 - 1)
        epsilon_value = compute_epsilon(cfg, episode)
        log_probs, actors = run_episode(
            env,
            policy,
            opponent_policy,
            epsilon=epsilon_value,
            episode_seed=episode_seed,
        )
        winner = env.game.winner or env.game.priority_player.player_id
        batch_data.append((log_probs, actors, winner))
        if len(batch_data) >= batch_limit:
            loss_value = batched_reinforce_update(batch_data, optimizer)
            batch_data.clear()
        win = 1.0 if winner == env.game.players[0].player_id else 0.0
        win_rates.append(win)
        if episode % 50 == 0:
            recent = win_rates[-50:]
            avg_win = sum(recent) / len(recent)
            print(
                f"Episode {episode:04d} | Loss {loss_value:.3f} | Recent win% {avg_win:.2%} | Eps {epsilon_value:.3f}"
            )

        if episode % checkpoint_interval == 0 or episode == cfg.episodes:
            if batch_data:
                loss_value = batched_reinforce_update(batch_data, optimizer)
                batch_data.clear()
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

                current_eval = RecurrentSelfPlayPolicy(
                    obs_dim,
                    action_dim,
                    encoder=_build_observation_encoder(cfg.cache_zone_embeddings),
                ).to(DEVICE)
                load_policy_state(checkpoint_path, current_eval)
                current_eval.eval()
                previous_eval = RecurrentSelfPlayPolicy(
                    obs_dim,
                    action_dim,
                    encoder=_build_observation_encoder(cfg.cache_zone_embeddings),
                ).to(DEVICE)
                load_policy_state(previous_checkpoint_path, previous_eval)
                previous_eval.eval()
                eval_seed = cfg.seed + episode * 17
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
        "--env-seed",
        type=int,
        default=None,
        help="Seed used to build the deterministic self-play scenario (defaults to --seed).",
    )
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
    parser.add_argument(
        "--cache-zone-embeddings",
        action="store_true",
        help="Cache per-zone card tensors to avoid recomputing unchanged embeddings each step.",
    )
    parser.add_argument(
        "--previous-opponent-prob",
        type=float,
        default=0.3,
        help="Probability of sampling the previous checkpoint as the opponent during training episodes.",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=SelfPlayConfig.batch_size,
        help="Number of episodes to accumulate before each policy update.",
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
        "--epsilon",
        type=float,
        default=SelfPlayConfig.epsilon,
        help="Minimum exploration rate after decay for epsilon-greedy sampling during training episodes.",
    )
    parser.add_argument(
        "--epsilon-start",
        type=float,
        default=SelfPlayConfig.epsilon_start,
        help="Initial epsilon value before decay.",
    )
    parser.add_argument(
        "--epsilon-decay-episodes",
        type=int,
        default=SelfPlayConfig.epsilon_decay_episodes,
        help="Episodes over which epsilon decays linearly (defaults to total episodes).",
    )
    args = parser.parse_args()

    config = SelfPlayConfig(
        episodes=args.episodes,
        learning_rate=args.learning_rate,
        seed=args.seed,
        env_seed=args.env_seed,
        checkpoint_interval=args.checkpoint_interval,
        evaluation_games=args.evaluation_games,
        resume_from=args.resume_from,
        cache_zone_embeddings=args.cache_zone_embeddings,
        previous_opponent_prob=args.previous_opponent_prob,
        batch_size=args.batch_size,
        randomize_env=args.randomize_env,
        mirror_draws=args.mirror_draws,
        epsilon=args.epsilon,
        epsilon_start=args.epsilon_start,
        epsilon_decay_episodes=args.epsilon_decay_episodes,
    )
    train_self_play(config)


if __name__ == "__main__":
    main()
