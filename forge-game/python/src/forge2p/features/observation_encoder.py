"""Learnable observation encoders for Forge 2P environments."""

from __future__ import annotations

from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import torch
from torch import Tensor, nn

from ..card import Card
from ..effect_descriptors import EFFECT_DESCRIPTOR_SIZE, effect_vector_for
from ..game import Game
from ..phase import PhaseType


def _estimate_cmc(mana_cost: Optional[str]) -> float:
    if not mana_cost:
        return 0.0
    total = 0
    buffer = ""
    for char in mana_cost:
        if char.isdigit():
            buffer += char
            continue
        if buffer:
            total += int(buffer)
            buffer = ""
        if char.isalpha():
            total += 1
    if buffer:
        total += int(buffer)
    return float(total)


class CardTemplateVocab:
    """Maps canonical card templates to dense indices for embeddings."""

    def __init__(self, capacity: int = 4096) -> None:
        self.capacity = capacity
        self._key_to_index: Dict[Tuple, int] = {}

    def reset(self) -> None:
        self._key_to_index.clear()

    def _template_key(self, card: Card) -> Tuple:
        types = tuple(card.types or ())
        subtypes = tuple(card.subtypes or ())
        target_types = tuple(sorted(card.target_types or ()))
        return (
            card.name,
            types,
            subtypes,
            card.mana_cost or "",
            card.mana_production or "",
            int(card.power or 0),
            int(card.toughness or 0),
            target_types,
        )

    def index_for(self, card: Card) -> int:
        key = self._template_key(card)
        existing = self._key_to_index.get(key)
        if existing is not None:
            return existing
        if len(self._key_to_index) >= self.capacity:
            # Hash fallback for overflow; keeps behaviour deterministic across runs.
            return hash(key) % self.capacity
        index = len(self._key_to_index)
        self._key_to_index[key] = index
        return index

    def state_dict(self) -> Dict[str, object]:
        return {
            "capacity": self.capacity,
            "items": list(self._key_to_index.items()),
        }

    def load_state_dict(self, state: Dict[str, object]) -> None:
        capacity = state.get("capacity")
        if capacity is not None:
            self.capacity = int(capacity)
        items = state.get("items", [])
        self._key_to_index = {tuple(key): int(idx) for key, idx in items}  # type: ignore[arg-type]

    def __len__(self) -> int:  # pragma: no cover - trivial
        return len(self._key_to_index)


class CardFeatureEncoder(nn.Module):
    """Produces per-card representations combining learnable embeddings and descriptors."""

    def __init__(self, vocab: CardTemplateVocab, embedding_dim: int = 32,
                 use_name_embedding: bool = True) -> None:
        super().__init__()
        self.vocab = vocab
        # use_name_embedding=False makes the card representation NAME-BLIND: the card is
        # seen purely by WHAT IT DOES (its functional descriptor — effect signature, stats,
        # targets, ownership), never by its identity. This forbids the agent from keying on
        # card identity, forcing it to read the effect vector (the only way knowledge can
        # compound across cards). See docs/INTUITION_FRAMEWORK.md Phase A finding.
        self.use_name_embedding = use_name_embedding
        self.embedding = nn.Embedding(vocab.capacity, embedding_dim) if use_name_embedding else None
        # Descriptor captures explicit combat stats and state flags. Ordering matters for cache reuse.
        # [cmc, power_norm, toughness_norm, power_plus, power_minus,
        #  can_attack, can_block, is_creature, is_land, produces_mana,
        #  tapped, summoning_sick, damage_marked, counter_total,
        #  targets_player, targets_creature,
        #  is_controlled_by_me,
        #  <effect signature: deals_damage, damage_amount, destroys,
        #   buff_power, buff_toughness, bounces, exiles>]
        # The is_controlled_by_me flag is the creature analog of the player is_opponent
        # flag: the policy's slot scorer is applied identically to every slot (no
        # positional embedding), so without an ownership feature an identical creature on
        # my board vs the opponent's board produces identical logits and the agent cannot
        # tell "my creature" from "their creature" when choosing a target.
        # The trailing effect signature (see effect_descriptors.py) lets the policy learn
        # off WHAT a spell does rather than its name embedding, so timing skill can
        # transfer between same-effect cards (Lightning Bolt <-> Shock / Volt Strike).
        self._descriptor_size = 16 + 1 + EFFECT_DESCRIPTOR_SIZE
        emb_dim = self.embedding.embedding_dim if self.embedding is not None else 0
        token_dim = emb_dim + self._descriptor_size
        self._token_mlp = nn.Sequential(
            nn.LayerNorm(token_dim),
            nn.Linear(token_dim, token_dim),
            nn.ReLU(),
            nn.Linear(token_dim, token_dim),
        )

    @property
    def output_dim(self) -> int:
        emb_dim = self.embedding.embedding_dim if self.embedding is not None else 0
        return emb_dim + self._descriptor_size

    @property
    def descriptor_size(self) -> int:
        return self._descriptor_size

    def _device(self) -> torch.device:
        if self.embedding is not None:
            return self.embedding.weight.device
        return self._token_mlp[1].weight.device

    def encode_card(self, card: Card, is_mine: float = 0.0) -> Tensor:
        device = self._device()
        descriptor = self._descriptor_tensor(card, device, is_mine)
        if self.embedding is None:  # name-blind: card == its functional descriptor
            return self._project_tokens(descriptor)
        index = self.vocab.index_for(card)
        index_tensor = torch.tensor(index, dtype=torch.long, device=device)
        template_vec = self.embedding(index_tensor)
        combined = torch.cat([template_vec, descriptor], dim=-1)
        return self._project_tokens(combined)

    def encode_cached(self, indices: Tensor, descriptors: Tensor) -> Tensor:
        if descriptors.numel() == 0:
            return torch.zeros((0, self.output_dim), dtype=torch.float32, device=descriptors.device)
        if self.embedding is None:  # name-blind
            return self._project_tokens(descriptors)
        template_vecs = self.embedding(indices)
        combined = torch.cat([template_vecs, descriptors], dim=-1)
        return self._project_tokens(combined)

    def descriptor_values(self, card: Card, is_mine: float = 0.0) -> List[float]:
        cmc = _estimate_cmc(card.mana_cost) / 6.0
        raw_power = float(card.power or 0)
        raw_toughness = float(card.toughness or 0)
        power = raw_power / 10.0
        toughness = raw_toughness / 10.0
        power_plus = (raw_power + raw_toughness) / 20.0
        power_minus = (raw_power - raw_toughness) / 10.0
        can_attack = 1.0 if card.can_attack() else 0.0
        can_block = 1.0 if card.can_block() else 0.0
        is_creature = 1.0 if card.is_creature() else 0.0
        is_land = 1.0 if card.is_land() else 0.0
        produces_mana = 1.0 if card.produces_mana() else 0.0
        tapped = 1.0 if card.tapped else 0.0
        summoning_sick = 1.0 if card.summoning_sick else 0.0
        damage = float(card.damage_marked) / 10.0
        counter_total = float(sum(card.counters.values())) / 5.0
        targets_player = 1.0 if "Player" in card.target_types else 0.0
        targets_creature = 1.0 if "Creature" in card.target_types else 0.0
        return [
            cmc,
            power,
            toughness,
            power_plus,
            power_minus,
            can_attack,
            can_block,
            is_creature,
            is_land,
            produces_mana,
            tapped,
            summoning_sick,
            damage,
            counter_total,
            targets_player,
            targets_creature,
            float(is_mine),
            *effect_vector_for(card),
        ]

    def _descriptor_tensor(self, card: Card, device: torch.device, is_mine: float = 0.0) -> Tensor:
        return torch.tensor(self.descriptor_values(card, is_mine), dtype=torch.float32, device=device)

    def _project_tokens(self, combined: Tensor) -> Tensor:
        if combined.dim() == 1:
            return self._token_mlp(combined.unsqueeze(0)).squeeze(0)
        return self._token_mlp(combined)


class ZoneEncoder(nn.Module):
    """Aggregates a variable-sized set of card representations into a fixed embedding."""

    def __init__(
        self,
        card_encoder: CardFeatureEncoder,
        capacity: float,
        hidden_dim: int = 64,
        transformer_layers: int = 0,
        transformer_heads: int = 4,
    ) -> None:
        super().__init__()
        self.card_encoder = card_encoder
        self.capacity = max(capacity, 1.0)
        stats_dim = 9  # total, creatures, lands, mana sources, tapped ratio, avg/max power/toughness
        card_dim = card_encoder.output_dim
        
        self.transformer = None
        if transformer_layers > 0:
            layer = nn.TransformerEncoderLayer(
                d_model=card_dim,
                nhead=transformer_heads,
                dim_feedforward=card_dim * 2,
                batch_first=True,
            )
            self.transformer = nn.TransformerEncoder(layer, num_layers=transformer_layers)

        self.proj = nn.Sequential(
            nn.Linear(card_dim * 3 + stats_dim, hidden_dim),
            nn.LayerNorm(hidden_dim),
            nn.ReLU(),
        )
        self.output_dim = hidden_dim

    def forward(self, indices: Tensor, descriptors: Tensor, stats: Tensor) -> Tensor:
        device = self.card_encoder.embedding.weight.device
        if indices.numel() == 0:
            return torch.zeros(self.output_dim, dtype=torch.float32, device=device)
        if indices.device != device:
            indices = indices.to(device)
        if descriptors.device != device:
            descriptors = descriptors.to(device)
        if stats.device != device:
            stats = stats.to(device)
        encoded = self.card_encoder.encode_cached(indices, descriptors)
        
        if self.transformer is not None:
            # Transformer expects (Batch, Seq, Feature). We have (Seq, Feature) for a single zone.
            # Unsqueeze to add batch dim: (1, Seq, Feature)
            encoded_batch = encoded.unsqueeze(0)
            transformed = self.transformer(encoded_batch)
            encoded = transformed.squeeze(0)

        mean_vec = encoded.mean(dim=0)
        max_vec = encoded.max(dim=0).values
        sum_vec = encoded.sum(dim=0)
        combined = torch.cat([mean_vec, max_vec, sum_vec, stats], dim=-1)
        return self.proj(combined)


class ObservationEncoder(nn.Module):
    """Encodes full game observations into dense feature vectors."""

    def __init__(
        self,
        card_vocab: CardTemplateVocab,
        starting_life: float,
        phase_order: Sequence[PhaseType],
        zone_capacities: Dict[str, float],
        card_embedding_dim: int = 32,
        zone_embedding_dim: int = 64,
        use_zone_cache: bool = False,
        transformer_layers: int = 0,
        transformer_heads: int = 4,
    ) -> None:
        super().__init__()
        self.vocab = card_vocab
        self.starting_life = float(starting_life)
        self.phase_order = list(phase_order)
        self.phase_index = {phase.name: idx for idx, phase in enumerate(self.phase_order)}
        self.card_encoder = CardFeatureEncoder(card_vocab, embedding_dim=card_embedding_dim)
        self.zone_capacities = dict(zone_capacities)
        self.use_zone_cache = use_zone_cache
        self.zone_specs = [
            ("self_hand", "SELF", "HAND"),
            ("self_battlefield", "SELF", "BATTLEFIELD"),
            ("opp_battlefield", "OPPONENT", "BATTLEFIELD"),
            ("self_graveyard", "SELF", "GRAVEYARD"),
            ("opp_graveyard", "OPPONENT", "GRAVEYARD"),
            ("self_library", "SELF", "LIBRARY"),
        ]
        self.zone_encoders = nn.ModuleDict(
            {
                spec[0]: ZoneEncoder(
                    self.card_encoder,
                    zone_capacities.get(spec[2], 10.0),
                    hidden_dim=zone_embedding_dim,
                    transformer_layers=transformer_layers,
                    transformer_heads=transformer_heads,
                )
                for spec in self.zone_specs
            }
        )
        base_dim = 2 + 1 + len(self.phase_order) + 2
        self._zone_offsets: Dict[str, int] = {}
        offset = base_dim
        for label, _, _ in self.zone_specs:
            self._zone_offsets[label] = offset
            offset += self.zone_encoders[label].output_dim
        self._base_feature_dim = base_dim
        self._output_dim = offset
        self._zone_cache: Dict[str, Tuple[Tuple, Tensor, Tensor, Tensor]] = {}

    @property
    def device(self) -> torch.device:
        return self.card_encoder.embedding.weight.device

    @property
    def output_dim(self) -> int:
        return self._output_dim

    def forward(self, observation: dict, game: Optional[Game]) -> Tensor:  # type: ignore[override]
        players = observation.get("players", {})
        perspective_id = observation.get("priority_player", observation.get("active_player"))
        if game is None or perspective_id not in players:
            return self._fallback(observation)

        opponent_id = next(pid for pid in players.keys() if pid != perspective_id)
        perspective = players[perspective_id]
        opponent = players[opponent_id]

        phase_vector = torch.zeros(len(self.phase_order), dtype=torch.float32, device=self.device)
        phase_name = observation.get("phase")
        phase_idx = self.phase_index.get(phase_name)
        if phase_idx is not None:
            phase_vector[phase_idx] = 1.0

        turn_tensor = torch.tensor([observation.get("turn", 1) / 20.0], dtype=torch.float32, device=self.device)
        life_tensor = torch.tensor(
            [
                perspective.get("life", self.starting_life) / self.starting_life,
                opponent.get("life", self.starting_life) / self.starting_life,
            ],
            dtype=torch.float32,
            device=self.device,
        )

        mana_tensor = torch.tensor(
            [
                self._mana_total(perspective) / 6.0,
                self._mana_total(opponent) / 6.0,
            ],
            dtype=torch.float32,
            device=self.device,
        )

        zone_features: List[Tensor] = []
        for label, owner, zone_name in self.zone_specs:
            cards = self._resolve_cards(game, perspective if owner == "SELF" else opponent, zone_name)
            is_mine = 1.0 if owner == "SELF" else 0.0
            indices, descriptors, stats = self._prepare_zone(label, cards, zone_name, is_mine)
            zone_features.append(self.zone_encoders[label](indices, descriptors, stats))

        features = torch.cat([life_tensor, turn_tensor, phase_vector, mana_tensor, *zone_features], dim=-1)
        return features

    def _fallback(self, observation: dict) -> Tensor:
        players = observation.get("players", {})
        active_id = observation.get("active_player")
        opponent_id = next((pid for pid in players.keys() if pid != active_id), None)
        device = self.device
        buffer = torch.zeros(self._output_dim, dtype=torch.float32, device=device)
        if active_id is None or opponent_id is None:
            return buffer
        active = players[active_id]
        opponent = players[opponent_id]
        stack_size = len(observation.get("stack", []))
        buffer[0] = active.get("life", self.starting_life) / self.starting_life
        buffer[1] = opponent.get("life", self.starting_life) / self.starting_life
        buffer[2] = observation.get("turn", 1) / 20.0
        phase_name = observation.get("phase")
        if phase_name in self.phase_index:
            phase_pos = 3 + self.phase_index[phase_name]
            buffer[phase_pos] = 1.0
        mana_offset = 3 + len(self.phase_order)
        buffer[mana_offset] = self._mana_total(active) / 6.0
        buffer[mana_offset + 1] = self._mana_total(opponent) / 6.0
        # Use simple normalized counts for first zone embedding slots as a coarse proxy.
        zone_counts = {
            "self_hand": len(active.get("zones", {}).get("HAND", [])) / 10.0,
            "self_battlefield": len(active.get("zones", {}).get("BATTLEFIELD", [])) / 10.0,
            "opp_battlefield": len(opponent.get("zones", {}).get("BATTLEFIELD", [])) / 10.0,
            "self_graveyard": len(active.get("zones", {}).get("GRAVEYARD", [])) / 20.0,
            "opp_graveyard": len(opponent.get("zones", {}).get("GRAVEYARD", [])) / 20.0,
            "self_library": len(active.get("zones", {}).get("LIBRARY", [])) / 60.0,
        }
        for label, _, _ in self.zone_specs:
            offset = self._zone_offsets[label]
            buffer[offset] = zone_counts.get(label, 0.0)
        if stack_size:
            buffer[-1] = min(stack_size / 5.0, 1.0)
        return buffer

    def _resolve_cards(self, game: Optional[Game], player_entry: dict, zone_name: str) -> List[Card]:
        zone_entries = player_entry.get("zones", {}).get(zone_name, [])
        cards: List[Card] = []
        if game is not None:
            for entry in zone_entries:
                card_id = entry.get("id")
                if card_id is None:
                    continue
                try:
                    resolved = game.find_card(int(card_id))
                except (ValueError, TypeError):
                    resolved = None
                if resolved is not None:
                    cards.append(resolved)
            return cards
        for entry in zone_entries:
            reconstructed = self._card_from_serialized_entry(entry)
            if reconstructed is not None:
                cards.append(reconstructed)
        return cards

    @staticmethod
    def _int_from(value: object, default: Optional[int] = None) -> Optional[int]:
        if value is None:
            return default
        if isinstance(value, bool):
            return int(value)
        if isinstance(value, (int, float)):
            return int(value)
        if isinstance(value, str) and value.strip():
            try:
                return int(value)
            except ValueError:
                return default
        return default

    @staticmethod
    def _bool_from(value: object, default: bool = False) -> bool:
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return bool(value)
        if isinstance(value, str):
            lowered = value.strip().lower()
            if lowered in {"1", "true", "yes", "y"}:
                return True
            if lowered in {"0", "false", "no", "n"}:
                return False
        return default

    def _card_from_serialized_entry(self, entry: dict) -> Optional[Card]:
        card_id = self._int_from(entry.get("id"))
        if card_id is None:
            return None
        owner_id = self._int_from(entry.get("owner"), default=0) or 0
        controller_id = self._int_from(entry.get("controller"))
        card = Card(
            card_id=card_id,
            name=entry.get("name", "Unknown"),
            owner_id=owner_id,
            mana_cost=entry.get("mana_cost") or None,
            types=tuple(entry.get("types", ())),
            subtypes=tuple(entry.get("subtypes", ())),
            power=self._int_from(entry.get("power")),
            toughness=self._int_from(entry.get("toughness")),
            mana_production=entry.get("mana_production") or None,
            controller_id=controller_id,
            tapped=self._bool_from(entry.get("tapped"), False),
            summoning_sick=self._bool_from(entry.get("summoning_sick"), True),
            damage_marked=self._int_from(entry.get("damage_marked"), 0) or 0,
            target_types=tuple(entry.get("target_types", ())),
        )
        counters = entry.get("counters") or {}
        if isinstance(counters, dict):
            card.counters = {str(key): int(value) for key, value in counters.items()}
        return card

    @staticmethod
    def _mana_total(player_entry: dict) -> float:
        pool = player_entry.get("mana_pool", {})
        if isinstance(pool, dict):
            return float(sum(pool.values()))
        return 0.0

    def _prepare_zone(self, label: str, cards: Sequence[Card], zone_name: str, is_mine: float = 0.0) -> Tuple[Tensor, Tensor, Tensor]:
        device = self.device
        if not cards:
            descriptor_dim = self.card_encoder.descriptor_size
            indices = torch.zeros(0, dtype=torch.long, device=device)
            descriptors = torch.zeros((0, descriptor_dim), dtype=torch.float32, device=device)
            stats = torch.zeros(9, dtype=torch.float32, device=device)
            if self.use_zone_cache:
                self._zone_cache.pop(label, None)
            return indices, descriptors, stats

        capacity = self.zone_capacities.get(zone_name, 10.0)
        total_cards = float(len(cards))
        creatures = 0.0
        lands = 0.0
        mana_sources = 0.0
        tapped = 0.0
        total_power = 0.0
        total_toughness = 0.0
        max_power = 0.0
        max_toughness = 0.0
        signature_parts: List[Tuple] = []
        indices_list: List[int] = [] if not self.use_zone_cache else []
        descriptors_list: List[List[float]] = [] if not self.use_zone_cache else []
        for card in cards:
            if not self.use_zone_cache:
                indices_list.append(self.vocab.index_for(card))
                descriptors_list.append(self.card_encoder.descriptor_values(card, is_mine))
            if card.is_creature():
                creatures += 1.0
            if card.is_land():
                lands += 1.0
            if card.produces_mana():
                mana_sources += 1.0
            if card.tapped:
                tapped += 1.0
            if card.power is not None:
                power_val = float(card.power)
                total_power += power_val
                if power_val > max_power:
                    max_power = power_val
            if card.toughness is not None:
                toughness_val = float(card.toughness)
                total_toughness += toughness_val
                if toughness_val > max_toughness:
                    max_toughness = toughness_val
            counters_signature = tuple(sorted(card.counters.items())) if card.counters else ()
            signature_parts.append(
                (
                    card.card_id,
                    card.controller_id,
                    card.tapped,
                    card.summoning_sick,
                    card.damage_marked,
                    counters_signature,
                    card.zone.zone_type.name if card.zone else "UNKNOWN",
                    card.power,
                    card.toughness,
                )
            )

        signature = tuple(signature_parts)
        if self.use_zone_cache:
            cached = self._zone_cache.get(label)
            if cached is not None and cached[0] == signature:
                return cached[1], cached[2], cached[3]

        if self.use_zone_cache:
            indices_list = []
            descriptors_list = []
            for card in cards:
                indices_list.append(self.vocab.index_for(card))
                descriptors_list.append(self.card_encoder.descriptor_values(card, is_mine))

        indices = torch.tensor(indices_list, dtype=torch.long, device=device)
        descriptors = torch.tensor(descriptors_list, dtype=torch.float32, device=device)
        avg_denom = max(total_cards, 1.0)
        stats = torch.tensor(
            [
                total_cards / max(capacity, 1.0),
                creatures / max(capacity, 1.0),
                lands / max(capacity, 1.0),
                mana_sources / max(capacity, 1.0),
                tapped / avg_denom,
                (total_power / avg_denom) / 10.0,
                max_power / 10.0,
                (total_toughness / avg_denom) / 10.0,
                max_toughness / 10.0,
            ],
            dtype=torch.float32,
            device=device,
        )

        if self.use_zone_cache:
            self._zone_cache[label] = (signature, indices, descriptors, stats)
        return indices, descriptors, stats

    def clear_cache(self) -> None:
        self._zone_cache.clear()

    def _apply(self, fn):  # type: ignore[override]
        super()._apply(fn)
        self.clear_cache()
        return self
