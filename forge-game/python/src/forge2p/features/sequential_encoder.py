"""Sequential observation encoder for slot-based Forge2P environments."""

from __future__ import annotations

from typing import Dict, List, Optional, Sequence, Tuple

import torch
from torch import Tensor, nn

from ..card import Card
from ..effect_descriptors import EFFECT_DESCRIPTOR_SIZE, effect_vector_for
from ..game import Game
from ..phase import PhaseType
from .observation_encoder import CardFeatureEncoder, CardTemplateVocab, _estimate_cmc

# Interaction states the env can be in, encoded as a one-hot in the global context so the
# policy knows WHICH kind of decision it is making (esp. SELECT_TARGET). Order is fixed and
# decoupled from sequential_env.InteractionState to avoid an import cycle; unknown names map
# to all-zeros.
INTERACTION_STATES: Tuple[str, ...] = (
    "NEUTRAL", "SELECT_TARGET", "SELECT_ATTACKER_TO_BLOCK", "ORDER_BLOCKERS",
    "PAY_MANA", "SELECT_CHARM_MODE", "SELECT_DIG_CARD", "SELECT_SURVEIL_CARD",
)
# pending-action block: interaction one-hot + effect signature + (targets_player,
# targets_creature) + normalized cmc of the spell currently being resolved.
PENDING_ACTION_DIM = len(INTERACTION_STATES) + EFFECT_DESCRIPTOR_SIZE + 2 + 1
# stack-top block: the spell currently ON the stack awaiting a response (what's being done
# TO the agent). effect signature + (is_opponents, targets_my_creature, targets_me). Lets the
# policy learn to respond to removal — e.g. hold a pump and grow a creature in response to a
# Lightning Bolt so it survives. Zeros when the stack is empty.
STACK_TOP_DIM = EFFECT_DESCRIPTOR_SIZE + 3


class SequentialObservationEncoder(nn.Module):
    """
    Encodes game observations into a structured flat vector aligned with the SequentialForge2PEnv action space.
    
    Output Structure:
    [Global Features] 
    [Hand Slot 0] ... [Hand Slot 9]
    [My Board Slot 0] ... [My Board Slot 19]
    [Opp Board Slot 0] ... [Opp Board Slot 19]
    [Opp Player]
    [Self Player]
    
    This allows the policy network to easily map sections of the input to specific action logits.
    """

    def __init__(
        self,
        card_vocab: CardTemplateVocab,
        starting_life: float = 20.0,
        phase_order: Optional[Sequence[PhaseType]] = None,
        card_embedding_dim: int = 32,
        global_dim: int = 64,
        use_name_embedding: bool = True,
        board_pool: bool = False,
    ) -> None:
        super().__init__()
        self.vocab = card_vocab
        self.starting_life = float(starting_life)
        self.phase_order = list(phase_order or PhaseType.default_sequence())
        self.phase_index = {phase.name: idx for idx, phase in enumerate(self.phase_order)}

        # use_name_embedding=False -> NAME-BLIND cards (seen by what they do, not their name).
        self.card_encoder = CardFeatureEncoder(card_vocab, embedding_dim=card_embedding_dim,
                                               use_name_embedding=use_name_embedding)
        self.card_dim = self.card_encoder.output_dim

        # board_pool=True wires the BOARD into the decision context: a learned mean+max pool
        # of each side's per-card functional features is appended to the global vector, so
        # the policy's LSTM/value see an aggregate of what's on each board (not just life/
        # mana). This is the MINIMAL, unbiased fix for the "board never reaches the decision"
        # gap — the net learns WHAT to read from the board (power for racing, a combo piece's
        # effect, etc.); we do NOT hand it life_diff/clock-ratio (which would presume the
        # board-life race is the only win axis and break for mill/combo). See INTUITION_FRAMEWORK.
        self.board_pool = board_pool

        # Global Feature Encoder
        # Life (2) + Turn (1) + Phase (len) + Mana (2) + Stack (1) = 6 + len(phases)
        # + the pending-action block (the spell currently being resolved + interaction
        #   state) so target selection can be conditioned on what the spell does.
        # + (board_pool) mean+max pool of own & opp board card features (4 * card_dim).
        self.raw_global_dim = (2 + 1 + len(self.phase_order) + 2 + 1 + PENDING_ACTION_DIM
                               + STACK_TOP_DIM
                               + (4 * self.card_dim if board_pool else 0))
        self.global_mlp = nn.Sequential(
            nn.Linear(self.raw_global_dim, global_dim),
            nn.LayerNorm(global_dim),
            nn.ReLU(),
            nn.Linear(global_dim, global_dim),
        )
        self.global_dim = global_dim
        
        # Player Embeddings (for actions 50=opponent, 51=self).
        # Input: [life, mana, is_opponent]. The is_opponent flag is essential — without
        # it, when both players have equal life/mana (e.g. both at 20 early) the
        # "target opponent" and "target self" slots are IDENTICAL inputs, so the policy
        # cannot tell them apart and burns its own face ~18% of the time. The flag makes
        # the two target slots always distinguishable.
        self.player_mlp = nn.Sequential(
            nn.Linear(3, self.card_dim), # life, mana, is_opponent
            nn.ReLU(),
            nn.Linear(self.card_dim, self.card_dim)
        )
        
        # Special Action Embeddings (Confirm, Pass)
        self.confirm_emb = nn.Parameter(torch.randn(self.card_dim))
        self.pass_emb = nn.Parameter(torch.randn(self.card_dim))

        # Slot Configuration (Must match SequentialForge2PEnv)
        self.hand_size = 10
        self.board_size = 20
        self.opp_board_size = 20
        
        # Total Output Dimension
        # Global + (Hand + MyBoard + OppBoard + 2 Players + Confirm + Pass) * CardDim
        self.total_slots = self.hand_size + self.board_size + self.opp_board_size + 2 + 2
        self._output_dim = self.global_dim + (self.total_slots * self.card_dim)

    @property
    def device(self) -> torch.device:
        return self.card_encoder._device()  # robust to name-blind (no embedding)

    @property
    def output_dim(self) -> int:
        return self._output_dim

    def forward(self, observation: dict, game: Optional[Game] = None) -> Tensor:
        players = observation.get("players", {})
        perspective_id = observation.get("priority_player", observation.get("active_player"))
        
        # Handle missing perspective (e.g. game over or error)
        if perspective_id not in players:
            # Try to infer from keys if only 2 players
            keys = list(players.keys())
            if len(keys) > 0:
                perspective_id = keys[0]
            else:
                return torch.zeros(self._output_dim, device=self.device)

        opponent_id = next((pid for pid in players.keys() if pid != perspective_id), None)
        perspective = players[perspective_id]
        opponent = players[opponent_id] if opponent_id else {}

        # Card Slots (computed first so the board can be pooled INTO the global context).
        hand_cards = self._resolve_cards(game, perspective, "HAND")
        hand_embs = self._encode_slots(hand_cards, self.hand_size, is_mine=1.0)
        my_board_cards = self._resolve_cards(game, perspective, "BATTLEFIELD")
        my_board_embs = self._encode_slots(my_board_cards, self.board_size, is_mine=1.0)
        opp_board_cards = self._resolve_cards(game, opponent, "BATTLEFIELD")
        opp_board_embs = self._encode_slots(opp_board_cards, self.opp_board_size, is_mine=0.0)

        # 1. Global Features (+ learned board pool so the decision context sees the board).
        global_vec = self._encode_global(observation, perspective, opponent, game, perspective_id)
        if self.board_pool:
            global_vec = torch.cat([
                global_vec,
                self._zone_pool(my_board_embs, my_board_cards),
                self._zone_pool(opp_board_embs, opp_board_cards),
            ], dim=-1)
        global_emb = self.global_mlp(global_vec)

        # 3. Player Slots (Opponent, Self) - Matching Env Order 50, 51
        # Env: 50=Opponent, 51=Self
        opp_player_emb = self._encode_player(opponent, is_opponent=1.0)
        self_player_emb = self._encode_player(perspective, is_opponent=0.0)
        
        # 4. Special Actions
        confirm_emb = self.confirm_emb
        pass_emb = self.pass_emb
        
        # Concatenate All
        # [Global] [Hand] [MyBoard] [OppBoard] [OppPlayer] [SelfPlayer] [Confirm] [Pass]
        features = torch.cat([
            global_emb,
            hand_embs.flatten(),
            my_board_embs.flatten(),
            opp_board_embs.flatten(),
            opp_player_emb,
            self_player_emb,
            confirm_emb,
            pass_emb
        ], dim=-1)
        
        return features

    def _encode_global(self, observation: dict, perspective: dict, opponent: dict,
                       game: Optional[Game] = None, perspective_id=None) -> Tensor:
        phase_vector = torch.zeros(len(self.phase_order), dtype=torch.float32, device=self.device)
        phase_name = observation.get("phase")
        phase_idx = self.phase_index.get(phase_name)
        if phase_idx is not None:
            phase_vector[phase_idx] = 1.0

        turn = torch.tensor([observation.get("turn", 1) / 20.0], dtype=torch.float32, device=self.device)
        
        life = torch.tensor(
            [
                perspective.get("life", self.starting_life) / self.starting_life,
                opponent.get("life", self.starting_life) / self.starting_life,
            ],
            dtype=torch.float32,
            device=self.device,
        )

        mana = torch.tensor(
            [
                self._mana_total(perspective) / 6.0,
                self._mana_total(opponent) / 6.0,
            ],
            dtype=torch.float32,
            device=self.device,
        )
        
        stack_size = len(observation.get("stack", []))
        stack = torch.tensor([min(stack_size / 5.0, 1.0)], dtype=torch.float32, device=self.device)

        pending = self._encode_pending_action(observation, game)
        stack_top = self._encode_stack_top(observation, perspective, perspective_id)

        return torch.cat([life, turn, phase_vector, mana, stack, pending, stack_top], dim=-1)

    def _zone_pool(self, slot_embs: Tensor, cards: List[Card]) -> Tensor:
        """Mean+max pool of a zone's PRESENT card features -> (2 * card_dim). Gives the
        decision context a learned aggregate of the board (the net decides what to read)."""
        n = min(len(cards), int(slot_embs.shape[0]))
        if n == 0:
            return torch.zeros(2 * self.card_dim, dtype=torch.float32, device=self.device)
        present = slot_embs[:n]  # _encode_slots packs real cards first, zero-pads the rest
        return torch.cat([present.mean(dim=0), present.max(dim=0).values], dim=-1)

    def _encode_pending_action(self, observation: dict, game: Optional[Game]) -> Tensor:
        """Encode the spell currently being resolved (if any) + the interaction state.

        Lets the policy condition target selection on what the pending spell DOES — the
        fix for the spell-blind targeting that caused Combat-Trick's "target my own
        creature" habit to mis-fire on Lightning Bolt. Zeros when no spell is pending.
        """
        vec = torch.zeros(PENDING_ACTION_DIM, dtype=torch.float32, device=self.device)
        pending = observation.get("pending_action") or {}
        state_name = pending.get("interaction_state")  # None when no pending block at all
        if state_name in INTERACTION_STATES:
            vec[INTERACTION_STATES.index(state_name)] = 1.0
        card_id = pending.get("card_id")
        if card_id is not None:
            card = self._lookup_card(observation, game, card_id)
            if card is not None:
                base = len(INTERACTION_STATES)
                effect = effect_vector_for(card)
                for i, val in enumerate(effect):
                    vec[base + i] = float(val)
                off = base + EFFECT_DESCRIPTOR_SIZE
                vec[off] = 1.0 if "Player" in (card.target_types or ()) else 0.0
                vec[off + 1] = 1.0 if "Creature" in (card.target_types or ()) else 0.0
                vec[off + 2] = _estimate_cmc(card.mana_cost) / 6.0
        return vec

    def _encode_stack_top(self, observation: dict, perspective: dict, perspective_id) -> Tensor:
        """Encode the spell on TOP of the stack awaiting a response — what is being done TO the
        agent. effect signature + (is_opponents, targets_my_creature, targets_me). This is what
        lets the policy learn the removal-response play: see an opponent damage spell aimed at
        its creature and hold/cast a pump in response so the creature survives. The card data is
        embedded in observation['stack_top'] (not just an id), so it re-encodes identically with
        or without the live game (BPTT parity). Zeros when the stack is empty."""
        vec = torch.zeros(STACK_TOP_DIM, dtype=torch.float32, device=self.device)
        st = observation.get("stack_top") or None
        if not st:
            return vec
        card = self._card_from_entry(st.get("card") or {})
        if card is not None:
            for i, val in enumerate(effect_vector_for(card)):
                vec[i] = float(val)
        base = EFFECT_DESCRIPTOR_SIZE
        vec[base] = 1.0 if st.get("controller_id") != perspective_id else 0.0   # is_opponents
        tgt_cid = st.get("target_card_id")
        if tgt_cid is not None:
            my_bf = (perspective.get("zones", {}) or {}).get("BATTLEFIELD", [])
            if any(str(e.get("id")) == str(tgt_cid) for e in my_bf):
                vec[base + 1] = 1.0                                             # targets_my_creature
        if st.get("target_player_id") is not None and st.get("target_player_id") == perspective_id:
            vec[base + 2] = 1.0                                                 # targets_me (face)
        return vec

    def _encode_slots(self, cards: List[Card], max_slots: int, is_mine: float = 0.0) -> Tensor:
        # Returns (max_slots, card_dim) tensor
        # If cards < max_slots, pad with zeros
        # If cards > max_slots, truncate (or we could handle overflow, but truncation is safer for fixed size)
        
        count = min(len(cards), max_slots)
        if count == 0:
            return torch.zeros((max_slots, self.card_dim), device=self.device)
            
        # Encode present cards
        # We need to batch encode them for efficiency
        # CardFeatureEncoder.encode_card takes a single card.
        # We should use encode_cached if possible, but here we just loop or batch.
        # CardFeatureEncoder doesn't have a batch encode method for raw cards, 
        # but we can prepare indices and descriptors.
        
        indices = []
        descriptors = []
        for i in range(count):
            card = cards[i]
            indices.append(self.vocab.index_for(card))
            descriptors.append(self.card_encoder.descriptor_values(card, is_mine))
            
        indices_tensor = torch.tensor(indices, dtype=torch.long, device=self.device)
        descriptors_tensor = torch.tensor(descriptors, dtype=torch.float32, device=self.device)
        
        encoded = self.card_encoder.encode_cached(indices_tensor, descriptors_tensor)
        
        # Pad
        if count < max_slots:
            padding = torch.zeros((max_slots - count, self.card_dim), device=self.device)
            encoded = torch.cat([encoded, padding], dim=0)
            
        return encoded

    def _encode_player(self, player_entry: dict, is_opponent: float = 0.0) -> Tensor:
        # Embedding for a player as a target. is_opponent (1.0 for the opponent slot,
        # 0.0 for the self slot) keeps the two player-target slots distinguishable even
        # when life/mana are equal — without it the policy can't learn "don't burn your
        # own face."
        life = player_entry.get("life", self.starting_life) / self.starting_life
        mana = self._mana_total(player_entry) / 6.0
        vec = torch.tensor([life, mana, is_opponent], dtype=torch.float32, device=self.device)
        return self.player_mlp(vec)

    def _mana_total(self, player_entry: dict) -> float:
        pool = player_entry.get("mana_pool", {})
        return float(sum(pool.values()))

    def _resolve_cards(self, game: Optional[Game], player_entry: dict, zone_name: str) -> List[Card]:
        # Similar to ObservationEncoder._resolve_cards but we need to be careful about ordering.
        # The environment uses list indexing, so we must preserve the order from the game/observation.
        
        zone_entries = player_entry.get("zones", {}).get(zone_name, [])
        cards: List[Card] = []
        
        for entry in zone_entries:
            card_id = entry.get("id")
            if card_id is None:
                continue
            card = None
            if game is not None:
                try:
                    card = game.find_card(int(card_id))
                except (ValueError, TypeError):
                    card = None
            if card is None:
                # Re-encodable path (game is None, or card not found): reconstruct from the
                # serialized snapshot. This lets the PPO update re-run the encoder over stored
                # observations (train the encoder + BPTT). Must reproduce the same descriptor
                # as the live card — verified by an encode(obs,game)==encode(obs,None) parity check.
                card = self._card_from_entry(entry)
            if card is not None:
                cards.append(card)
        return cards

    @staticmethod
    def _card_from_entry(entry: dict) -> Optional[Card]:
        """Reconstruct a Card from a serialized observation entry (for re-encoding)."""
        def _int(v, default=None):
            if v is None or v == "":
                return default
            try:
                return int(v)
            except (ValueError, TypeError):
                return default
        cid = _int(entry.get("id"))
        if cid is None:
            return None
        card = Card(
            card_id=cid,
            name=entry.get("name", "Unknown"),
            owner_id=_int(entry.get("owner"), 0) or 0,
            controller_id=_int(entry.get("controller")),
            mana_cost=entry.get("mana_cost") or None,
            mana_production=entry.get("mana_production") or None,
            types=tuple(entry.get("types", ())),
            subtypes=tuple(entry.get("subtypes", ())),
            power=_int(entry.get("power")),
            toughness=_int(entry.get("toughness")),
            tapped=bool(entry.get("tapped", False)),
            summoning_sick=bool(entry.get("summoning_sick", False)),
            damage_marked=_int(entry.get("damage_marked"), 0) or 0,
            target_types=tuple(entry.get("target_types", ())),
            keywords={str(k).upper() for k in entry.get("keywords", ())},
        )
        counters = entry.get("counters") or {}
        if isinstance(counters, dict):
            card.counters = {str(k): int(v) for k, v in counters.items()}
        return card

    def _lookup_card(self, observation: dict, game: Optional[Game], card_id) -> Optional[Card]:
        """Find a card by id from the live game, or reconstruct it from the obs snapshot."""
        if game is not None:
            try:
                card = game.find_card(int(card_id))
                if card is not None:
                    return card
            except (ValueError, TypeError):
                pass
        cid = str(card_id)
        for player in observation.get("players", {}).values():
            for zone_entries in player.get("zones", {}).values():
                for entry in zone_entries:
                    if str(entry.get("id")) == cid:
                        return self._card_from_entry(entry)
        return None
