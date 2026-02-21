"""AbilityEngine — dispatch parsed ability params to handler functions."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Callable, Dict, Optional

from .api_types import ApiType

if TYPE_CHECKING:
    from ..game import Game
    from ..player import Player
    from ..card import Card


@dataclass
class AbilityContext:
    """Bundle of state passed to every ApiType handler."""

    game: Any           # Game instance (or None in tests)
    controller: Any     # Player who controls the ability
    card: Any           # Source card
    target: Any         # Selected target (card, player, or None)
    params: Dict[str, str]  # Parsed ability params (NumDmg$, Defined$, etc.)


HandlerFn = Callable[[AbilityContext], None]


class AbilityEngine:
    """Registry + dispatcher for ApiType → handler functions.

    Usage::

        engine = AbilityEngine()
        engine.register_handler(ApiType.DealDamage, deal_damage_handler)
        engine.execute({"api_type": "DealDamage", "NumDmg$": "3"}, game, player, card, target)
    """

    def __init__(self) -> None:
        self._handlers: Dict[ApiType, HandlerFn] = {}

    def register_handler(self, api_type: ApiType, handler: HandlerFn) -> None:
        """Register a handler function for an ApiType."""
        self._handlers[api_type] = handler

    def execute(
        self,
        params: Dict[str, str],
        game: Any,
        controller: Any,
        card: Any,
        target: Any = None,
    ) -> None:
        """Look up the api_type from *params* and dispatch to the registered handler."""
        api_type_str = params.get("api_type", "")
        try:
            api_type = ApiType(api_type_str)
        except ValueError:
            raise ValueError(f"Unknown ApiType: {api_type_str!r}")

        handler = self._handlers.get(api_type)
        if handler is None:
            raise ValueError(f"No handler registered for ApiType.{api_type.name}")

        ctx = AbilityContext(
            game=game,
            controller=controller,
            card=card,
            target=target,
            params=params,
        )
        handler(ctx)

    def resolve_svar(
        self,
        svar_value: str,
        game: Any,
        controller: Any,
        card: Any,
        target: Any = None,
    ) -> None:
        """Parse a DB$ sub-ability string and execute it.

        Example svar_value: ``"DB$ GainLife | Defined$ You | LifeAmount$ 1"``
        """
        params = _parse_svar_string(svar_value)
        self.execute(params, game, controller, card, target)


def _parse_svar_string(svar_value: str) -> Dict[str, str]:
    """Parse a pipe-delimited ability string into a params dict.

    ``"DB$ GainLife | Defined$ You | LifeAmount$ 1"``
    → ``{"api_type": "GainLife", "Defined$": "You", "LifeAmount$": "1"}``
    """
    params: Dict[str, str] = {}
    parts = [p.strip() for p in svar_value.split("|")]
    for part in parts:
        if not part:
            continue
        # First part is the ability type declaration: "DB$ GainLife" or "SP$ DealDamage"
        if "$" in part:
            key, _, value = part.partition("$")
            key = key.strip()
            value = value.strip()
            if key in ("DB", "SP", "AB"):
                params["api_type"] = value
            else:
                params[f"{key}$"] = value
    return params
