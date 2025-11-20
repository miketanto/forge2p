"""PPO self-play trainer with an end-to-end learnable observation encoder."""

from __future__ import annotations

import argparse
import math
import os
import random
from dataclasses import asdict, dataclass
from typing import Dict, List, Optional, Sequence, Set, Tuple

import torch
from torch import Tensor, nn
from torch.distributions import Categorical

from .features import CardTemplateVocab, ObservationEncoder
from .phase import PhaseType
from .rl_self_play import DEVICE, SelfPlayEnv, compute_epsilon, encode_action


STARTING_LIFE = 20
PHASE_SEQUENCE = PhaseType.default_sequence()
ZONE_CARD_CAPACITY = {
    "HAND": 10.0,
    "BATTLEFIELD": 10.0,
    "GRAVEYARD": 20.0,
    "LIBRARY": 60.0,
}


def _build_observation_encoder(
    card_embedding_dim: int,
    zone_embedding_dim: int,
    use_zone_cache: bool,
) -> ObservationEncoder:
    vocab = CardTemplateVocab()
    return ObservationEncoder(
        vocab,
        starting_life=STARTING_LIFE,
        phase_order=PHASE_SEQUENCE,
        zone_capacities=ZONE_CARD_CAPACITY,
        card_embedding_dim=card_embedding_dim,
        zone_embedding_dim=zone_embedding_dim,
        use_zone_cache=use_zone_cache,
    )


@dataclass
class PPOSelfPlayEncoderConfig:
    """Configuration for PPO-based self-play with a learnable encoder."""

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
    card_embedding_dim: int = 32
    zone_embedding_dim: int = 64
    use_zone_cache: bool = False
    use_epsilon: bool = True


class RecurrentPPOEncoderPolicy(nn.Module):
    """LSTM-based actor-critic whose encoder parameters remain trainable."""

    def __init__(
        self,
        encoder: ObservationEncoder,
        action_dim: int,
        hidden: int = 64,
        lstm_hidden: int = 128,
    ) -> None:
        super().__init__()
        self.encoder = encoder
        self.obs_encoder = nn.Sequential(
            nn.Linear(self.encoder.output_dim, hidden),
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
        observation: dict,
        legal_actions: Sequence[str],
        game,
        state: Tuple[Tensor, Tensor],
        acting_player: int,
        epsilon: float = 0.0,
        deterministic: bool = False,
    ) -> Tuple[str, int, Tensor, Tensor, Tuple[Tensor, Tensor], Tensor]:
        obs_tensor = self.encode_observation(observation, game)
        action_feats = torch.stack(
            [encode_action(action, game, acting_player) for action in legal_actions]
        ).to(obs_tensor.device)
        logits, value, _, next_state = self.forward(obs_tensor, state, action_feats)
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
        observation: dict,
        game,
        state: Tuple[Tensor, Tensor],
        action_embeddings: Tensor,
    ) -> Tuple[Tensor, Tensor]:
        obs_tensor = self.encode_observation(observation, game)
        logits, value, _, _ = self.forward(obs_tensor, state, action_embeddings)
        return logits, value


@dataclass
class Transition:
    observation: dict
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
                    observation,
                    legal_actions,
                    env.game,
                    state,
                    acting_player,
                    epsilon=0.0,
                    deterministic=deterministic,
                )
            action_feats = None
        else:
            action, action_index, log_prob, value, next_state, action_feats = policy.act(
                observation,
                legal_actions,
                env.game,
                state,
                acting_player,
                epsilon=epsilon,
                deterministic=deterministic,
            )
        hidden_pool[acting_player] = next_state
        new_observation, _, terminated, truncated, info = env.step(action)
        if not use_opponent and action_feats is not None:
            transitions.append(
                Transition(
                    observation=observation,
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
    policy: RecurrentPPOEncoderPolicy,
    optimizer: torch.optim.Optimizer,
    transitions: List[Transition],
    config: PPOSelfPlayEncoderConfig,
) -> float:
    policy.train()
    advantages, returns, old_log_probs = calculate_advantages(transitions, config.advantage_normalization)
    total_loss = 0.0
    for _ in range(config.ppo_epochs):
        losses: List[Tensor] = []
        for idx, transition in enumerate(transitions):
            state = (
                transition.state_h.to(DEVICE),
                transition.state_c.to(DEVICE),
            )
            action_feats = transition.action_feats.to(DEVICE)
            logits, value = policy.evaluate(transition.observation, None, state, action_feats)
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
            legal_actions = list(info["legal_actions"])
            policy_eval = policy_new if acting_player == new_player_id else policy_old
            states = states_new if acting_player == new_player_id else states_old
            with torch.no_grad():
                action, _, _, _, next_state, _ = policy_eval.act(
                    observation,
                    legal_actions,
                    env.game,
                    states[acting_player],
                    acting_player,
                    epsilon=0.0,
                    deterministic=True,
                )
            states[acting_player] = next_state
            observation, _, terminated, truncated, info = env.step(action)
            done = terminated or truncated
        if env.game.winner == new_player_id:
            wins += 1
    env.close()
    return wins / episodes


def _policy_for_config(action_dim: int, cfg: PPOSelfPlayEncoderConfig) -> RecurrentPPOEncoderPolicy:
    encoder = _build_observation_encoder(cfg.card_embedding_dim, cfg.zone_embedding_dim, cfg.use_zone_cache)
    return RecurrentPPOEncoderPolicy(encoder, action_dim).to(DEVICE)


def train_self_play(config: Optional[PPOSelfPlayEncoderConfig] = None) -> None:
    cfg = config or PPOSelfPlayEncoderConfig()
    random.seed(cfg.seed)
    torch.manual_seed(cfg.seed)
    env_seed = cfg.env_seed if cfg.env_seed is not None else cfg.seed
    env = SelfPlayEnv(
        seed=env_seed,
        alternate_starting_player=cfg.randomize_env,
        mirror_draws=cfg.mirror_draws,
    )
    _, info_sample = env.reset()
    sample_action = encode_action(
        info_sample["legal_actions"][0],
        env.game,
        env.game.priority_player.player_id,
    )
    action_dim = sample_action.numel()
    policy = _policy_for_config(action_dim, cfg)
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
    win_history: List[float] = []
    checkpoint_interval = max(1, cfg.checkpoint_interval)

    for episode in range(start_episode + 1, cfg.episodes + 1):
        episode_seed = None
        if cfg.randomize_env:
            episode_seed = random.randint(0, 2**31 - 1)
        epsilon_value = compute_epsilon(cfg, episode) if cfg.use_epsilon else 0.0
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
            opponent_policy = _policy_for_config(action_dim, cfg)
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

        if len(buffer) >= cfg.min_batch_size:
            loss_value = ppo_update(policy, optimizer, buffer, cfg)
            buffer.clear()
        else:
            loss_value = float("nan")

        if episode % 50 == 0:
            recent = win_history[-50:]
            if recent:
                avg_win = sum(recent) / len(recent)
                printable_loss = f"{loss_value:.3f}" if not math.isnan(loss_value) else "n/a"
                print(
                    f"Episode {episode:04d} | Loss {printable_loss} | Recent win% {avg_win:.2%}"
                    f" | buffer len {len(buffer)}"
                )

        if episode % checkpoint_interval == 0 or episode == cfg.episodes:
            checkpoint_path = f"self_play_policy_ppo_lstm_encoder_ep{episode:04d}.pt"
            checkpoint_payload = {
                "episode": episode,
                "policy_state": policy.state_dict(),
                "optimizer_state": optimizer.state_dict(),
                "card_vocab_state": policy.encoder.vocab.state_dict(),
                "config": asdict(cfg),
            }
            torch.save(checkpoint_payload, checkpoint_path)
            print(f"Checkpoint saved to {checkpoint_path}")
            if previous_checkpoint_path is not None and cfg.evaluation_games > 0:
                py_state = random.getstate()
                torch_state = torch.get_rng_state()
                cuda_states = torch.cuda.get_rng_state_all() if torch.cuda.is_available() else None

                current_eval = _policy_for_config(action_dim, cfg)
                _load_policy_state(checkpoint_path, current_eval)
                current_eval.eval()
                previous_eval = _policy_for_config(action_dim, cfg)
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
        "card_vocab_state": policy.encoder.vocab.state_dict(),
        "config": asdict(cfg),
    }
    torch.save(final_payload, "self_play_policy_ppo_lstm_encoder.pt")
    print("Training complete. Policy parameters saved to self_play_policy_ppo_lstm_encoder.pt")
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
    )
    train_self_play(config)


if __name__ == "__main__":
    main()
