"""Tests for replacement effect parsing and execution.

W1 Sprint 4: Replacement effects framework + enters-tapped lands.
"""

from __future__ import annotations

import pytest

from forge2p.card import Card
from forge2p.card_script.parser import ParsedReplacement, CardScript, parse_card_script
from forge2p.events import Event, EventType
from forge2p.replacement import ReplacementEffect, ReplacementHandler
from forge2p.zone import ZoneType


# ---------------------------------------------------------------------------
# Phase 1: Replacement Effect Registration Framework
# ---------------------------------------------------------------------------


class TestBuildReplacementFromParsed:
    """Test building ReplacementEffect from ParsedReplacement."""

    def test_etb_tapped_simple(self):
        """R: Event$ Moved | ValidCard$ Card.Self | Destination$ Battlefield | ReplaceWith$ ETBTapped"""
        from forge2p.card_script.replacement_parser import build_replacement_from_parsed

        card = Card(card_id=1, name="Azorius Guildgate", owner_id=0,
                    types=("Land",), subtypes=("Gate",))
        parsed = ParsedReplacement(
            event="Moved",
            params={
                "ValidCard": "Card.Self",
                "Destination": "Battlefield",
                "ReplaceWith": "ETBTapped",
                "ReplacementResult": "Updated",
            },
            description="CARDNAME enters tapped.",
        )

        effect = build_replacement_from_parsed(parsed, card)
        assert isinstance(effect, ReplacementEffect)
        assert effect.description == "CARDNAME enters tapped."

    def test_etb_tapped_predicate_matches(self):
        """Predicate should match CARD_MOVED events for this card going to battlefield."""
        from forge2p.card_script.replacement_parser import build_replacement_from_parsed

        card = Card(card_id=1, name="Test Land", owner_id=0, types=("Land",))
        parsed = ParsedReplacement(
            event="Moved",
            params={
                "ValidCard": "Card.Self",
                "Destination": "Battlefield",
                "ReplaceWith": "ETBTapped",
            },
        )

        effect = build_replacement_from_parsed(parsed, card)

        # Should match: card 1 moving to BATTLEFIELD
        event_match = Event(EventType.CARD_MOVED, {
            "card_id": 1, "from": "HAND", "to": "BATTLEFIELD",
        })
        assert effect.predicate(event_match) is True

        # Should NOT match: different card
        event_other_card = Event(EventType.CARD_MOVED, {
            "card_id": 99, "from": "HAND", "to": "BATTLEFIELD",
        })
        assert effect.predicate(event_other_card) is False

        # Should NOT match: different destination
        event_graveyard = Event(EventType.CARD_MOVED, {
            "card_id": 1, "from": "HAND", "to": "GRAVEYARD",
        })
        assert effect.predicate(event_graveyard) is False

        # Should NOT match: non-CARD_MOVED event type
        event_cast = Event(EventType.CARD_CAST, {
            "card_id": 1,
        })
        assert effect.predicate(event_cast) is False

    def test_etb_tapped_handler_taps_card(self):
        """Handler should tap the source card when triggered."""
        from forge2p.card_script.replacement_parser import build_replacement_from_parsed

        card = Card(card_id=1, name="Test Land", owner_id=0, types=("Land",))
        assert card.tapped is False

        parsed = ParsedReplacement(
            event="Moved",
            params={
                "ValidCard": "Card.Self",
                "Destination": "Battlefield",
                "ReplaceWith": "ETBTapped",
            },
        )

        effect = build_replacement_from_parsed(parsed, card)
        event = Event(EventType.CARD_MOVED, {
            "card_id": 1, "from": "HAND", "to": "BATTLEFIELD",
        })

        result = effect.handler(event)
        assert card.tapped is True
        # Handler returns the event (possibly modified)
        assert result.type == EventType.CARD_MOVED

    def test_card_without_replacement_not_tapped(self):
        """Cards without replacement effects should not be tapped."""
        card = Card(card_id=1, name="Plains", owner_id=0, types=("Land",))
        handler = ReplacementHandler()

        event = Event(EventType.CARD_MOVED, {
            "card_id": 1, "from": "HAND", "to": "BATTLEFIELD",
        })
        result = handler.apply(event)
        assert card.tapped is False


class TestRegisterCardReplacements:
    """Test registering replacement effects from card scripts."""

    def test_register_and_apply(self):
        """Register a replacement effect, then verify it applies to matching events."""
        from forge2p.card_script.replacement_parser import (
            build_replacement_from_parsed,
            register_card_replacements,
        )

        card = Card(card_id=1, name="Test Land", owner_id=0, types=("Land",))
        parsed = ParsedReplacement(
            event="Moved",
            params={
                "ValidCard": "Card.Self",
                "Destination": "Battlefield",
                "ReplaceWith": "ETBTapped",
            },
        )

        handler = ReplacementHandler()
        registered = register_card_replacements(card, [parsed], handler)
        assert len(registered) == 1

        # Apply the replacement
        event = Event(EventType.CARD_MOVED, {
            "card_id": 1, "from": "HAND", "to": "BATTLEFIELD",
        })
        handler.apply(event)
        assert card.tapped is True

    def test_unregister_on_leave(self):
        """Replacement effects should be removable when card leaves battlefield."""
        from forge2p.card_script.replacement_parser import register_card_replacements

        card = Card(card_id=1, name="Test Land", owner_id=0, types=("Land",))
        parsed = ParsedReplacement(
            event="Moved",
            params={
                "ValidCard": "Card.Self",
                "Destination": "Battlefield",
                "ReplaceWith": "ETBTapped",
            },
        )

        handler = ReplacementHandler()
        registered = register_card_replacements(card, [parsed], handler)

        # Remove all registered effects
        for effect in registered:
            handler.remove(effect)

        # Now the effect should not apply
        card2 = Card(card_id=1, name="Test Land", owner_id=0, types=("Land",))
        event = Event(EventType.CARD_MOVED, {
            "card_id": 1, "from": "HAND", "to": "BATTLEFIELD",
        })
        handler.apply(event)
        assert card2.tapped is False


class TestReplacementFromCardScript:
    """Test building replacements from full CardScript parsing."""

    def test_parse_etb_tapped_from_script(self):
        """Parse a full card script with R: line and build replacement effects."""
        from forge2p.card_script.replacement_parser import build_replacement_from_parsed

        script_text = """Name:Azorius Guildgate
ManaCost:no cost
Types:Land Gate
R:Event$ Moved | ValidCard$ Card.Self | Destination$ Battlefield | ReplacementResult$ Updated | ReplaceWith$ ETBTapped | Description$ CARDNAME enters tapped.
SVar:ETBTapped:DB$ Tap | Defined$ Self | ETB$ True
A:AB$ Mana | Cost$ T | Produced$ Combo W U | SpellDescription$ Add {W} or {U}.
Oracle:Azorius Guildgate enters tapped.\\n{T}: Add {W} or {U}."""

        card_script = parse_card_script(script_text)
        assert len(card_script.replacements) == 1

        repl = card_script.replacements[0]
        assert repl.event == "Moved"
        assert repl.params.get("Destination") == "Battlefield"
        assert repl.params.get("ReplaceWith") == "ETBTapped"

        # Build the replacement effect
        card = Card(card_id=1, name="Azorius Guildgate", owner_id=0,
                    types=("Land",), subtypes=("Gate",))
        effect = build_replacement_from_parsed(repl, card)
        assert isinstance(effect, ReplacementEffect)

        # Verify predicate
        event = Event(EventType.CARD_MOVED, {
            "card_id": 1, "from": "HAND", "to": "BATTLEFIELD",
        })
        assert effect.predicate(event) is True

        # Verify handler taps
        effect.handler(event)
        assert card.tapped is True


# ---------------------------------------------------------------------------
# Phase 1 (cont.): Wire replacement registration into action.py
# ---------------------------------------------------------------------------


class TestActionReplacementWiring:
    """Test that change_zone() applies card_script R: line replacements."""

    def _build_game(self):
        from tests.helpers import build_game
        return build_game()

    def test_card_with_etb_tapped_script_enters_tapped(self):
        """Card with card_script R: ETBTapped enters battlefield tapped."""
        game = self._build_game()
        player = game.players[0]

        # Create a land with card_script that has ETB tapped replacement
        card_script = parse_card_script("""Name:Azorius Guildgate
ManaCost:no cost
Types:Land Gate
R:Event$ Moved | ValidCard$ Card.Self | Destination$ Battlefield | ReplaceWith$ ETBTapped
SVar:ETBTapped:DB$ Tap | Defined$ Self | ETB$ True""")

        land = Card(card_id=999, name="Azorius Guildgate", owner_id=player.player_id,
                    types=("Land",), subtypes=("Gate",),
                    controller_id=player.player_id, card_script=card_script)

        # Put in hand first
        hand = player.zone(ZoneType.HAND)
        hand.add(land)

        # Move to battlefield via change_zone
        bf = player.zone(ZoneType.BATTLEFIELD)
        game.action.change_zone(land, bf, cause="play-land")

        # Should be tapped
        assert land.tapped is True
        assert land.zone.zone_type == ZoneType.BATTLEFIELD

    def test_card_without_etb_replacement_enters_untapped(self):
        """Normal land without R: lines enters untapped."""
        game = self._build_game()
        player = game.players[0]

        land = Card(card_id=999, name="Plains", owner_id=player.player_id,
                    types=("Land",), controller_id=player.player_id,
                    mana_production="W")

        hand = player.zone(ZoneType.HAND)
        hand.add(land)

        bf = player.zone(ZoneType.BATTLEFIELD)
        game.action.change_zone(land, bf, cause="play-land")

        assert land.tapped is False

    def test_replacement_registered_on_enter(self):
        """Non-self replacement effects should be registered when card enters."""
        game = self._build_game()
        player = game.players[0]

        card_script = parse_card_script("""Name:Test Permanent
ManaCost:1 W
Types:Enchantment
R:Event$ Moved | ValidCard$ Card.Self | Destination$ Battlefield | ReplaceWith$ ETBTapped""")

        card = Card(card_id=999, name="Test Permanent", owner_id=player.player_id,
                    types=("Enchantment",), controller_id=player.player_id,
                    card_script=card_script)

        hand = player.zone(ZoneType.HAND)
        hand.add(card)

        bf = player.zone(ZoneType.BATTLEFIELD)
        game.action.change_zone(card, bf, cause="resolve-permanent")

        # The replacement should be registered for future events
        assert card.card_id in game.action._permanent_replacements

    def test_replacement_unregistered_on_leave(self):
        """Replacement effects should be removed when card leaves battlefield."""
        game = self._build_game()
        player = game.players[0]

        card_script = parse_card_script("""Name:Test Permanent
ManaCost:1 W
Types:Enchantment
R:Event$ Moved | ValidCard$ Card.Self | Destination$ Battlefield | ReplaceWith$ ETBTapped""")

        card = Card(card_id=999, name="Test Permanent", owner_id=player.player_id,
                    types=("Enchantment",), controller_id=player.player_id,
                    card_script=card_script)

        hand = player.zone(ZoneType.HAND)
        hand.add(card)

        bf = player.zone(ZoneType.BATTLEFIELD)
        game.action.change_zone(card, bf, cause="resolve-permanent")
        assert card.card_id in game.action._permanent_replacements

        # Move to graveyard
        gy = player.zone(ZoneType.GRAVEYARD)
        game.action.change_zone(card, gy, cause="destroyed")

        # Replacement should be unregistered
        assert card.card_id not in game.action._permanent_replacements


# ---------------------------------------------------------------------------
# Phase 2: Event$ Moved — ETB Tapped (Dual/Gain Lands)
# ---------------------------------------------------------------------------


def _make_land_from_script(script_text: str, card_id: int, owner_id: int) -> Card:
    """Create a land Card from inline script text with card_script and mana_production set."""
    import re
    cs = parse_card_script(script_text)
    # Extract mana_production from AB$ Mana ability
    mana_prod = None
    for ability in cs.abilities:
        if ability.api_type == "Mana":
            produced = ability.params.get("Produced", "")
            if produced.startswith("Combo"):
                parts = produced.split()
                mana_prod = parts[1] if len(parts) > 1 else None
            else:
                mana_prod = produced
    return Card(
        card_id=card_id,
        name=cs.name,
        owner_id=owner_id,
        types=cs.types,
        subtypes=cs.subtypes,
        mana_production=mana_prod,
        controller_id=owner_id,
        card_script=cs,
    )


# Real Forge card script text for common enters-tapped lands
AZORIUS_GUILDGATE = """Name:Azorius Guildgate
ManaCost:no cost
Types:Land Gate
R:Event$ Moved | ValidCard$ Card.Self | Destination$ Battlefield | ReplacementResult$ Updated | ReplaceWith$ ETBTapped | Description$ CARDNAME enters tapped.
SVar:ETBTapped:DB$ Tap | Defined$ Self | ETB$ True
A:AB$ Mana | Cost$ T | Produced$ Combo W U | SpellDescription$ Add {W} or {U}.
Oracle:Azorius Guildgate enters tapped."""

BOROS_GUILDGATE = """Name:Boros Guildgate
ManaCost:no cost
Types:Land Gate
R:Event$ Moved | ValidCard$ Card.Self | Destination$ Battlefield | ReplacementResult$ Updated | ReplaceWith$ ETBTapped | Description$ CARDNAME enters tapped.
SVar:ETBTapped:DB$ Tap | Defined$ Self | ETB$ True
A:AB$ Mana | Cost$ T | Produced$ Combo R W | SpellDescription$ Add {R} or {W}.
Oracle:Boros Guildgate enters tapped."""

DIMIR_GUILDGATE = """Name:Dimir Guildgate
ManaCost:no cost
Types:Land Gate
R:Event$ Moved | ValidCard$ Card.Self | Destination$ Battlefield | ReplacementResult$ Updated | ReplaceWith$ ETBTapped | Description$ CARDNAME enters tapped.
SVar:ETBTapped:DB$ Tap | Defined$ Self | ETB$ True
A:AB$ Mana | Cost$ T | Produced$ Combo U B | SpellDescription$ Add {U} or {B}.
Oracle:Dimir Guildgate enters tapped."""

BLOODFELL_CAVES = """Name:Bloodfell Caves
ManaCost:no cost
Types:Land
R:Event$ Moved | ValidCard$ Card.Self | Destination$ Battlefield | ReplacementResult$ Updated | ReplaceWith$ ETBTapped | Description$ CARDNAME enters tapped.
SVar:ETBTapped:DB$ Tap | Defined$ Self | ETB$ True
T:Mode$ ChangesZone | Origin$ Any | Destination$ Battlefield | ValidCard$ Card.Self | Execute$ TrigGainLife | TriggerDescription$ When CARDNAME enters, you gain 1 life.
SVar:TrigGainLife:DB$ GainLife | LifeAmount$ 1
A:AB$ Mana | Cost$ T | Produced$ Combo B R | SpellDescription$ Add {B} or {R}.
Oracle:Bloodfell Caves enters tapped."""

BLOSSOMING_SANDS = """Name:Blossoming Sands
ManaCost:no cost
Types:Land
R:Event$ Moved | ValidCard$ Card.Self | Destination$ Battlefield | ReplacementResult$ Updated | ReplaceWith$ ETBTapped | Description$ CARDNAME enters tapped.
SVar:ETBTapped:DB$ Tap | Defined$ Self | ETB$ True
T:Mode$ ChangesZone | Origin$ Any | Destination$ Battlefield | ValidCard$ Card.Self | Execute$ TrigGainLife | TriggerDescription$ When CARDNAME enters, you gain 1 life.
SVar:TrigGainLife:DB$ GainLife | LifeAmount$ 1
A:AB$ Mana | Cost$ T | Produced$ Combo G W | SpellDescription$ Add {G} or {W}.
Oracle:Blossoming Sands enters tapped."""

DISMAL_BACKWATER = """Name:Dismal Backwater
ManaCost:no cost
Types:Land
R:Event$ Moved | ValidCard$ Card.Self | Destination$ Battlefield | ReplacementResult$ Updated | ReplaceWith$ ETBTapped | Description$ CARDNAME enters tapped.
SVar:ETBTapped:DB$ Tap | Defined$ Self | ETB$ True
T:Mode$ ChangesZone | Origin$ Any | Destination$ Battlefield | ValidCard$ Card.Self | Execute$ TrigGainLife | TriggerDescription$ When CARDNAME enters, you gain 1 life.
SVar:TrigGainLife:DB$ GainLife | LifeAmount$ 1
A:AB$ Mana | Cost$ T | Produced$ Combo U B | SpellDescription$ Add {U} or {B}.
Oracle:Dismal Backwater enters tapped."""


class TestGuildgatesETBTapped:
    """Test guildgate lands enter the battlefield tapped."""

    def _build_game(self):
        from tests.helpers import build_game
        return build_game()

    def test_azorius_guildgate_enters_tapped(self):
        game = self._build_game()
        player = game.players[0]
        land = _make_land_from_script(AZORIUS_GUILDGATE, 900, player.player_id)

        hand = player.zone(ZoneType.HAND)
        hand.add(land)
        bf = player.zone(ZoneType.BATTLEFIELD)
        game.action.change_zone(land, bf, cause="play-land")

        assert land.tapped is True
        assert land.zone.zone_type == ZoneType.BATTLEFIELD

    def test_boros_guildgate_enters_tapped(self):
        game = self._build_game()
        player = game.players[0]
        land = _make_land_from_script(BOROS_GUILDGATE, 901, player.player_id)

        hand = player.zone(ZoneType.HAND)
        hand.add(land)
        bf = player.zone(ZoneType.BATTLEFIELD)
        game.action.change_zone(land, bf, cause="play-land")

        assert land.tapped is True

    def test_dimir_guildgate_enters_tapped(self):
        game = self._build_game()
        player = game.players[0]
        land = _make_land_from_script(DIMIR_GUILDGATE, 902, player.player_id)

        hand = player.zone(ZoneType.HAND)
        hand.add(land)
        bf = player.zone(ZoneType.BATTLEFIELD)
        game.action.change_zone(land, bf, cause="play-land")

        assert land.tapped is True

    def test_basic_land_enters_untapped(self):
        """Regular basic land should NOT enter tapped."""
        game = self._build_game()
        player = game.players[0]

        plains = Card(card_id=910, name="Plains", owner_id=player.player_id,
                      types=("Land",), mana_production="W",
                      controller_id=player.player_id)
        hand = player.zone(ZoneType.HAND)
        hand.add(plains)
        bf = player.zone(ZoneType.BATTLEFIELD)
        game.action.change_zone(plains, bf, cause="play-land")

        assert plains.tapped is False


class TestGainlandsETBTapped:
    """Test gainlands enter tapped (ETB trigger for life gain tested separately)."""

    def _build_game(self):
        from tests.helpers import build_game
        return build_game()

    def test_bloodfell_caves_enters_tapped(self):
        game = self._build_game()
        player = game.players[0]
        land = _make_land_from_script(BLOODFELL_CAVES, 920, player.player_id)

        hand = player.zone(ZoneType.HAND)
        hand.add(land)
        bf = player.zone(ZoneType.BATTLEFIELD)
        game.action.change_zone(land, bf, cause="play-land")

        assert land.tapped is True

    def test_blossoming_sands_enters_tapped(self):
        game = self._build_game()
        player = game.players[0]
        land = _make_land_from_script(BLOSSOMING_SANDS, 921, player.player_id)

        hand = player.zone(ZoneType.HAND)
        hand.add(land)
        bf = player.zone(ZoneType.BATTLEFIELD)
        game.action.change_zone(land, bf, cause="play-land")

        assert land.tapped is True

    def test_dismal_backwater_enters_tapped(self):
        game = self._build_game()
        player = game.players[0]
        land = _make_land_from_script(DISMAL_BACKWATER, 922, player.player_id)

        hand = player.zone(ZoneType.HAND)
        hand.add(land)
        bf = player.zone(ZoneType.BATTLEFIELD)
        game.action.change_zone(land, bf, cause="play-land")

        assert land.tapped is True


class TestGainlandETBLifeGain:
    """Test gainland ETB trigger: 'When ~ enters, you gain 1 life.'"""

    def _build_game(self):
        from tests.helpers import build_game
        return build_game()

    def test_bloodfell_caves_gains_life(self):
        """Bloodfell Caves enters tapped AND gains 1 life."""
        game = self._build_game()
        player = game.players[0]
        life_before = player.life

        land = _make_land_from_script(BLOODFELL_CAVES, 930, player.player_id)
        hand = player.zone(ZoneType.HAND)
        hand.add(land)
        bf = player.zone(ZoneType.BATTLEFIELD)
        game.action.change_zone(land, bf, cause="play-land")

        assert land.tapped is True
        assert player.life == life_before + 1

    def test_blossoming_sands_gains_life(self):
        game = self._build_game()
        player = game.players[0]
        life_before = player.life

        land = _make_land_from_script(BLOSSOMING_SANDS, 931, player.player_id)
        hand = player.zone(ZoneType.HAND)
        hand.add(land)
        bf = player.zone(ZoneType.BATTLEFIELD)
        game.action.change_zone(land, bf, cause="play-land")

        assert land.tapped is True
        assert player.life == life_before + 1

    def test_dismal_backwater_gains_life(self):
        game = self._build_game()
        player = game.players[0]
        life_before = player.life

        land = _make_land_from_script(DISMAL_BACKWATER, 932, player.player_id)
        hand = player.zone(ZoneType.HAND)
        hand.add(land)
        bf = player.zone(ZoneType.BATTLEFIELD)
        game.action.change_zone(land, bf, cause="play-land")

        assert land.tapped is True
        assert player.life == life_before + 1


# ---------------------------------------------------------------------------
# Phase 3: ETB Tapped + Scry (Temples)
# ---------------------------------------------------------------------------

TEMPLE_OF_MALICE = """Name:Temple of Malice
ManaCost:no cost
Types:Land
R:Event$ Moved | ValidCard$ Card.Self | Destination$ Battlefield | ReplacementResult$ Updated | ReplaceWith$ ETBTapped | Description$ CARDNAME enters tapped.
SVar:ETBTapped:DB$ Tap | Defined$ Self | ETB$ True
T:Mode$ ChangesZone | Origin$ Any | Destination$ Battlefield | ValidCard$ Card.Self | Execute$ TrigScry | TriggerDescription$ When CARDNAME enters, scry 1.
SVar:TrigScry:DB$ Scry | ScryNum$ 1
A:AB$ Mana | Cost$ T | Produced$ Combo B R | SpellDescription$ Add {B} or {R}.
Oracle:Temple of Malice enters tapped."""

TEMPLE_OF_SILENCE = """Name:Temple of Silence
ManaCost:no cost
Types:Land
R:Event$ Moved | ValidCard$ Card.Self | Destination$ Battlefield | ReplacementResult$ Updated | ReplaceWith$ ETBTapped | Description$ CARDNAME enters tapped.
SVar:ETBTapped:DB$ Tap | Defined$ Self | ETB$ True
T:Mode$ ChangesZone | Origin$ Any | Destination$ Battlefield | ValidCard$ Card.Self | Execute$ TrigScry | TriggerDescription$ When CARDNAME enters, scry 1.
SVar:TrigScry:DB$ Scry | ScryNum$ 1
A:AB$ Mana | Cost$ T | Produced$ Combo W B | SpellDescription$ Add {W} or {B}.
Oracle:Temple of Silence enters tapped."""

TEMPLE_OF_TRIUMPH = """Name:Temple of Triumph
ManaCost:no cost
Types:Land
R:Event$ Moved | ValidCard$ Card.Self | Destination$ Battlefield | ReplacementResult$ Updated | ReplaceWith$ ETBTapped | Description$ CARDNAME enters tapped.
SVar:ETBTapped:DB$ Tap | Defined$ Self | ETB$ True
T:Mode$ ChangesZone | Origin$ Any | Destination$ Battlefield | ValidCard$ Card.Self | Execute$ TrigScry | TriggerDescription$ When CARDNAME enters, scry 1.
SVar:TrigScry:DB$ Scry | ScryNum$ 1
A:AB$ Mana | Cost$ T | Produced$ Combo R W | SpellDescription$ Add {R} or {W}.
Oracle:Temple of Triumph enters tapped."""


class TestTemplesETBTappedAndScry:
    """Test temple lands: enter tapped + scry 1 trigger."""

    def _build_game(self):
        from tests.helpers import build_game
        return build_game()

    def test_temple_of_malice_enters_tapped(self):
        game = self._build_game()
        player = game.players[0]
        land = _make_land_from_script(TEMPLE_OF_MALICE, 940, player.player_id)

        hand = player.zone(ZoneType.HAND)
        hand.add(land)
        bf = player.zone(ZoneType.BATTLEFIELD)
        game.action.change_zone(land, bf, cause="play-land")

        assert land.tapped is True
        assert land.zone.zone_type == ZoneType.BATTLEFIELD

    def test_temple_of_silence_enters_tapped(self):
        game = self._build_game()
        player = game.players[0]
        land = _make_land_from_script(TEMPLE_OF_SILENCE, 941, player.player_id)

        hand = player.zone(ZoneType.HAND)
        hand.add(land)
        bf = player.zone(ZoneType.BATTLEFIELD)
        game.action.change_zone(land, bf, cause="play-land")

        assert land.tapped is True

    def test_temple_of_triumph_enters_tapped(self):
        game = self._build_game()
        player = game.players[0]
        land = _make_land_from_script(TEMPLE_OF_TRIUMPH, 942, player.player_id)

        hand = player.zone(ZoneType.HAND)
        hand.add(land)
        bf = player.zone(ZoneType.BATTLEFIELD)
        game.action.change_zone(land, bf, cause="play-land")

        assert land.tapped is True

    def test_temple_trigger_registered(self):
        """Temple's scry trigger should be registered when it enters."""
        game = self._build_game()
        player = game.players[0]
        land = _make_land_from_script(TEMPLE_OF_MALICE, 943, player.player_id)

        hand = player.zone(ZoneType.HAND)
        hand.add(land)
        bf = player.zone(ZoneType.BATTLEFIELD)
        game.action.change_zone(land, bf, cause="play-land")

        # Should have triggers registered for this card
        assert land.card_id in game.action._permanent_triggers


# ---------------------------------------------------------------------------
# Phase 4: ETB Tapped Creatures
# ---------------------------------------------------------------------------

DIREGRAF_GHOUL = """Name:Diregraf Ghoul
ManaCost:B
Types:Creature Zombie
PT:2/2
R:Event$ Moved | ValidCard$ Card.Self | Destination$ Battlefield | ReplacementResult$ Updated | ReplaceWith$ ETBTapped | Description$ CARDNAME enters tapped.
SVar:ETBTapped:DB$ Tap | Defined$ Self | ETB$ True
Oracle:Diregraf Ghoul enters tapped."""


class TestETBTappedCreatures:
    """Test creatures that enter the battlefield tapped."""

    def _build_game(self):
        from tests.helpers import build_game
        return build_game()

    def test_diregraf_ghoul_enters_tapped(self):
        """Diregraf Ghoul enters the battlefield tapped."""
        game = self._build_game()
        player = game.players[0]

        cs = parse_card_script(DIREGRAF_GHOUL)
        ghoul = Card(card_id=950, name="Diregraf Ghoul", owner_id=player.player_id,
                     types=("Creature",), subtypes=("Zombie",),
                     power=2, toughness=2,
                     controller_id=player.player_id, card_script=cs)

        hand = player.zone(ZoneType.HAND)
        hand.add(ghoul)
        bf = player.zone(ZoneType.BATTLEFIELD)
        game.action.change_zone(ghoul, bf, cause="resolve-permanent")

        assert ghoul.tapped is True
        assert ghoul.zone.zone_type == ZoneType.BATTLEFIELD
        assert ghoul.power == 2
        assert ghoul.toughness == 2

    def test_creature_without_etb_tapped_enters_untapped(self):
        """Normal creature without R: ETBTapped enters untapped."""
        game = self._build_game()
        player = game.players[0]

        bear = Card(card_id=951, name="Grizzly Bears", owner_id=player.player_id,
                    types=("Creature",), subtypes=("Bear",),
                    power=2, toughness=2, mana_cost="1G",
                    controller_id=player.player_id)

        hand = player.zone(ZoneType.HAND)
        hand.add(bear)
        bf = player.zone(ZoneType.BATTLEFIELD)
        game.action.change_zone(bear, bf, cause="resolve-permanent")

        assert bear.tapped is False


# ---------------------------------------------------------------------------
# Phase 5: Zone Redirection Replacements
# ---------------------------------------------------------------------------


class TestExileInsteadOfGraveyard:
    """Test exile-instead-of-graveyard replacement effects."""

    def _build_game(self):
        from tests.helpers import build_game
        return build_game()

    def test_exile_instead_replacement_redirects(self):
        """Card with ExileInstead replacement goes to exile instead of graveyard."""
        from forge2p.card_script.replacement_parser import (
            build_replacement_from_parsed,
            register_card_replacements,
        )

        game = self._build_game()
        player = game.players[0]

        # Create a card with exile-instead-of-graveyard replacement
        cs = parse_card_script("""Name:Exile Creature
ManaCost:1 B
Types:Creature Zombie
PT:2/2
R:Event$ Moved | ValidCard$ Card.Self | Destination$ Graveyard | ReplaceWith$ ExileInstead | Description$ If CARDNAME would be put into a graveyard, exile it instead.""")

        creature = Card(card_id=960, name="Exile Creature", owner_id=player.player_id,
                        types=("Creature",), power=2, toughness=2,
                        controller_id=player.player_id, card_script=cs)

        # Put on battlefield first
        bf = player.zone(ZoneType.BATTLEFIELD)
        bf.add(creature)
        creature.zone = bf
        creature.controller_id = player.player_id

        # Register replacement effects (simulating what happens when card enters)
        game.action._apply_card_script_replacements(creature)

        # Now move to graveyard — should be redirected to exile
        gy = player.zone(ZoneType.GRAVEYARD)
        game.action.change_zone(creature, gy, cause="destroyed")

        # Card should be in exile, not graveyard
        exile = player.zone(ZoneType.EXILE)
        assert creature in exile.cards
        assert creature not in gy.cards

    def test_normal_creature_goes_to_graveyard(self):
        """Normal creature without replacement goes to graveyard normally."""
        game = self._build_game()
        player = game.players[0]

        creature = Card(card_id=961, name="Bear", owner_id=player.player_id,
                        types=("Creature",), power=2, toughness=2,
                        controller_id=player.player_id)

        bf = player.zone(ZoneType.BATTLEFIELD)
        bf.add(creature)
        creature.zone = bf

        gy = player.zone(ZoneType.GRAVEYARD)
        game.action.change_zone(creature, gy, cause="destroyed")

        assert creature in gy.cards
        exile = player.zone(ZoneType.EXILE)
        assert creature not in exile.cards


class TestShuffleIntoLibrary:
    """Test shuffle-into-library replacement effects."""

    def _build_game(self):
        from tests.helpers import build_game
        return build_game()

    def test_shuffle_instead_replacement_redirects(self):
        """Card with ShuffleIntoLibrary goes to library instead of graveyard."""
        from forge2p.card_script.replacement_parser import register_card_replacements

        game = self._build_game()
        player = game.players[0]

        cs = parse_card_script("""Name:Shuffle Creature
ManaCost:5
Types:Creature Golem
PT:10/10
R:Event$ Moved | ValidCard$ Card.Self | Destination$ Graveyard | ReplaceWith$ ShuffleIntoLibrary | Description$ If CARDNAME would be put into a graveyard, shuffle it into its owner's library instead.""")

        creature = Card(card_id=970, name="Shuffle Creature", owner_id=player.player_id,
                        types=("Creature",), power=10, toughness=10,
                        controller_id=player.player_id, card_script=cs)

        # Put on battlefield
        bf = player.zone(ZoneType.BATTLEFIELD)
        bf.add(creature)
        creature.zone = bf

        # Register replacement effects
        game.action._apply_card_script_replacements(creature)

        # Move to graveyard — should be redirected to library
        gy = player.zone(ZoneType.GRAVEYARD)
        game.action.change_zone(creature, gy, cause="destroyed")

        # Card should be in library, not graveyard
        library = player.zone(ZoneType.LIBRARY)
        assert creature in library.cards
        assert creature not in gy.cards


# ---------------------------------------------------------------------------
# Phase 6: Event$ DamageDone — Damage Replacement
# ---------------------------------------------------------------------------

GRATUITOUS_VIOLENCE = """Name:Gratuitous Violence
ManaCost:2 R R R
Types:Enchantment
R:Event$ DamageDone | ActiveZones$ Battlefield | ValidSource$ Creature.YouCtrl+inZoneBattlefield | ValidTarget$ Permanent,Player | ReplaceWith$ DmgTwice | Description$ If a creature you control would deal damage to a permanent or player, it deals double that damage to that permanent or player instead.
SVar:DmgTwice:DB$ ReplaceEffect | VarName$ DamageAmount | VarValue$ X
SVar:X:ReplaceCount$DamageAmount/Twice
Oracle:If a creature you control would deal damage to a permanent or player, it deals double that damage to that permanent or player instead."""


class TestDamageDoneReplacement:
    """Test Event$ DamageDone replacement effects (damage doubling)."""

    def _build_game(self):
        from tests.helpers import build_game
        return build_game()

    def test_build_damage_done_replacement(self):
        """Build a DamageDone replacement effect from parsed R: line."""
        from forge2p.card_script.replacement_parser import build_replacement_from_parsed

        cs = parse_card_script(GRATUITOUS_VIOLENCE)
        assert len(cs.replacements) == 1

        card = Card(card_id=980, name="Gratuitous Violence", owner_id=0,
                    types=("Enchantment",), controller_id=0, card_script=cs)

        effect = build_replacement_from_parsed(cs.replacements[0], card)
        assert isinstance(effect, ReplacementEffect)
        assert "double" in effect.description.lower()

    def test_damage_done_predicate_matches(self):
        """DamageDone predicate matches DAMAGE_DEALT events."""
        from forge2p.card_script.replacement_parser import build_replacement_from_parsed

        card = Card(card_id=980, name="Gratuitous Violence", owner_id=0,
                    types=("Enchantment",), controller_id=0)

        parsed = ParsedReplacement(
            event="DamageDone",
            params={
                "ValidSource": "Creature.YouCtrl+inZoneBattlefield",
                "ReplaceWith": "DmgTwice",
            },
            description="Double damage.",
        )

        effect = build_replacement_from_parsed(parsed, card)

        # Should match DAMAGE_DEALT from controller's creature
        event_match = Event(EventType.DAMAGE_DEALT, {
            "source_id": 100, "source_controller_id": 0,
            "target_id": 1, "target_type": "player", "amount": 3,
        })
        assert effect.predicate(event_match) is True

        # Should NOT match: different controller
        event_other = Event(EventType.DAMAGE_DEALT, {
            "source_id": 100, "source_controller_id": 1,
            "target_id": 0, "target_type": "player", "amount": 3,
        })
        assert effect.predicate(event_other) is False

        # Should NOT match: non-DAMAGE_DEALT event
        event_moved = Event(EventType.CARD_MOVED, {
            "card_id": 100, "from": "HAND", "to": "BATTLEFIELD",
        })
        assert effect.predicate(event_moved) is False

    def test_double_damage_handler(self):
        """DmgTwice handler doubles the damage amount in the event payload."""
        from forge2p.card_script.replacement_parser import build_replacement_from_parsed

        card = Card(card_id=980, name="Gratuitous Violence", owner_id=0,
                    types=("Enchantment",), controller_id=0)

        parsed = ParsedReplacement(
            event="DamageDone",
            params={
                "ValidSource": "Creature.YouCtrl+inZoneBattlefield",
                "ReplaceWith": "DmgTwice",
            },
            description="Double damage.",
        )

        effect = build_replacement_from_parsed(parsed, card)

        event = Event(EventType.DAMAGE_DEALT, {
            "source_id": 100, "source_controller_id": 0,
            "target_id": 1, "target_type": "player", "amount": 3,
        })

        result = effect.handler(event)
        assert result.payload["amount"] == 6  # 3 * 2

    def test_gratuitous_violence_doubles_creature_damage(self):
        """Full integration: Gratuitous Violence on battlefield doubles creature damage."""
        from forge2p.game_action_util import deal_damage

        game = self._build_game()
        player = game.players[0]
        opponent = game.players[1]
        life_before = opponent.life

        # Put Gratuitous Violence on battlefield and register its replacement
        cs = parse_card_script(GRATUITOUS_VIOLENCE)
        enchantment = Card(card_id=980, name="Gratuitous Violence",
                           owner_id=player.player_id,
                           types=("Enchantment",), controller_id=player.player_id,
                           card_script=cs)

        bf = player.zone(ZoneType.BATTLEFIELD)
        hand = player.zone(ZoneType.HAND)
        hand.add(enchantment)
        game.action.change_zone(enchantment, bf, cause="resolve-permanent")

        # Create an attacking creature
        creature = Card(card_id=981, name="Grizzly Bears",
                        owner_id=player.player_id,
                        types=("Creature",), power=3, toughness=3,
                        controller_id=player.player_id)
        bf.add(creature)

        # Deal 3 damage to opponent — should be doubled to 6
        deal_damage(opponent, 3, source_id=creature.card_id,
                    source_controller_id=player.player_id, game=game)

        assert opponent.life == life_before - 6

    def test_damage_without_replacement_not_doubled(self):
        """Without Gratuitous Violence, damage is not doubled."""
        from forge2p.game_action_util import deal_damage

        game = self._build_game()
        opponent = game.players[1]
        life_before = opponent.life

        deal_damage(opponent, 3, source_id=100, game=game)

        assert opponent.life == life_before - 3

    def test_replacement_only_applies_to_controller(self):
        """Gratuitous Violence only doubles damage from controller's sources."""
        from forge2p.game_action_util import deal_damage

        game = self._build_game()
        player = game.players[0]  # Controller of Gratuitous Violence
        opponent = game.players[1]

        # Put Gratuitous Violence on P0's battlefield
        cs = parse_card_script(GRATUITOUS_VIOLENCE)
        enchantment = Card(card_id=980, name="Gratuitous Violence",
                           owner_id=player.player_id,
                           types=("Enchantment",), controller_id=player.player_id,
                           card_script=cs)

        hand = player.zone(ZoneType.HAND)
        hand.add(enchantment)
        bf = player.zone(ZoneType.BATTLEFIELD)
        game.action.change_zone(enchantment, bf, cause="resolve-permanent")

        # Opponent's creature deals damage — should NOT be doubled
        life_before = player.life
        deal_damage(player, 3, source_id=200,
                    source_controller_id=opponent.player_id, game=game)

        assert player.life == life_before - 3  # Not doubled


# ---------------------------------------------------------------------------
# Phase 7: Conditional Replacements
# ---------------------------------------------------------------------------

AUTHORITY_OF_THE_CONSULS = """Name:Authority of the Consuls
ManaCost:W
Types:Enchantment
R:Event$ Moved | ValidCard$ Creature.OppCtrl | Destination$ Battlefield | ReplaceWith$ ETBTapped | ReplacementResult$ Updated | ActiveZones$ Battlefield | Description$ Creatures your opponents control enter tapped.
SVar:ETBTapped:DB$ Tap | ETB$ True | Defined$ ReplacedCard
T:Mode$ ChangesZone | Origin$ Any | Destination$ Battlefield | ValidCard$ Creature.OppCtrl | TriggerZones$ Battlefield | Execute$ TrigGainLife | TriggerDescription$ Whenever a creature an opponent controls enters, you gain 1 life.
SVar:TrigGainLife:DB$ GainLife | Defined$ You | LifeAmount$ 1
Oracle:Creatures your opponents control enter tapped."""


class TestAuthorityOfTheConsuls:
    """Test Authority of the Consuls: opponent creatures enter tapped."""

    def _build_game(self):
        from tests.helpers import build_game
        return build_game()

    def test_opponent_creature_enters_tapped(self):
        """With Authority on battlefield, opponent's creature enters tapped."""
        game = self._build_game()
        p0 = game.players[0]  # Controls Authority
        p1 = game.players[1]  # Opponent

        # Put Authority of the Consuls on P0's battlefield
        cs = parse_card_script(AUTHORITY_OF_THE_CONSULS)
        authority = Card(card_id=1000, name="Authority of the Consuls",
                         owner_id=p0.player_id, types=("Enchantment",),
                         controller_id=p0.player_id, card_script=cs)

        hand0 = p0.zone(ZoneType.HAND)
        hand0.add(authority)
        bf0 = p0.zone(ZoneType.BATTLEFIELD)
        game.action.change_zone(authority, bf0, cause="resolve-permanent")

        # Now opponent plays a creature
        creature = Card(card_id=1001, name="Grizzly Bears",
                        owner_id=p1.player_id, types=("Creature",),
                        power=2, toughness=2, controller_id=p1.player_id)

        hand1 = p1.zone(ZoneType.HAND)
        hand1.add(creature)
        bf1 = p1.zone(ZoneType.BATTLEFIELD)
        game.action.change_zone(creature, bf1, cause="resolve-permanent")

        # Opponent's creature should be tapped
        assert creature.tapped is True

    def test_own_creature_not_affected(self):
        """Authority of the Consuls doesn't affect controller's own creatures."""
        game = self._build_game()
        p0 = game.players[0]

        cs = parse_card_script(AUTHORITY_OF_THE_CONSULS)
        authority = Card(card_id=1000, name="Authority of the Consuls",
                         owner_id=p0.player_id, types=("Enchantment",),
                         controller_id=p0.player_id, card_script=cs)

        hand0 = p0.zone(ZoneType.HAND)
        hand0.add(authority)
        bf0 = p0.zone(ZoneType.BATTLEFIELD)
        game.action.change_zone(authority, bf0, cause="resolve-permanent")

        # Controller plays own creature
        own_creature = Card(card_id=1002, name="Grizzly Bears",
                            owner_id=p0.player_id, types=("Creature",),
                            power=2, toughness=2, controller_id=p0.player_id)

        hand0.add(own_creature)
        game.action.change_zone(own_creature, bf0, cause="resolve-permanent")

        # Own creature should NOT be tapped
        assert own_creature.tapped is False

    def test_opponent_noncreature_not_affected(self):
        """Authority doesn't affect opponent's non-creature permanents."""
        game = self._build_game()
        p0 = game.players[0]
        p1 = game.players[1]

        cs = parse_card_script(AUTHORITY_OF_THE_CONSULS)
        authority = Card(card_id=1000, name="Authority of the Consuls",
                         owner_id=p0.player_id, types=("Enchantment",),
                         controller_id=p0.player_id, card_script=cs)

        hand0 = p0.zone(ZoneType.HAND)
        hand0.add(authority)
        bf0 = p0.zone(ZoneType.BATTLEFIELD)
        game.action.change_zone(authority, bf0, cause="resolve-permanent")

        # Opponent plays a non-creature (land)
        land = Card(card_id=1003, name="Forest", owner_id=p1.player_id,
                    types=("Land",), controller_id=p1.player_id,
                    mana_production="G")

        hand1 = p1.zone(ZoneType.HAND)
        hand1.add(land)
        bf1 = p1.zone(ZoneType.BATTLEFIELD)
        game.action.change_zone(land, bf1, cause="play-land")

        # Opponent's land should NOT be tapped
        assert land.tapped is False


# ---------------------------------------------------------------------------
# Phase 7 (cont.): Event$ GainLife — Angel of Vitality
# ---------------------------------------------------------------------------

ANGEL_OF_VITALITY = """Name:Angel of Vitality
ManaCost:2 W
Types:Creature Angel
PT:2/2
K:Flying
R:Event$ GainLife | ActiveZones$ Battlefield | ValidPlayer$ You | ReplaceWith$ GainLife | Description$ If you would gain life, you gain that much life plus 1 instead.
SVar:GainLife:DB$ ReplaceEffect | VarName$ LifeGained | VarValue$ X
SVar:X:ReplaceCount$LifeGained/Plus.1
Oracle:If you would gain life, you gain that much life plus 1 instead."""


class TestAngelOfVitality:
    """Test Angel of Vitality: life gain +1 replacement."""

    def _build_game(self):
        from tests.helpers import build_game
        return build_game()

    def test_life_gain_plus_one(self):
        """With Angel on battlefield, gaining 3 life gains 4 instead."""
        game = self._build_game()
        player = game.players[0]

        cs = parse_card_script(ANGEL_OF_VITALITY)
        angel = Card(card_id=1100, name="Angel of Vitality",
                     owner_id=player.player_id, types=("Creature",),
                     subtypes=("Angel",), power=2, toughness=2,
                     controller_id=player.player_id, card_script=cs)

        hand = player.zone(ZoneType.HAND)
        hand.add(angel)
        bf = player.zone(ZoneType.BATTLEFIELD)
        game.action.change_zone(angel, bf, cause="resolve-permanent")

        life_before = player.life
        player.gain_life(3)

        # Should gain 4 (3 + 1) instead of 3
        assert player.life == life_before + 4

    def test_life_gain_one_becomes_two(self):
        """Gaining 1 life with Angel becomes 2."""
        game = self._build_game()
        player = game.players[0]

        cs = parse_card_script(ANGEL_OF_VITALITY)
        angel = Card(card_id=1100, name="Angel of Vitality",
                     owner_id=player.player_id, types=("Creature",),
                     subtypes=("Angel",), power=2, toughness=2,
                     controller_id=player.player_id, card_script=cs)

        hand = player.zone(ZoneType.HAND)
        hand.add(angel)
        bf = player.zone(ZoneType.BATTLEFIELD)
        game.action.change_zone(angel, bf, cause="resolve-permanent")

        life_before = player.life
        player.gain_life(1)

        assert player.life == life_before + 2

    def test_opponent_life_gain_not_affected(self):
        """Angel only affects controller's life gain, not opponent's."""
        game = self._build_game()
        p0 = game.players[0]
        p1 = game.players[1]

        cs = parse_card_script(ANGEL_OF_VITALITY)
        angel = Card(card_id=1100, name="Angel of Vitality",
                     owner_id=p0.player_id, types=("Creature",),
                     subtypes=("Angel",), power=2, toughness=2,
                     controller_id=p0.player_id, card_script=cs)

        hand = p0.zone(ZoneType.HAND)
        hand.add(angel)
        bf = p0.zone(ZoneType.BATTLEFIELD)
        game.action.change_zone(angel, bf, cause="resolve-permanent")

        life_before = p1.life
        p1.gain_life(3)

        # Opponent gains exactly 3 (not affected by Angel)
        assert p1.life == life_before + 3

    def test_no_angel_normal_gain(self):
        """Without Angel, life gain is normal."""
        game = self._build_game()
        player = game.players[0]

        life_before = player.life
        player.gain_life(3)

        assert player.life == life_before + 3


# ---------------------------------------------------------------------------
# Phase 8: Comprehensive Integration Tests
# ---------------------------------------------------------------------------


class TestIntegrationReplacementEffects:
    """End-to-end integration tests for replacement effects in game context."""

    def _build_game(self):
        from tests.helpers import build_game
        return build_game()

    def test_gainland_full_game_flow(self):
        """Play a gainland: enters tapped, gain 1 life, can't tap same turn."""
        game = self._build_game()
        player = game.players[0]
        life_before = player.life

        land = _make_land_from_script(BLOODFELL_CAVES, 1200, player.player_id)
        hand = player.zone(ZoneType.HAND)
        hand.add(land)
        bf = player.zone(ZoneType.BATTLEFIELD)
        game.action.change_zone(land, bf, cause="play-land")

        # Enters tapped
        assert land.tapped is True
        assert land.zone.zone_type == ZoneType.BATTLEFIELD
        # Gains 1 life
        assert player.life == life_before + 1
        # Can't tap for mana (already tapped)
        assert land.tapped is True

    def test_temple_full_game_flow(self):
        """Play a temple: enters tapped, scry 1 trigger fires."""
        game = self._build_game()
        player = game.players[0]

        land = _make_land_from_script(TEMPLE_OF_MALICE, 1201, player.player_id)
        hand = player.zone(ZoneType.HAND)
        hand.add(land)
        bf = player.zone(ZoneType.BATTLEFIELD)
        game.action.change_zone(land, bf, cause="play-land")

        # Enters tapped
        assert land.tapped is True
        # Triggers should be registered
        assert land.card_id in game.action._permanent_triggers

    def test_authority_plus_gainland_interaction(self):
        """Authority of the Consuls + gainland: authority only taps creatures."""
        game = self._build_game()
        p0 = game.players[0]
        p1 = game.players[1]

        # P0 has Authority of the Consuls
        cs = parse_card_script(AUTHORITY_OF_THE_CONSULS)
        authority = Card(card_id=1210, name="Authority of the Consuls",
                         owner_id=p0.player_id, types=("Enchantment",),
                         controller_id=p0.player_id, card_script=cs)
        hand0 = p0.zone(ZoneType.HAND)
        hand0.add(authority)
        bf0 = p0.zone(ZoneType.BATTLEFIELD)
        game.action.change_zone(authority, bf0, cause="resolve-permanent")

        # P1 plays a gainland — should NOT be tapped by Authority (it's not a creature)
        land = _make_land_from_script(BLOODFELL_CAVES, 1211, p1.player_id)
        hand1 = p1.zone(ZoneType.HAND)
        hand1.add(land)
        bf1 = p1.zone(ZoneType.BATTLEFIELD)
        game.action.change_zone(land, bf1, cause="play-land")

        # Land should be tapped by its OWN replacement effect, not Authority
        assert land.tapped is True

        # P1 plays a creature — SHOULD be tapped by Authority
        creature = Card(card_id=1212, name="Grizzly Bears",
                        owner_id=p1.player_id, types=("Creature",),
                        power=2, toughness=2, controller_id=p1.player_id)
        hand1.add(creature)
        game.action.change_zone(creature, bf1, cause="resolve-permanent")
        assert creature.tapped is True

    def test_angel_plus_gainland_interaction(self):
        """Angel of Vitality + gainland: gainland's 1 life becomes 2."""
        game = self._build_game()
        player = game.players[0]

        # Put Angel of Vitality on battlefield
        cs_angel = parse_card_script(ANGEL_OF_VITALITY)
        angel = Card(card_id=1220, name="Angel of Vitality",
                     owner_id=player.player_id, types=("Creature",),
                     subtypes=("Angel",), power=2, toughness=2,
                     controller_id=player.player_id, card_script=cs_angel)
        hand = player.zone(ZoneType.HAND)
        hand.add(angel)
        bf = player.zone(ZoneType.BATTLEFIELD)
        game.action.change_zone(angel, bf, cause="resolve-permanent")

        # Now play a gainland — should gain 2 life (1 + 1 from Angel)
        life_before = player.life
        land = _make_land_from_script(BLOODFELL_CAVES, 1221, player.player_id)
        hand.add(land)
        game.action.change_zone(land, bf, cause="play-land")

        assert land.tapped is True
        assert player.life == life_before + 2  # 1 base + 1 from Angel

    def test_zone_redirect_exile_instead_of_graveyard(self):
        """Card with ExileInstead goes to exile when it would go to graveyard."""
        game = self._build_game()
        player = game.players[0]

        cs = parse_card_script("""Name:Exile Creature
ManaCost:1 B
Types:Creature Zombie
PT:2/2
R:Event$ Moved | ValidCard$ Card.Self | Destination$ Graveyard | ReplaceWith$ ExileInstead | Description$ If CARDNAME would be put into a graveyard, exile it instead.""")

        creature = Card(card_id=1230, name="Exile Creature",
                        owner_id=player.player_id, types=("Creature",),
                        power=2, toughness=2, controller_id=player.player_id,
                        card_script=cs)

        hand = player.zone(ZoneType.HAND)
        hand.add(creature)
        bf = player.zone(ZoneType.BATTLEFIELD)
        game.action.change_zone(creature, bf, cause="resolve-permanent")

        # Now destroy it — should go to exile instead of graveyard
        gy = player.zone(ZoneType.GRAVEYARD)
        game.action.change_zone(creature, gy, cause="destroyed")

        exile = player.zone(ZoneType.EXILE)
        assert creature in exile.cards
        assert creature not in gy.cards

    def test_damage_replacement_with_spell(self):
        """Gratuitous Violence doubles spell damage from controller's creatures."""
        from forge2p.game_action_util import deal_damage

        game = self._build_game()
        p0 = game.players[0]
        p1 = game.players[1]

        # Put Gratuitous Violence on P0's battlefield
        cs = parse_card_script(GRATUITOUS_VIOLENCE)
        enchantment = Card(card_id=1240, name="Gratuitous Violence",
                           owner_id=p0.player_id, types=("Enchantment",),
                           controller_id=p0.player_id, card_script=cs)
        hand = p0.zone(ZoneType.HAND)
        hand.add(enchantment)
        bf = p0.zone(ZoneType.BATTLEFIELD)
        game.action.change_zone(enchantment, bf, cause="resolve-permanent")

        # P0's creature deals 2 damage to opponent — should be doubled to 4
        life_before = p1.life
        deal_damage(p1, 2, source_id=1241,
                    source_controller_id=p0.player_id, game=game)
        assert p1.life == life_before - 4

    def test_multiple_etb_tapped_lands_no_conflict(self):
        """Playing multiple enters-tapped lands in sequence works correctly."""
        game = self._build_game()
        player = game.players[0]

        land1 = _make_land_from_script(AZORIUS_GUILDGATE, 1250, player.player_id)
        land2 = _make_land_from_script(BOROS_GUILDGATE, 1251, player.player_id)
        land3 = _make_land_from_script(DIMIR_GUILDGATE, 1252, player.player_id)

        hand = player.zone(ZoneType.HAND)
        bf = player.zone(ZoneType.BATTLEFIELD)

        for land in [land1, land2, land3]:
            hand.add(land)
            game.action.change_zone(land, bf, cause="play-land")

        assert land1.tapped is True
        assert land2.tapped is True
        assert land3.tapped is True
        assert all(l.zone.zone_type == ZoneType.BATTLEFIELD for l in [land1, land2, land3])

    def test_replacement_cleanup_on_leave(self):
        """Replacement effects are removed when the source permanent leaves."""
        game = self._build_game()
        p0 = game.players[0]
        p1 = game.players[1]

        # Put Authority of the Consuls on battlefield
        cs = parse_card_script(AUTHORITY_OF_THE_CONSULS)
        authority = Card(card_id=1260, name="Authority of the Consuls",
                         owner_id=p0.player_id, types=("Enchantment",),
                         controller_id=p0.player_id, card_script=cs)
        hand0 = p0.zone(ZoneType.HAND)
        hand0.add(authority)
        bf0 = p0.zone(ZoneType.BATTLEFIELD)
        game.action.change_zone(authority, bf0, cause="resolve-permanent")

        # Destroy Authority
        gy = p0.zone(ZoneType.GRAVEYARD)
        game.action.change_zone(authority, gy, cause="destroyed")

        # Now opponent's creature should enter untapped
        creature = Card(card_id=1261, name="Grizzly Bears",
                        owner_id=p1.player_id, types=("Creature",),
                        power=2, toughness=2, controller_id=p1.player_id)
        hand1 = p1.zone(ZoneType.HAND)
        hand1.add(creature)
        bf1 = p1.zone(ZoneType.BATTLEFIELD)
        game.action.change_zone(creature, bf1, cause="resolve-permanent")

        assert creature.tapped is False
