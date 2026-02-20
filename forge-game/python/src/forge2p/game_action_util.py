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
        triggers.append(Trigger(template.event_type, condition, effect, template.description))
    return triggers


def register_enchantment_effect(card_name: str, handler: EnchantmentEffectFn) -> None:
    """Register a continuous effect for a named enchantment."""

    _ENCHANTMENT_EFFECTS[card_name.lower()] = handler


def get_enchantment_effect(card_name: str) -> Optional[EnchantmentEffectFn]:
    """Look up a registered enchantment continuous effect by card name."""

    return _ENCHANTMENT_EFFECTS.get(card_name.lower())


def deal_damage(target: object, amount: int) -> None:
    """Deal damage to a player or permanent."""

    if amount <= 0:
        return
    if isinstance(target, Player):
        target.lose_life(amount)
        return
    if isinstance(target, Card):
        target.mark_damage(amount)
        return
    raise ValueError("Unsupported damage target type")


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


def _register_default_content() -> None:
    """Populate the registries with the minimal self-play card pool."""

    def drill_shot(context: SpellContext, target: Optional[object]) -> None:
        if target is None:
            raise ValueError("Drill Shot requires a target")
        deal_damage(target, 3)

    def lightning_bolt(context: SpellContext, target: Optional[object]) -> None:
        if target is None:
            raise ValueError("Lightning Bolt requires a target")
        deal_damage(target, 3)

    def giant_growth(context: SpellContext, target: Optional[object]) -> None:
        if target is None:
            raise ValueError("Giant Growth requires a target")
        if isinstance(target, Card) and target.is_creature():
            # Simplified: Permanent buff for now
            if target.power is not None:
                target.power += 3
            if target.toughness is not None:
                target.toughness += 3

    register_spell_effect("Drill Shot", drill_shot)
    register_spell_effect("Lightning Bolt", lightning_bolt)
    register_spell_effect("Giant Growth", giant_growth)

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

    # --- Kicker cards (W4 Sprint 2) ---
    from .card import TemporaryEffect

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
