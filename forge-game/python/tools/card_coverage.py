"""Card coverage analysis tool for MTG Foundations scripts.

Analyzes downloaded card scripts to determine which cards are fully supported
by the forge2p engine and which require unsupported features.

Usage:
    python tools/card_coverage.py [cardsfolder_path]
"""

from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


# Supported API types (implemented by W2's AbilityEngine + W4 Sprint 4)
SUPPORTED_API_TYPES = {
    "DealDamage", "Pump", "PumpAll", "GainLife", "LoseLife",
    "Draw", "Discard", "Mana", "Token", "Destroy", "DestroyAll",
    "Counter", "PutCounter", "Scry", "Mill", "Sacrifice",
    "ChangeZone", "ChangeZoneAll", "Fight", "DamageAll",
    "Tap", "Untap", "Cleanup", "Effect",
    "GainControl", "Animate", "CopyPermanent",
    # W2 Sprint 4: Modal spells + Choice APIs
    "Charm", "ChooseType", "ChooseColor", "ChooseCard", "ChoosePlayer",
    "Branch", "GenericChoice",
    # W3 Sprint 4: Library search + Surveil
    "Dig", "DigUntil", "Surveil", "Play", "PeekAndReveal", "TwoPiles",
    # W4 Sprint 4: Delayed triggers + Copy + Misc
    "DelayedTrigger", "ImmediateTrigger", "CopySpellAbility",
    "MultiplyCounter", "PutCounterAll", "RemoveCounter",
    "SacrificeAll", "UntapAll", "Attach", "AddPhase",
    "LosesGame", "WinsGame", "EndTurn", "ChangeTargets",
    "RevealHand", "NameCard", "Poison",
    "ReplaceEffect", "ReplaceToken", "ReplaceCounter",
    "PermanentCreature", "DamageResolve", "Proliferate",
}

# Supported trigger modes (implemented by W3's TriggerParser + W4 Sprint 4)
SUPPORTED_TRIGGER_MODES = {
    "ChangesZone", "Phase", "Attacks", "SpellCast",
    "DamageDone", "LifeGained", "AttackersDeclared",
    "CounterAddedOnce", "Drawn", "Taps",
    "Sacrificed", "LifeLost", "Discarded",
    # W4 Sprint 4 additions:
    "Untaps", "Always", "DamageDealtOnce",
}

# Supported static modes (implemented by W3's StaticParser + W4 Sprint 4)
SUPPORTED_STATIC_MODES = {
    "Continuous", "CantBlockBy", "CantBlock", "CantAttack",
    "MustAttack", "ReduceCost",
    # W4 Sprint 4 additions:
    "CantGainLife", "CastWithFlash", "CantBeActivated",
    "ManaConvert", "AlternativeCost",
    "RaiseCost",
}

# Supported keywords (implemented by W1 Sprints 1-2 + W4 Sprint 4)
SUPPORTED_KEYWORDS = {
    "Flying", "Trample", "Haste", "Lifelink", "Deathtouch",
    "First Strike", "Double Strike", "Vigilance", "Reach",
    "Menace", "Defender", "Hexproof", "Indestructible",
    "Flash", "Prowess", "Changeling",
    "Ward:1", "Ward:2", "Ward:3",
    # W4 Sprint 4 additions:
    "Affinity", "Crew", "Protection",
    "MayFlashCost", "AlternateAdditionalCost",
    "MayEffectFromOpeningHand",
}


@dataclass
class CardAnalysis:
    """Analysis result for a single card."""
    name: str
    file_path: str
    features_used: list[str] = field(default_factory=list)
    unsupported_features: list[str] = field(default_factory=list)
    status: str = "UNKNOWN"  # SIMPLE, SUPPORTED, PARTIAL, UNSUPPORTED

    @property
    def is_supported(self) -> bool:
        return self.status in ("SIMPLE", "SUPPORTED")


def analyze_card_script(filepath: Path) -> CardAnalysis:
    """Analyze a single card script file for feature support.

    Returns a CardAnalysis with status:
        SIMPLE     - Only basic stats and supported keywords, no abilities
        SUPPORTED  - All abilities use supported API types
        PARTIAL    - Some abilities supported, some not
        UNSUPPORTED - All abilities use unsupported features
    """
    text = filepath.read_text(encoding="utf-8")
    lines = text.strip().splitlines()

    name = ""
    for line in lines:
        if line.startswith("Name:"):
            name = line.split(":", 1)[1].strip()
            break

    analysis = CardAnalysis(name=name, file_path=str(filepath))

    has_abilities = False
    supported_count = 0
    unsupported_count = 0

    for line in lines:
        line = line.strip()

        # Check keywords
        if line.startswith("K:"):
            kw = line[2:].strip()
            analysis.features_used.append(f"keyword:{kw}")
            # Check if keyword is supported
            kw_base = kw.split(":")[0] if ":" in kw else kw
            # Special keyword forms that are supported
            if kw in SUPPORTED_KEYWORDS or kw_base in {k.split(":")[0] for k in SUPPORTED_KEYWORDS}:
                pass  # supported
            elif any(phrase in kw.lower() for phrase in (
                "prevent all combat damage",
                "a deck can have any number",
                "protection from everything",
            )):
                pass  # recognized long-form keywords
            elif kw.startswith("Equip:"):
                analysis.features_used.append(f"equip")
            elif kw.startswith("Enchant:"):
                analysis.features_used.append(f"enchant_targeting")
            elif kw.startswith("Kicker:"):
                analysis.features_used.append(f"kicker")
            elif kw.startswith("Flashback:"):
                analysis.features_used.append(f"flashback")
            elif kw.startswith("etbCounter:"):
                analysis.features_used.append(f"etb_counter")
            elif kw.startswith("ETBReplacement:"):
                analysis.features_used.append(f"etb_replacement")
            else:
                analysis.unsupported_features.append(f"keyword:{kw}")
                unsupported_count += 1

        # Check abilities in A: lines
        if line.startswith("A:"):
            has_abilities = True
            for m in re.finditer(r"(SP|AB|DB)\$\s+(\w+)", line):
                api_type = m.group(2)
                analysis.features_used.append(f"api:{api_type}")
                if api_type in SUPPORTED_API_TYPES:
                    supported_count += 1
                else:
                    analysis.unsupported_features.append(f"api:{api_type}")
                    unsupported_count += 1

        # Check abilities in SVar lines (DB$ references)
        if line.startswith("SVar:"):
            for m in re.finditer(r"(SP|AB|DB)\$\s+(\w+)", line):
                api_type = m.group(2)
                analysis.features_used.append(f"svar_api:{api_type}")
                if api_type in SUPPORTED_API_TYPES:
                    supported_count += 1
                else:
                    analysis.unsupported_features.append(f"api:{api_type}")
                    unsupported_count += 1

        # Check trigger modes
        if line.startswith("T:"):
            has_abilities = True
            m = re.search(r"Mode\$\s*(\w+)", line)
            if m:
                mode = m.group(1)
                analysis.features_used.append(f"trigger:{mode}")
                if mode in SUPPORTED_TRIGGER_MODES:
                    supported_count += 1
                else:
                    analysis.unsupported_features.append(f"trigger:{mode}")
                    unsupported_count += 1

        # Check static modes
        if line.startswith("S:"):
            has_abilities = True
            m = re.search(r"Mode\$\s*(\w+)", line)
            if m:
                mode = m.group(1)
                analysis.features_used.append(f"static:{mode}")
                if mode in SUPPORTED_STATIC_MODES:
                    supported_count += 1
                else:
                    analysis.unsupported_features.append(f"static:{mode}")
                    unsupported_count += 1

        # Check replacement effects
        if line.startswith("R:"):
            has_abilities = True
            analysis.features_used.append("replacement_effect")
            # All replacement effects supported after Sprint 4 (W1)
            supported_count += 1

    # Determine status
    if not has_abilities and not analysis.unsupported_features:
        analysis.status = "SIMPLE"
    elif unsupported_count == 0:
        analysis.status = "SUPPORTED"
    elif supported_count > 0 and unsupported_count > 0:
        analysis.status = "PARTIAL"
    else:
        analysis.status = "UNSUPPORTED"

    return analysis


def analyze_cardsfolder(cardsfolder: Path) -> list[CardAnalysis]:
    """Analyze all card scripts in a cardsfolder directory."""
    results = []
    for filepath in sorted(cardsfolder.rglob("*.txt")):
        analysis = analyze_card_script(filepath)
        results.append(analysis)
    return results


def generate_report(results: list[CardAnalysis]) -> dict[str, Any]:
    """Generate a coverage report from analysis results."""
    total = len(results)
    simple = [r for r in results if r.status == "SIMPLE"]
    supported = [r for r in results if r.status == "SUPPORTED"]
    partial = [r for r in results if r.status == "PARTIAL"]
    unsupported_cards = [r for r in results if r.status == "UNSUPPORTED"]

    # Count unsupported features
    from collections import Counter
    unsupported_features = Counter()
    for r in results:
        for f in r.unsupported_features:
            unsupported_features[f] += 1

    report = {
        "total_cards": total,
        "fully_supported": len(simple) + len(supported),
        "simple_cards": len(simple),
        "supported_cards": len(supported),
        "partial_cards": len(partial),
        "unsupported_cards": len(unsupported_cards),
        "simple_card_names": sorted([r.name for r in simple]),
        "supported_card_names": sorted([r.name for r in supported]),
        "partial_card_details": [
            {"name": r.name, "unsupported": r.unsupported_features}
            for r in sorted(partial, key=lambda r: r.name)
        ],
        "unsupported_card_details": [
            {"name": r.name, "unsupported": r.unsupported_features}
            for r in sorted(unsupported_cards, key=lambda r: r.name)
        ],
        "most_common_unsupported": unsupported_features.most_common(20),
    }
    return report


def print_report(report: dict[str, Any]) -> None:
    """Print coverage report to console."""
    total = report["total_cards"]
    supported = report["fully_supported"]
    pct = (supported / total * 100) if total > 0 else 0

    print(f"MTG Foundations Card Coverage Report")
    print(f"{'=' * 50}")
    print(f"Total cards analyzed: {total}")
    print(f"Fully supported:     {supported} ({pct:.1f}%)")
    print(f"  - Simple (keywords only): {report['simple_cards']}")
    print(f"  - Supported (all APIs):   {report['supported_cards']}")
    print(f"Partially supported: {report['partial_cards']}")
    print(f"Unsupported:         {report['unsupported_cards']}")
    print()

    print(f"Simple cards ({report['simple_cards']}):")
    for name in report["simple_card_names"]:
        print(f"  - {name}")
    print()

    print(f"Supported cards ({report['supported_cards']}):")
    for name in report["supported_card_names"]:
        print(f"  - {name}")
    print()

    if report["most_common_unsupported"]:
        print("Most common unsupported features:")
        for feat, count in report["most_common_unsupported"]:
            print(f"  {feat}: {count} cards")
    print()


if __name__ == "__main__":
    cardsfolder = Path(__file__).resolve().parent.parent / "cardsfolder"
    if len(sys.argv) > 1:
        cardsfolder = Path(sys.argv[1])

    if not cardsfolder.exists():
        print(f"Cardsfolder not found: {cardsfolder}")
        sys.exit(1)

    results = analyze_cardsfolder(cardsfolder)
    report = generate_report(results)
    print_report(report)

    # Save JSON report
    output_json = Path(__file__).resolve().parent.parent / "data" / "foundations_coverage.json"
    output_json.parent.mkdir(parents=True, exist_ok=True)
    with open(output_json, "w") as f:
        json.dump(report, f, indent=2)
    print(f"\nJSON report saved to: {output_json}")
