"""Minimal self-play training example using Forge2PEnv and PyTorch."""

from __future__ import annotations

import argparse
import math
import os
import random
from dataclasses import dataclass, asdict
from typing import Iterable, List, Optional, Sequence, Tuple

import torch
from torch import Tensor, nn
from torch.distributions import Categorical

from .card import Card
from .env import Forge2PEnv
from .game import Game
from .phase import PhaseType
from .player import Player
from .zone import ZoneType


STARTING_LIFE = 20
DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")


@dataclass
class SelfPlayConfig:
    """Hyperparameters for the self-play demo."""

    episodes: int = 500
    learning_rate: float = 1e-3
    gamma: float = 1.0  # episodic win/loss signal
    seed: int = 7
    checkpoint_interval: int = 300
    evaluation_games: int = 10
    resume_from: Optional[str] = None


def _build_player(player_id: int, name: str, base_card_id: int) -> Player:
    player = Player(player_id=player_id, name=name)
    player.ensure_zones()
    library = player.zone(ZoneType.LIBRARY)
    deck_size = 40
    land_count = 15
    offset = 0
    for _ in range(land_count):
        land = Card(
            card_id=base_card_id + offset,
            name=f"Training Land {player_id}-{offset}",
            owner_id=player_id,
            types=("Land",),
            mana_production="R",
        )
        library.add(land)
        offset += 1
    for _ in range(deck_size - land_count):
        filler = Card(
            card_id=base_card_id + offset,
            name=f"Filler {player_id}-{offset}",
            owner_id=player_id,
            mana_cost="2",
            types=("Creature",),
            power=2,
            toughness=2,
        )
        library.add(filler)
        offset += 1
    return player


def _configure_opening_hand(player: Player, base_id: int) -> None:
    hand = player.zone(ZoneType.HAND)
    library = player.zone(ZoneType.LIBRARY)
    for card in list(hand):
        hand.remove(card)
        library.add(card, position=0)

    cards = [
        Card(
            card_id=base_id + 1,
            name="Mountain",
            owner_id=player.player_id,
            types=("Land",),
            mana_production="R",
        ),
        Card(
            card_id=base_id + 2,
            name="Mountain",
            owner_id=player.player_id,
            types=("Land",),
            mana_production="R",
        ),
        Card(
            card_id=base_id + 3,
            name="Goblin Guide",
            owner_id=player.player_id,
            mana_cost="R",
            types=("Creature",),
            power=2,
            toughness=2,
        ),
        Card(
            card_id=base_id + 4,
            name="Lightning Bolt",
            owner_id=player.player_id,
            mana_cost="R",
            types=("Instant",),
            target_types=("Player", "Creature"),
        ),
        Card(
            card_id=base_id + 5,
            name="Viashino Pyromancer",
            owner_id=player.player_id,
            mana_cost="R",
            types=("Creature",),
            power=2,
            toughness=1,
        ),
        Card(
            card_id=base_id + 6,
            name="Lava Axe",
            owner_id=player.player_id,
            mana_cost="3R",
            types=("Sorcery",),
        ),
    ]

    for card in cards:
        hand.add(card)


class SelfPlayEnv(Forge2PEnv):
    """Environment wrapper that resets to a deterministic red-mirror setup."""

    def __init__(self, seed: int) -> None:
        self._seed = seed
        game = self._build_game(seed)
        super().__init__(game)
        self._starting_player_index = 0

    def _build_game(self, seed: int) -> Game:
        random.seed(seed)
        torch.manual_seed(seed)
        player_a = _build_player(1, "Chandra", 10_000)
        player_b = _build_player(2, "Koth", 20_000)
        return Game([player_a, player_b], random_seed=seed)

    def reset(self, *, seed: int | None = None, options=None):  # type: ignore[override]
        actual_seed = seed if seed is not None else self._seed
        self._seed = actual_seed
        self.game = self._build_game(actual_seed)
        observation, info = super().reset(seed=actual_seed, options=options)
        self._configure_state()
        observation = self.game.serialize()
        legal_actions = self.game.legal_actions()
        self._legal_actions = legal_actions
        info = {"legal_actions": legal_actions}
        return observation, info

    def _configure_state(self) -> None:
        starting_player = self.game.players[self._starting_player_index]
        self.game.phase_handler.reset(starting_player.player_id)
        self.game._active_player_id = starting_player.player_id  # pylint: disable=protected-access
        self.game._priority_player_id = starting_player.player_id  # pylint: disable=protected-access
        self.game._set_priority(starting_player.player_id)  # pylint: disable=protected-access
        self.game._priority_passes = 0  # pylint: disable=protected-access
        self.game._land_plays_remaining = self.game.rules.lands_per_turn  # pylint: disable=protected-access
        self.game._untap_completed = False  # pylint: disable=protected-access

        for player, base in zip(self.game.players, (30_000, 40_000)):
            player.life = STARTING_LIFE
            player.mana_pool.clear()
            battlefield = player.zone(ZoneType.BATTLEFIELD)
            for permanent in list(battlefield):
                battlefield.remove(permanent)
                player.zone(ZoneType.GRAVEYARD).add(permanent)
            _configure_opening_hand(player, base)

        for player in self.game.players:
            if player.player_id != starting_player.player_id:
                player.draw(1)

        self.game.state_based_actions.check()
        while self.game.phase_handler.current_phase != PhaseType.MAIN_PRECOMBAT:
            self.game.advance_phase()
        self.game.state_based_actions.check()
        self._starting_player_index = 1 - self._starting_player_index


def extract_features(observation: dict) -> Tensor:
    active_id = observation["active_player"]
    players = observation["players"]
    active = players[active_id]
    opponent_id = next(pid for pid in players.keys() if pid != active_id)
    opponent = players[opponent_id]

    def zone_size(player_data: dict, zone_name: str) -> int:
        return len(player_data["zones"].get(zone_name, []))

    stack_size = len(observation["stack"])
    features = torch.tensor(
        [
            active["life"] / STARTING_LIFE,
            opponent["life"] / STARTING_LIFE,
            zone_size(active, "HAND") / 7.0,
            zone_size(active, "BATTLEFIELD") / 10.0,
            zone_size(opponent, "BATTLEFIELD") / 10.0,
            stack_size / 5.0,
        ],
        dtype=torch.float32,
    )
    return features


ACTION_TYPES = ("play-land", "tap-land", "cast", "attack", "block", "discard", "pass")


def encode_action(action: str) -> Tensor:
    prefix = action.split(":", 1)[0]
    features: List[float] = [1.0 if prefix == label else 0.0 for label in ACTION_TYPES]
    target_flags = [0.0, 0.0]
    if prefix == "cast" and "->" in action:
        _, target_spec = action.split("->", 1)
        if target_spec.startswith("player"):
            target_flags[0] = 1.0
        elif target_spec.startswith("card"):
            target_flags[1] = 1.0
    features.extend(target_flags)
    if prefix == "attack":
        attackers = action.split(":", 1)[1]
        count = len([token for token in attackers.split(",") if token])
        features.append(count / 3.0)
    else:
        features.append(0.0)
    if prefix == "block":
        assignments = action.split(":", 1)[1]
        parts = [segment for segment in assignments.split(";") if segment]
        features.append(len(parts) / 3.0)
    else:
        features.append(0.0)
    return torch.tensor(features, dtype=torch.float32)


class SimpleSelfPlayPolicy(nn.Module):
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
        self.scorer = nn.Linear(hidden * 2, 1)

    def forward(self, obs: Tensor, action_embeddings: Tensor) -> Tensor:
        obs_emb = self.obs_encoder(obs)
        obs_expanded = obs_emb.unsqueeze(0).expand(action_embeddings.size(0), -1)
        act_emb = self.action_encoder(action_embeddings)
        logits = self.scorer(torch.cat([obs_expanded, act_emb], dim=-1)).squeeze(-1)
        return logits

    def select_action(
        self, obs: Tensor, legal_actions: Sequence[str], deterministic: bool = False
    ) -> Tuple[str, Tensor]:
        action_feats = torch.stack([encode_action(action) for action in legal_actions]).to(obs.device)
        logits = self.forward(obs, action_feats)
        if deterministic:
            idx = torch.argmax(logits)
            log_probs = torch.log_softmax(logits, dim=0)
            log_prob = log_probs[idx]
        else:
            probs = torch.softmax(logits, dim=0)
            distribution = Categorical(probs)
            idx = distribution.sample()
            log_prob = distribution.log_prob(idx)
        return legal_actions[int(idx.item())], log_prob


def _load_policy_state(
    path: str,
    policy: SimpleSelfPlayPolicy,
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


def run_episode(env: SelfPlayEnv, policy: SimpleSelfPlayPolicy) -> Tuple[List[Tensor], List[int]]:
    observation, info = env.reset()
    log_probs: List[Tensor] = []
    actors: List[int] = []
    done = False
    while not done:
        obs_tensor = extract_features(observation).to(DEVICE)
        legal_actions = info["legal_actions"]
        action, log_prob = policy.select_action(obs_tensor, legal_actions)
        acting_player = env.game.priority_player.player_id
        observation, reward, terminated, truncated, info = env.step(action)
        log_probs.append(log_prob)
        actors.append(acting_player)
        done = terminated or truncated
        if done:
            break
    return log_probs, actors


def evaluate_head_to_head(
    policy_new: SimpleSelfPlayPolicy,
    policy_old: SimpleSelfPlayPolicy,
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
        done = False
        while not done:
            acting_player = env.game.priority_player.player_id
            policy = policy_new if acting_player == new_player_id else policy_old
            legal_actions = list(info["legal_actions"])
            obs_tensor = extract_features(observation).to(DEVICE)
            with torch.no_grad():
                action, _ = policy.select_action(obs_tensor, legal_actions)
            observation, reward, terminated, truncated, info = env.step(action)
            done = terminated or truncated
        if env.game.winner == new_player_id:
            wins += 1
    env.close()
    return wins / episodes


def reinforce_update(log_probs: List[Tensor], actors: List[int], winner: int, optimizer: torch.optim.Optimizer) -> float:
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


def train_self_play(config: SelfPlayConfig | None = None) -> None:
    cfg = config or SelfPlayConfig()
    env = SelfPlayEnv(seed=cfg.seed)
    obs_dim = extract_features(env.reset()[0]).numel()
    action_dim = encode_action("pass").numel()
    policy = SimpleSelfPlayPolicy(obs_dim, action_dim).to(DEVICE)
    optimizer = torch.optim.Adam(policy.parameters(), lr=cfg.learning_rate)

    start_episode = 0
    previous_checkpoint_path: str | None = None
    if cfg.resume_from:
        resume_path = cfg.resume_from
        if not os.path.exists(resume_path):
            raise FileNotFoundError(f"Checkpoint {resume_path} does not exist")
        start_episode = _load_policy_state(resume_path, policy, optimizer)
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
        torch.save(checkpoint, "self_play_policy.pt")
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
            avg_win = sum(win_rates[-50:]) / 50.0
            print(f"Episode {episode:04d} | Loss {loss_value:.3f} | Recent win% {avg_win:.2%}")

        if episode % checkpoint_interval == 0 or episode == cfg.episodes:
            checkpoint_path = f"self_play_policy_ep{episode:04d}.pt"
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

                current_eval = SimpleSelfPlayPolicy(obs_dim, action_dim).to(DEVICE)
                _load_policy_state(checkpoint_path, current_eval)
                current_eval.eval()
                previous_eval = SimpleSelfPlayPolicy(obs_dim, action_dim).to(DEVICE)
                _load_policy_state(previous_checkpoint_path, previous_eval)
                previous_eval.eval()
                eval_seed = cfg.seed + episode * 13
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
    torch.save(final_payload, "self_play_policy.pt")
    print("Training complete. Policy parameters saved to self_play_policy.pt")
    env.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Train the Forge 2P self-play policy.")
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
