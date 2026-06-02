"""Tests for property-level effect descriptors (card-understanding / transfer)."""

from __future__ import annotations

import forge2p.game_action_util  # noqa: F401 — ensure registries are populated
from forge2p.card import Card
from forge2p.effect_descriptors import (
    EFFECT_DESCRIPTOR_SIZE,
    effect_descriptor_for,
    effect_vector_for,
)
from forge2p.features.observation_encoder import CardFeatureEncoder, CardTemplateVocab


def _card(name, **kw):
    return Card(card_id=1, owner_id=1, name=name, **kw)


def test_same_effect_different_name_shares_signature():
    """Lightning Bolt and its transfer-eval twin Volt Strike must be indistinguishable
    at the effect-feature level (only the name embedding differs)."""
    bolt = effect_vector_for(_card("Lightning Bolt"))
    volt = effect_vector_for(_card("Volt Strike"))
    assert bolt == volt
    assert effect_descriptor_for(_card("Lightning Bolt")).deals_damage == 1.0
    assert effect_descriptor_for(_card("Lightning Bolt")).damage_amount == 3 / 10


def test_distinct_effects_have_distinct_signatures():
    bolt = effect_vector_for(_card("Lightning Bolt"))   # damage
    murder = effect_vector_for(_card("Murder"))          # destroy
    trick = effect_vector_for(_card("Combat Trick"))     # buff
    assert bolt != murder != trick
    assert effect_descriptor_for(_card("Murder")).destroys == 1.0
    assert effect_descriptor_for(_card("Combat Trick")).buff_power == 3 / 10
    assert effect_descriptor_for(_card("Swords to Plowshares")).exiles == 1.0
    assert effect_descriptor_for(_card("Unsummon")).bounces == 1.0


def test_cards_without_effects_are_zero():
    bear = _card("Mono Bear", mana_cost="1R", types=("Creature",), power=2, toughness=2)
    assert effect_vector_for(bear) == [0.0] * EFFECT_DESCRIPTOR_SIZE


def test_descriptor_includes_effect_tail():
    enc = CardFeatureEncoder(CardTemplateVocab())
    bolt = _card("Lightning Bolt", mana_cost="R", types=("Instant",),
                 target_types=("Player", "Creature"))
    desc = enc.descriptor_values(bolt)
    assert len(desc) == enc.descriptor_size
    # The effect signature is the trailing EFFECT_DESCRIPTOR_SIZE features.
    assert desc[-EFFECT_DESCRIPTOR_SIZE:] == effect_vector_for(bolt)
