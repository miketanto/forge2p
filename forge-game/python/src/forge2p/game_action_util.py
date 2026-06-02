"""Utility helpers supporting :mod:`forge2p.action` behaviours.

The real Forge engine exposes a sprawling ``GameActionUtil``.  This module
implements a deliberately small, extensible subset so the Python port can grow
feature-by-feature.  It currently provides:

* Spell resolution helpers.
* Enter-the-battlefield hooks for permanents.
* A lightweight activated-ability registry with basic cost handling.
* Triggered-ability registration so permanents can subscribe to engine events.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Callable, Dict, Iterable, List, Optional

from .card import Card
from .events import Event, EventType
from .mana import ManaCost
from .phase import PhaseType
from .player import Player
from .trigger import Trigger
from .zone import ZoneType

if TYPE_CHECKING:  # pragma: no cover - typing helper without runtime import cycles
    from .game import Game


SpellEffectFn = Callable[["SpellContext", Optional[object]], None]
EnterEffectFn = Callable[["PermanentContext"], None]
ActivatedEffectFn = Callable[["ActivatedAbilityContext", Optional[object]], None]
TriggeredConditionFactory = Callable[["PermanentContext"], Callable[[Event], bool]]
TriggeredEffectFactory = Callable[["PermanentContext"], Callable[[Event], None]]


@dataclass
class SpellContext:
    """Minimal bundle of information handed to spell effect handlers."""

    game: "Game"
    source: Card
    controller: Player


@dataclass
class PermanentContext:
    """Context supplied to permanent-entered-the-battlefield handlers."""

    game: "Game"
    permanent: Card
    controller: Player


@dataclass
class ActivatedAbilityContext:
    """Invocation context for activated ability effects."""

    game: "Game"
    source: Card
    controller: Player


@dataclass(frozen=True)
class ActivatedAbilityTemplate:
    """Describes a reusable activated ability attached to a card name."""

    key: str
    effect: ActivatedEffectFn
    cost_tap: bool = False
    mana_cost: Optional[str] = None
    target_type: Optional[str] = None  # 'player', 'opponent', 'creature'
    target_optional: bool = False
    is_mana_ability: bool = False
    description: str = ""


@dataclass(frozen=True)
class TriggeredAbilityTemplate:
    """Describes a triggered ability bound to an event type."""

    event_type: EventType
    condition_factory: TriggeredConditionFactory
    effect_factory: TriggeredEffectFactory
    description: str = ""


EnchantmentEffectFn = Callable[["Game", Card, Player], None]

_SPELL_EFFECTS: Dict[str, SpellEffectFn] = {}
_ENTER_EFFECTS: Dict[str, EnterEffectFn] = {}
_ACTIVATED_ABILITIES: Dict[str, List[ActivatedAbilityTemplate]] = {}
_TRIGGERED_ABILITIES: Dict[str, List[TriggeredAbilityTemplate]] = {}
_ENCHANTMENT_EFFECTS: Dict[str, EnchantmentEffectFn] = {}


def register_spell_effect(card_name: str, handler: SpellEffectFn) -> None:
    """Register an effect handler for a card name (case-insensitive)."""

    _SPELL_EFFECTS[card_name.lower()] = handler


def apply_spell_effect(context: SpellContext, target: Optional[object]) -> bool:
    """Execute a registered spell effect if one exists."""

    handler = _SPELL_EFFECTS.get(context.source.name.lower())
    if handler is None:
        return False
    handler(context, target)
    return True


def register_enter_the_battlefield_effect(card_name: str, handler: EnterEffectFn) -> None:
    """Register an effect fired when a named permanent enters the battlefield."""

    _ENTER_EFFECTS[card_name.lower()] = handler


def get_enter_the_battlefield_effect(card_name: str) -> Optional[EnterEffectFn]:
    """Look up a registered ETB handler by card name."""
    return _ENTER_EFFECTS.get(card_name.lower())


def apply_enter_the_battlefield(context: PermanentContext) -> bool:
    """Run a registered ETB handler for the permanent, if any."""

    handler = _ENTER_EFFECTS.get(context.permanent.name.lower())
    if handler is None:
        return False
    handler(context)
    return True


def register_activated_ability(card_name: str, template: ActivatedAbilityTemplate) -> None:
    """Attach an activated ability template to a card name."""

    _ACTIVATED_ABILITIES.setdefault(card_name.lower(), []).append(template)


def activated_abilities_for_card(card: Card) -> List[ActivatedAbilityTemplate]:
    """Return activated ability templates registered for a card instance."""

    return list(_ACTIVATED_ABILITIES.get(card.name.lower(), []))


def get_activated_ability(card: Card, ability_key: str) -> Optional[ActivatedAbilityTemplate]:
    """Look up a specific activated ability template by key."""

    for template in activated_abilities_for_card(card):
        if template.key == ability_key:
            return template
    return None


def activated_ability_available(context: ActivatedAbilityContext, template: ActivatedAbilityTemplate) -> bool:
    """Check whether an activated ability can currently be used."""

    card = context.source
    controller = context.controller
    if card.zone is None or card.zone.zone_type != ZoneType.BATTLEFIELD:
        return False
    if card.controller_id not in {None, controller.player_id}:
        return False
    if template.cost_tap:
        if card.tapped:
            return False
        if card.is_creature() and card.summoning_sick and not template.is_mana_ability:
            return False
    if template.mana_cost:
        cost = ManaCost.parse(template.mana_cost)
        if not can_generate_cost(controller, cost):
            return False
    return True


def activated_ability_targets(context: ActivatedAbilityContext, template: ActivatedAbilityTemplate) -> List[object]:
    """Enumerate legal targets for an activated ability template."""

    if template.target_type is None:
        return []

    game = context.game
    controller = context.controller
    target_type = template.target_type.lower()
    if target_type == "opponent":
        return list(game.opponents(controller.player_id))
    if target_type == "player":
        return [controller, *game.opponents(controller.player_id)]
    if target_type == "creature":
        creatures: List[Card] = []
        for player in game.players:
            battlefield = player.zone(ZoneType.BATTLEFIELD)
            creatures.extend(permanent for permanent in battlefield if permanent.is_creature())
        return creatures
    raise ValueError(f"Unsupported ability target type: {template.target_type}")


def register_triggered_ability(card_name: str, template: TriggeredAbilityTemplate) -> None:
    """Attach a triggered ability template to a card name."""

    _TRIGGERED_ABILITIES.setdefault(card_name.lower(), []).append(template)


def build_triggered_abilities(context: PermanentContext) -> List[Trigger]:
    """Create concrete trigger instances for a permanent entering play."""

    triggers: List[Trigger] = []
    for template in _TRIGGERED_ABILITIES.get(context.permanent.name.lower(), []):
        condition = template.condition_factory(context)
        effect = template.effect_factory(context)
        trigger = Trigger(
            template.event_type, condition, effect, template.description,
            source_card_id=context.permanent.card_id,
            controller_id=context.controller.player_id,
        )
        triggers.append(trigger)
    return triggers


def register_enchantment_effect(card_name: str, handler: EnchantmentEffectFn) -> None:
    """Register a continuous effect for a named enchantment."""

    _ENCHANTMENT_EFFECTS[card_name.lower()] = handler


def get_enchantment_effect(card_name: str) -> Optional[EnchantmentEffectFn]:
    """Look up a registered enchantment continuous effect by card name."""

    return _ENCHANTMENT_EFFECTS.get(card_name.lower())


def has_threshold(player: Player) -> bool:
    """Return True if the player has Threshold (7+ cards in graveyard)."""
    return len(player.zone(ZoneType.GRAVEYARD)) >= 7


def has_morbid(game: "Game") -> bool:
    """Return True if Morbid is active (a creature died this turn)."""
    return game.creature_died_this_turn


def deal_damage(
    target: object,
    amount: int,
    *,
    source_id: Optional[int] = None,
    source_controller_id: Optional[int] = None,
    game: Optional[object] = None,
    is_combat: bool = False,
) -> None:
    """Deal damage to a player or permanent."""

    if amount <= 0:
        return

    # Determine target info
    if isinstance(target, Player):
        target_id = target.player_id
        target_type = "player"
    elif isinstance(target, Card):
        target_id = target.card_id
        target_type = "creature"
    else:
        raise ValueError("Unsupported damage target type")

    # Apply damage replacement effects (e.g., double damage)
    if game is not None and hasattr(game, 'replacement_handler'):
        from .events import Event, EventType
        payload = {
            "source_id": source_id, "target_id": target_id,
            "target_type": target_type, "amount": amount, "is_combat": is_combat,
        }
        if source_controller_id is not None:
            payload["source_controller_id"] = source_controller_id
        pre_event = Event(EventType.DAMAGE_DEALT, payload)
        replaced = game.replacement_handler.apply(pre_event)
        amount = replaced.payload.get("amount", amount)

    if amount <= 0:
        return

    # Apply damage
    if isinstance(target, Player):
        target.lose_life(amount)
    elif isinstance(target, Card):
        target.mark_damage(amount)

    # Emit DAMAGE_DEALT event (with possibly modified amount)
    if game is not None:
        from .events import Event, EventType
        game.trigger_handler.dispatch(Event(
            EventType.DAMAGE_DEALT,
            {"source_id": source_id, "target_id": target_id,
             "target_type": target_type, "amount": amount, "is_combat": is_combat},
        ))


def can_generate_cost(controller: Player, cost: ManaCost) -> bool:
    """Rudimentary check that the controller can produce the required mana."""

    pool_snapshot = dict(controller.mana_pool.as_dict())
    colored_deficits: Dict[str, int] = {}

    for symbol, amount in cost.colored.items():
        sym = symbol.upper()
        available = pool_snapshot.get(sym, 0)
        if available >= amount:
            pool_snapshot[sym] = available - amount
        else:
            colored_deficits[sym] = amount - available
            pool_snapshot[sym] = 0

    generic_needed = cost.generic
    generic_from_pool = sum(pool_snapshot.values())
    if generic_from_pool >= generic_needed:
        generic_needed = 0
    else:
        generic_needed -= generic_from_pool

    potential_symbols: List[str] = []
    battlefield = controller.zone(ZoneType.BATTLEFIELD)
    for permanent in battlefield:
        if permanent.produces_mana() and not permanent.tapped:
            potential_symbols.extend(symbol.upper() for symbol in permanent.mana_production or "")

    for symbol, deficit in colored_deficits.items():
        available = potential_symbols.count(symbol)
        if available < deficit:
            return False
        for _ in range(deficit):
            potential_symbols.remove(symbol)

    if generic_needed > len(potential_symbols):
        return False
    return True


_next_token_id = 90000


def _allocate_token_id() -> int:
    global _next_token_id
    _next_token_id += 1
    return _next_token_id


def create_treasure_token(game: "Game", controller: Player) -> Card:
    """Create a Treasure artifact token on the battlefield."""
    token = Card(
        card_id=_allocate_token_id(),
        name="Treasure",
        owner_id=controller.player_id,
        types=("Artifact",),
        subtypes=("Treasure",),
    )
    token.controller_id = controller.player_id
    token.summoning_sick = False
    battlefield = controller.zone(ZoneType.BATTLEFIELD)
    game.action.change_zone(token, battlefield, cause="create-token")
    return token


def create_food_token(game: "Game", controller: Player) -> Card:
    """Create a Food artifact token on the battlefield."""
    token = Card(
        card_id=_allocate_token_id(),
        name="Food",
        owner_id=controller.player_id,
        types=("Artifact",),
        subtypes=("Food",),
    )
    token.controller_id = controller.player_id
    token.summoning_sick = False
    battlefield = controller.zone(ZoneType.BATTLEFIELD)
    game.action.change_zone(token, battlefield, cause="create-token")
    return token


# ---------------------------------------------------------------------------
# Named Mechanic Helpers (W2 Sprint 2)
# ---------------------------------------------------------------------------

def register_landfall_ability(card_name: str, effect_factory: TriggeredEffectFactory) -> None:
    """Register a Landfall triggered ability for a card.

    Landfall triggers when a land enters the battlefield under the
    permanent's controller's control.  Uses the existing CARD_MOVED event.
    """
    from .card import TemporaryEffect  # avoid top-level circular

    def _landfall_condition(ctx: PermanentContext) -> Callable[[Event], bool]:
        controller_id = ctx.controller.player_id
        game = ctx.game

        def check(event: Event) -> bool:
            if event.type != EventType.CARD_MOVED:
                return False
            payload = event.payload
            if payload.get("to") != "BATTLEFIELD":
                return False
            card_id = payload.get("card_id")
            if card_id is None:
                return False
            card = game.find_card(card_id)
            if card is None:
                return False
            if not card.is_land():
                return False
            card_controller = card.controller_id or card.owner_id
            return card_controller == controller_id

        return check

    register_triggered_ability(
        card_name,
        TriggeredAbilityTemplate(
            event_type=EventType.CARD_MOVED,
            condition_factory=_landfall_condition,
            effect_factory=effect_factory,
            description=f"Landfall ({card_name})",
        ),
    )


def register_prowess_ability(card_name: str) -> None:
    """Register the Prowess triggered ability for a card.

    Prowess: Whenever you cast a noncreature spell, this creature gets
    +1/+1 until end of turn.
    """
    from .card import TemporaryEffect

    def _prowess_condition(ctx: PermanentContext) -> Callable[[Event], bool]:
        controller_id = ctx.controller.player_id
        game = ctx.game

        def check(event: Event) -> bool:
            if event.type != EventType.CARD_CAST:
                return False
            payload = event.payload
            if payload.get("controller") != controller_id:
                return False
            card_id = payload.get("card_id")
            if card_id is None:
                return False
            card = game.find_card(card_id)
            if card is None:
                return False
            return not card.is_creature()

        return check

    def _prowess_effect(ctx: PermanentContext) -> Callable[[Event], None]:
        permanent = ctx.permanent

        def apply(event: Event) -> None:
            permanent.temporary_effects.append(TemporaryEffect(power_mod=1, toughness_mod=1))

        return apply

    register_triggered_ability(
        card_name,
        TriggeredAbilityTemplate(
            event_type=EventType.CARD_CAST,
            condition_factory=_prowess_condition,
            effect_factory=_prowess_effect,
            description=f"Prowess ({card_name})",
        ),
    )


def check_raid(game: "Game", controller: Player) -> bool:
    """Return True if the controller attacked this turn (Raid condition)."""
    return game.player_attacked_this_turn(controller.player_id)


def _register_default_content() -> None:
    """Populate the registries with the minimal self-play card pool."""

    def drill_shot(context: SpellContext, target: Optional[object]) -> None:
        if target is None:
            raise ValueError("Drill Shot requires a target")
        deal_damage(target, 3, source_id=context.source.card_id, game=context.game)

    def lightning_bolt(context: SpellContext, target: Optional[object]) -> None:
        if target is None:
            raise ValueError("Lightning Bolt requires a target")
        deal_damage(target, 3, source_id=context.source.card_id, game=context.game)

    def giant_growth(context: SpellContext, target: Optional[object]) -> None:
        if target is None:
            raise ValueError("Giant Growth requires a target")
        if isinstance(target, Card) and target.is_creature():
            # Simplified: Permanent buff for now
            if target.power is not None:
                target.power += 3
            if target.toughness is not None:
                target.toughness += 3

    def combat_trick(context: SpellContext, target: Optional[object]) -> None:
        # +3/+3 UNTIL END OF TURN — a real instant-speed combat trick (unlike the buggy
        # permanent-buff giant_growth above). Used by the instant-timing study deck.
        if target is None or not (isinstance(target, Card) and target.is_creature()):
            raise ValueError("Combat Trick requires a creature target")
        from .card import TemporaryEffect
        target.temporary_effects.append(TemporaryEffect(power_mod=3, toughness_mod=3))

    def searing_blast(context: SpellContext, target: Optional[object]) -> None:
        # L5 novel card: 5 damage (a damage-class effect vector the agent never trained on).
        if target is None:
            raise ValueError("Searing Blast requires a target")
        deal_damage(target, 5, source_id=context.source.card_id, game=context.game)

    def wild_surge(context: SpellContext, target: Optional[object]) -> None:
        # L5 novel card: +2/+2 EOT (a buff-class effect vector with a novel magnitude).
        if target is None or not (isinstance(target, Card) and target.is_creature()):
            raise ValueError("Wild Surge requires a creature target")
        from .card import TemporaryEffect
        target.temporary_effects.append(TemporaryEffect(power_mod=2, toughness_mod=2))

    register_spell_effect("Drill Shot", drill_shot)
    register_spell_effect("Lightning Bolt", lightning_bolt)
    register_spell_effect("Searing Blast", searing_blast)  # L5 novel damage card (5 dmg)
    register_spell_effect("Wild Surge", wild_surge)         # L5 novel buff card (+2/+2)
    # Volt Strike is a deliberate same-effect, different-name twin of Lightning Bolt
    # (3 damage). It exists for the card-understanding TRANSFER eval: train on Bolt, eval
    # on Volt Strike — if timing holds, the policy learned the effect, not the card name.
    # Its effect signature is registered identically in effect_descriptors.py.
    register_spell_effect("Volt Strike", lightning_bolt)
    # Thornblast: a GREEN-flavored 3-damage burn with a brand-new name, for the L4a
    # transfer eval (green_read) — different cards, same effect class (damage).
    register_spell_effect("Thornblast", lightning_bolt)
    # More 3-damage burns under distinct names/colors for MULTI-FLAVOR training: the card
    # identity is randomized per episode so only the (constant) effect descriptor is a
    # stable signal. "Sun Lance" (white) is held OUT of training as the L4a transfer flavor.
    register_spell_effect("Frost Jolt", lightning_bolt)   # blue, train
    register_spell_effect("Sun Lance", lightning_bolt)    # white, HELD-OUT transfer flavor
    register_spell_effect("Giant Growth", giant_growth)
    register_spell_effect("Combat Trick", combat_trick)

    # Treasure token: sacrifice to add one mana of any color
    def sacrifice_treasure(ctx: ActivatedAbilityContext, target: Optional[object]) -> None:
        controller = ctx.controller
        controller.add_mana("W", 1)  # Simplified: adds W (any color)
        owner = ctx.game.player(ctx.source.owner_id)
        graveyard = owner.zone(ZoneType.GRAVEYARD)
        ctx.game.action.change_zone(ctx.source, graveyard, cause="sacrifice")

    register_activated_ability("Treasure", ActivatedAbilityTemplate(
        key="sacrifice_treasure",
        effect=sacrifice_treasure,
        description="Sacrifice this artifact: Add one mana of any color.",
    ))

    # Food token: pay {2}, sacrifice to gain 3 life
    def sacrifice_food(ctx: ActivatedAbilityContext, target: Optional[object]) -> None:
        controller = ctx.controller
        controller.gain_life(3)
        owner = ctx.game.player(ctx.source.owner_id)
        graveyard = owner.zone(ZoneType.GRAVEYARD)
        ctx.game.action.change_zone(ctx.source, graveyard, cause="sacrifice")

    register_activated_ability("Food", ActivatedAbilityTemplate(
        key="sacrifice_food",
        effect=sacrifice_food,
        mana_cost="2",
        description="{2}, Sacrifice this artifact: You gain 3 life.",
    ))

    # --- Removal spells (W4) ---
    from .effects import destroy_creature, exile_permanent, bounce_permanent

    def murder(context: SpellContext, target: Optional[object]) -> None:
        if target is None:
            raise ValueError("Murder requires a target")
        if isinstance(target, Card) and target.is_creature():
            destroy_creature(context.game, target)

    def doom_blade(context: SpellContext, target: Optional[object]) -> None:
        if target is None:
            raise ValueError("Doom Blade requires a target")
        if isinstance(target, Card) and target.is_creature():
            # TODO: check nonblack restriction when color system exists
            destroy_creature(context.game, target)

    def swords_to_plowshares(context: SpellContext, target: Optional[object]) -> None:
        if target is None:
            raise ValueError("Swords to Plowshares requires a target")
        if isinstance(target, Card) and target.is_creature():
            power = target.power or 0
            controller_id = target.controller_id or target.owner_id
            controller = context.game.player(controller_id)
            exile_permanent(context.game, target)
            controller.gain_life(power)

    def unsummon(context: SpellContext, target: Optional[object]) -> None:
        if target is None:
            raise ValueError("Unsummon requires a target")
        if isinstance(target, Card) and target.is_creature():
            bounce_permanent(context.game, target)

    register_spell_effect("Murder", murder)
    register_spell_effect("Doom Blade", doom_blade)
    register_spell_effect("Swords to Plowshares", swords_to_plowshares)
    register_spell_effect("Unsummon", unsummon)

    # --- Counterspells (W4) ---
    from .effects import counter_spell

    def cancel(context: SpellContext, target: Optional[object]) -> None:
        if target is None:
            raise ValueError("Cancel requires a target")
        if isinstance(target, Card):
            counter_spell(context.game, target)

    def negate(context: SpellContext, target: Optional[object]) -> None:
        if target is None:
            raise ValueError("Negate requires a target")
        if isinstance(target, Card):
            # Negate only counters noncreature spells
            if not target.is_creature():
                counter_spell(context.game, target)

    register_spell_effect("Cancel", cancel)
    register_spell_effect("Negate", negate)

    # ---------------------------------------------------------------
    # Sprint 2 — W1: Trigger Test Cards
    # ---------------------------------------------------------------

    # Soul Warden: "Whenever a creature enters the battlefield, you gain 1 life."
    register_triggered_ability("Soul Warden", TriggeredAbilityTemplate(
        event_type=EventType.CREATURE_ENTERS,
        condition_factory=lambda ctx: lambda event: True,
        effect_factory=lambda ctx: lambda event: ctx.controller.gain_life(1),
        description="Whenever a creature enters the battlefield, you gain 1 life.",
    ))

    # Blood Artist: "Whenever a creature dies, target opponent loses 1 life and you gain 1 life."
    def _blood_artist_effect_factory(ctx: PermanentContext) -> Callable[[Event], None]:
        def effect(event: Event) -> None:
            opponents = ctx.game.opponents(ctx.controller.player_id)
            for opp in opponents:
                opp.lose_life(1)
            ctx.controller.gain_life(1)
        return effect

    register_triggered_ability("Blood Artist", TriggeredAbilityTemplate(
        event_type=EventType.CREATURE_DIES,
        condition_factory=lambda ctx: lambda event: True,
        effect_factory=_blood_artist_effect_factory,
        description="Whenever a creature dies, target opponent loses 1 life and you gain 1 life.",
    ))

    # Firebrand Archer: "Whenever you cast a noncreature spell, deal 1 damage to each opponent."
    def _firebrand_condition_factory(ctx: PermanentContext) -> Callable[[Event], bool]:
        controller_id = ctx.controller.player_id
        def condition(event: Event) -> bool:
            return event.payload.get("controller_id") == controller_id
        return condition

    def _firebrand_effect_factory(ctx: PermanentContext) -> Callable[[Event], None]:
        def effect(event: Event) -> None:
            opponents = ctx.game.opponents(ctx.controller.player_id)
            for opp in opponents:
                deal_damage(opp, 1, source_id=ctx.permanent.card_id, game=ctx.game)
        return effect

    register_triggered_ability("Firebrand Archer", TriggeredAbilityTemplate(
        event_type=EventType.NONCREATURE_CAST,
        condition_factory=_firebrand_condition_factory,
        effect_factory=_firebrand_effect_factory,
        description="Whenever you cast a noncreature spell, Firebrand Archer deals 1 damage to each opponent.",
    ))

    # LTB test card: "Burglar Rat Variant" — "When ~ leaves the battlefield, each opponent discards a card."
    def _ltb_condition_factory(ctx: PermanentContext) -> Callable[[Event], bool]:
        card_id = ctx.permanent.card_id
        def condition(event: Event) -> bool:
            return event.payload.get("card_id") == card_id
        return condition

    def _ltb_effect_factory(ctx: PermanentContext) -> Callable[[Event], None]:
        def effect(event: Event) -> None:
            opponents = ctx.game.opponents(ctx.controller.player_id)
            for opp in opponents:
                hand = opp.zone(ZoneType.HAND)
                if len(hand.cards) > 0:
                    discard_card = hand.cards[0]
                    ctx.game.action.change_zone(discard_card, opp.zone(ZoneType.GRAVEYARD), cause="discard-ltb")
        return effect

    register_triggered_ability("Burglar Rat Variant", TriggeredAbilityTemplate(
        event_type=EventType.PERMANENT_LEAVES,
        condition_factory=_ltb_condition_factory,
        effect_factory=_ltb_effect_factory,
        description="When Burglar Rat Variant leaves the battlefield, each opponent discards a card.",
    ))

    # Combat trigger test: "Battle Rager" — "Whenever ~ attacks, [controller gains 1 life]"
    def _attack_trigger_condition(ctx: PermanentContext) -> Callable[[Event], bool]:
        card_id = ctx.permanent.card_id
        def condition(event: Event) -> bool:
            return event.payload.get("card_id") == card_id
        return condition

    def _attack_trigger_effect(ctx: PermanentContext) -> Callable[[Event], None]:
        def effect(event: Event) -> None:
            ctx.controller.gain_life(1)
        return effect

    register_triggered_ability("Battle Rager", TriggeredAbilityTemplate(
        event_type=EventType.ATTACK_DECLARED,
        condition_factory=_attack_trigger_condition,
        effect_factory=_attack_trigger_effect,
        description="Whenever Battle Rager attacks, you gain 1 life.",
    ))

    # Combat damage trigger: "Shadowmage Infiltrator" — "Whenever ~ deals combat damage to a player, draw a card."
    def _combat_damage_condition(ctx: PermanentContext) -> Callable[[Event], bool]:
        card_id = ctx.permanent.card_id
        def condition(event: Event) -> bool:
            return event.payload.get("source_id") == card_id
        return condition

    def _combat_damage_effect(ctx: PermanentContext) -> Callable[[Event], None]:
        def effect(event: Event) -> None:
            ctx.game.action.draw_cards(ctx.controller, 1)
        return effect

    register_triggered_ability("Shadowmage Infiltrator", TriggeredAbilityTemplate(
        event_type=EventType.COMBAT_DAMAGE_DEALT,
        condition_factory=_combat_damage_condition,
        effect_factory=_combat_damage_effect,
        description="Whenever Shadowmage Infiltrator deals combat damage to a player, draw a card.",
    ))

    # --- Named Mechanics Cards (W2) ---
    from .card import TemporaryEffect

    # Scythe Leopard: Landfall — +1/+1 until end of turn
    def _scythe_leopard_effect(ctx: PermanentContext) -> Callable[[Event], None]:
        permanent = ctx.permanent

        def apply(event: Event) -> None:
            permanent.temporary_effects.append(TemporaryEffect(power_mod=1, toughness_mod=1))

        return apply

    register_landfall_ability("Scythe Leopard", _scythe_leopard_effect)

    # Territorial Scythecat: Landfall — +1/+1 until end of turn
    def _territorial_scythecat_effect(ctx: PermanentContext) -> Callable[[Event], None]:
        permanent = ctx.permanent

        def apply(event: Event) -> None:
            permanent.temporary_effects.append(TemporaryEffect(power_mod=1, toughness_mod=1))

        return apply

    register_landfall_ability("Territorial Scythecat", _territorial_scythecat_effect)

    # Monastery Swiftspear: Prowess
    register_prowess_ability("Monastery Swiftspear")

    # Stormchaser Drake: Prowess
    register_prowess_ability("Stormchaser Drake")

    # --- Raid Cards ---
    from .token import create_token

    # Mardu Hordechief: Raid — create 1/1 white Warrior token
    def _mardu_hordechief_etb(ctx: PermanentContext) -> None:
        if check_raid(ctx.game, ctx.controller):
            create_token(
                game=ctx.game,
                name="Warrior",
                types=("Creature",),
                subtypes=("Warrior",),
                power=1,
                toughness=1,
                controller=ctx.controller,
            )

    register_enter_the_battlefield_effect("Mardu Hordechief", _mardu_hordechief_etb)

    # Wingmate Roc: Raid — create 3/4 white Bird creature token with flying
    def _wingmate_roc_etb(ctx: PermanentContext) -> None:
        if check_raid(ctx.game, ctx.controller):
            token = create_token(
                game=ctx.game,
                name="Bird",
                types=("Creature",),
                subtypes=("Bird",),
                power=3,
                toughness=4,
                controller=ctx.controller,
            )
            token.keywords.add("FLYING")

    register_enter_the_battlefield_effect("Wingmate Roc", _wingmate_roc_etb)

    # --- Werebear (W3: Threshold test card) ---

    def werebear_tap_mana(ctx: ActivatedAbilityContext, target: Optional[object]) -> None:
        ctx.controller.add_mana("G", 1)

    register_activated_ability("Werebear", ActivatedAbilityTemplate(
        key="tap_mana",
        effect=werebear_tap_mana,
        cost_tap=True,
        is_mana_ability=True,
        description="{T}: Add {G}.",
    ))

    def werebear_effect(game: "Game", card: Card, controller: Player) -> None:
        if has_threshold(controller):
            card.power = 4
            card.toughness = 4
        else:
            card.power = 1
            card.toughness = 1

    register_enchantment_effect("Werebear", werebear_effect)

    # --- Tragic Slip (W3: Morbid test card) ---

    def tragic_slip(context: SpellContext, target: Optional[object]) -> None:
        if target is None:
            raise ValueError("Tragic Slip requires a target")
        if isinstance(target, Card) and target.is_creature():
            if has_morbid(context.game):
                target.temporary_effects.append(TemporaryEffect(power_mod=-13, toughness_mod=-13))
            else:
                target.temporary_effects.append(TemporaryEffect(power_mod=-1, toughness_mod=-1))

    register_spell_effect("Tragic Slip", tragic_slip)

    # --- Firebolt (W3: Flashback sorcery — deal 2 damage) ---

    def firebolt(context: SpellContext, target: Optional[object]) -> None:
        if target is None:
            raise ValueError("Firebolt requires a target")
        deal_damage(target, 2)

    register_spell_effect("Firebolt", firebolt)

    # --- Think Twice (W3: Flashback instant — draw a card) ---

    def think_twice(context: SpellContext, target: Optional[object]) -> None:
        context.game.action.draw_cards(context.controller, 1)

    register_spell_effect("Think Twice", think_twice)

    # --- Kicker cards (W4 Sprint 2) ---

    def goblin_bushwhacker_etb(context: PermanentContext) -> None:
        """If kicked, all creatures you control get +1/+0 and haste until EOT."""
        if not context.permanent.was_kicked:
            return
        battlefield = context.controller.zone(ZoneType.BATTLEFIELD)
        for card in battlefield:
            if card.is_creature():
                card.temporary_effects.append(
                    TemporaryEffect(power_mod=1, keywords_granted={"HASTE"})
                )

    register_enter_the_battlefield_effect("Goblin Bushwhacker", goblin_bushwhacker_etb)

    def burst_lightning(context: SpellContext, target: Optional[object]) -> None:
        """Deals 2 damage (4 if kicked) to any target."""
        if target is None:
            raise ValueError("Burst Lightning requires a target")
        damage = 4 if context.source.was_kicked else 2
        deal_damage(target, damage)

    register_spell_effect("Burst Lightning", burst_lightning)

    def fireball(context: SpellContext, target: Optional[object]) -> None:
        """Deal X damage to any target."""
        if target is None:
            raise ValueError("Fireball requires a target")
        deal_damage(target, context.source.x_value)

    register_spell_effect("Fireball", fireball)

    def apocalypse_hydra_etb(context: PermanentContext) -> None:
        """Enters the battlefield with X +1/+1 counters."""
        x = context.permanent.x_value
        if x > 0:
            context.permanent.add_counters("P1P1", x)

    register_enter_the_battlefield_effect("Apocalypse Hydra", apocalypse_hydra_etb)

    def frost_breath(context: SpellContext, target: Optional[object]) -> None:
        """Tap target creature and put a stun counter on it."""
        if target is None:
            raise ValueError("Frost Breath requires a target")
        if isinstance(target, Card) and target.is_creature():
            target.tap()
            target.add_counters("STUN", 1)

    register_spell_effect("Frost Breath", frost_breath)

    def grim_affliction(context: SpellContext, target: Optional[object]) -> None:
        """Put a -1/-1 counter on target creature."""
        if target is None:
            raise ValueError("Grim Affliction requires a target")
        if isinstance(target, Card) and target.is_creature():
            target.add_counters("M1M1", 1)

    register_spell_effect("Grim Affliction", grim_affliction)


_register_default_content()
