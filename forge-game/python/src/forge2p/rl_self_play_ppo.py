"""PPO self-play training with a feed-forward policy for Forge2P."""

from __future__ import annotations

import argparse
import math
import os
import random
from dataclasses import asdict, dataclass
from typing import List, Optional, Sequence, Tuple

import torch
from torch import Tensor, nn
from torch.distributions import Categorical

from .rl_self_play import DEVICE, SelfPlayEnv, compute_epsilon, encode_action, extract_features
from .rl_self_play_ppo_lstm import PPOSelfPlayConfig


class FeedForwardPPOPolicy(nn.Module):
    """Feed-forward actor-critic used by PPO."""

    def __init__(self, obs_dim: int, action_dim: int, hidden: int = 64) -> None:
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
        self.policy_head = nn.Linear(hidden * 2, 1)
        self.value_head = nn.Linear(hidden, 1)

    def forward(self, obs: Tensor, action_embeddings: Tensor) -> Tuple[Tensor, Tensor]:
        if obs.dim() == 1:
            obs = obs.unsqueeze(0)
        obs_emb = self.obs_encoder(obs)
        if obs_emb.dim() == 2:
            obs_core = obs_emb.squeeze(0)
        else:
            obs_core = obs_emb
        act_emb = self.action_encoder(action_embeddings)
        obs_expanded = obs_core.unsqueeze(0).expand(act_emb.size(0), -1)
        logits = self.policy_head(torch.cat([obs_expanded, act_emb], dim=-1)).squeeze(-1)
        value = self.value_head(obs_core).squeeze(-1)
        return logits, value

    def act(
        self,
        obs: Tensor,
        legal_actions: Sequence[str],
        game,
        acting_player: int,
        epsilon: float = 0.0,
        deterministic: bool = False,
    ) -> Tuple[str, int, Tensor, Tensor, Tensor]:
        action_feats = torch.stack(
            [encode_action(action, game, acting_player) for action in legal_actions]
        ).to(obs.device)
        logits, value = self.forward(obs, action_feats)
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
            value.squeeze(),
            action_feats.detach(),
        )

    def evaluate(self, obs: Tensor, action_embeddings: Tensor) -> Tuple[Tensor, Tensor]:
        return self.forward(obs, action_embeddings)


@dataclass
class Transition:
    obs: Tensor
    action_feats: Tensor
    action_index: int
    log_prob: float
    value: float
    actor: int
    outcome: float = 0.0


def _load_policy_state(
    path: str,
    policy: FeedForwardPPOPolicy,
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
    policy: FeedForwardPPOPolicy,
    deterministic: bool = False,
    epsilon: float = 0.0,
    episode_seed: Optional[int] = None,
) -> Tuple[List[Transition], int]:
    if episode_seed is not None:
        observation, info = env.reset(seed=episode_seed)
    else:
        observation, info = env.reset()
    transitions: List[Transition] = []
    done = False
    while not done:
        obs_tensor = extract_features(observation, env.game).to(DEVICE)
        legal_actions = list(info["legal_actions"])
        acting_player = env.game.priority_player.player_id
        action, action_index, log_prob, value, action_feats = policy.act(
            obs_tensor,
            legal_actions,
            env.game,
            acting_player,
            epsilon=epsilon,
            deterministic=deterministic,
        )
        new_observation, reward, terminated, truncated, info = env.step(action)
        transitions.append(
            Transition(
                obs=obs_tensor.detach().cpu(),
                action_feats=action_feats.detach().cpu(),
                action_index=action_index,
                log_prob=float(log_prob.detach().cpu()),
                value=float(value.detach().cpu()),
                actor=acting_player,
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
    policy: FeedForwardPPOPolicy,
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
            action_feats = transition.action_feats.to(DEVICE)
            logits, value = policy.evaluate(obs, action_feats)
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
    policy_new: FeedForwardPPOPolicy,
    policy_old: FeedForwardPPOPolicy,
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
        done = False
        while not done:
            acting_player = env.game.priority_player.player_id
            legal_actions = list(info["legal_actions"])
            obs_tensor = extract_features(observation, env.game).to(DEVICE)
            if acting_player == new_player_id:
                policy_eval = policy_new
            else:
                policy_eval = policy_old
            with torch.no_grad():
                action, _, _, _, _ = policy_eval.act(
                    obs_tensor,
                    legal_actions,
                    env.game,
                    acting_player,
                    deterministic=True,
                )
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
    policy = FeedForwardPPOPolicy(obs_dim, action_dim).to(DEVICE)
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
        episode_seed = None
        if cfg.randomize_env:
            episode_seed = random.randint(0, 2**31 - 1)
        epsilon_value = compute_epsilon(cfg, episode)
        transitions, winner = run_episode(
            env,
            policy,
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
                print(
                    f"Episode {episode:04d} | Loss {printable_loss} | Recent win% {avg_win:.2%}"
                    f" | Eps {epsilon_value:.3f}"
                )

        if episode % checkpoint_interval == 0 or episode == cfg.episodes:
            checkpoint_path = f"self_play_policy_ppo_ep{episode:04d}.pt"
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

                current_eval = FeedForwardPPOPolicy(obs_dim, action_dim).to(DEVICE)
                _load_policy_state(checkpoint_path, current_eval)
                current_eval.eval()
                previous_eval = FeedForwardPPOPolicy(obs_dim, action_dim).to(DEVICE)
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
            previous_checkpoint_path = checkpoint_path

    final_payload = {
        "episode": cfg.episodes,
        "policy_state": policy.state_dict(),
        "optimizer_state": optimizer.state_dict(),
        "config": asdict(cfg),
    }
    torch.save(final_payload, "self_play_policy_ppo.pt")
    print("Training complete. Policy parameters saved to self_play_policy_ppo.pt")
    env.close()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Train the Forge 2P self-play policy with PPO and a feed-forward network."
    )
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
    )
    train_self_play(config)


if __name__ == "__main__":
    main()
