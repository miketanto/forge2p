"""Download card scripts from the Card-Forge GitHub repository.

Usage:
    python tools/download_cards.py [card_list_file]

Downloads .txt card script files from:
    https://github.com/Card-Forge/forge/tree/master/forge-gui/res/cardsfolder/

Card names are converted to file paths:
    "Lightning Bolt" -> "l/lightning_bolt.txt"
"""

from __future__ import annotations

import re
import ssl
import sys
import time
import urllib.request
import urllib.error
from pathlib import Path

FORGE_RAW_BASE = (
    "https://raw.githubusercontent.com/Card-Forge/forge/"
    "master/forge-gui/res/cardsfolder"
)


def card_name_to_path(name: str) -> str:
    """Convert a card name to Forge's cardsfolder relative path.

    Examples:
        "Lightning Bolt" -> "l/lightning_bolt.txt"
        "Nature's Claim" -> "n/natures_claim.txt"
        "Gonti, Lord of Luxury" -> "g/gonti_lord_of_luxury.txt"
    """
    # Lowercase
    slug = name.lower().strip()
    # Remove apostrophes and commas
    slug = slug.replace("'", "").replace(",", "")
    # Replace hyphens and spaces with underscores
    slug = re.sub(r"[\s\-]+", "_", slug)
    # Remove any other non-alphanumeric/underscore characters
    slug = re.sub(r"[^a-z0-9_]", "", slug)
    # Remove consecutive underscores
    slug = re.sub(r"_+", "_", slug)
    slug = slug.strip("_")
    first_letter = slug[0]
    return f"{first_letter}/{slug}.txt"


def card_name_to_download_url(name: str) -> str:
    """Get the raw GitHub URL for a card's script file."""
    path = card_name_to_path(name)
    return f"{FORGE_RAW_BASE}/{path}"


def download_card(
    name: str,
    output_dir: Path,
    delay: float = 0.5,
) -> tuple[str, bool, str]:
    """Download a single card script from Forge's GitHub repo.

    Returns:
        (card_name, success, message)
    """
    url = card_name_to_download_url(name)
    rel_path = card_name_to_path(name)
    out_file = output_dir / rel_path

    out_file.parent.mkdir(parents=True, exist_ok=True)

    try:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        req = urllib.request.Request(url)
        req.add_header("User-Agent", "forge2p-card-downloader/1.0")
        with urllib.request.urlopen(req, timeout=15, context=ctx) as resp:
            content = resp.read().decode("utf-8")
        out_file.write_text(content, encoding="utf-8")
        time.sleep(delay)
        return (name, True, f"OK -> {rel_path}")
    except urllib.error.HTTPError as e:
        return (name, False, f"HTTP {e.code}: {url}")
    except Exception as e:
        return (name, False, f"Error: {e}")


def load_card_list(filepath: Path) -> list[str]:
    """Load card names from a text file (one per line, # comments allowed)."""
    names = []
    for line in filepath.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        names.append(line)
    return names


def download_all(
    card_list_file: Path,
    output_dir: Path,
    delay: float = 0.5,
) -> None:
    """Download all cards from a card list file."""
    names = load_card_list(card_list_file)
    total = len(names)
    success = 0
    failed = 0
    failures: list[tuple[str, str]] = []

    print(f"Downloading {total} card scripts...")
    print(f"Output: {output_dir}")
    print()

    for i, name in enumerate(names, 1):
        card_name, ok, msg = download_card(name, output_dir, delay=delay)
        status = "OK" if ok else "FAIL"
        print(f"[{i}/{total}] {status}: {card_name} — {msg}")
        if ok:
            success += 1
        else:
            failed += 1
            failures.append((card_name, msg))

    print()
    print(f"Done: {success} downloaded, {failed} failed out of {total}")
    if failures:
        print("\nFailed cards:")
        for name, msg in failures:
            print(f"  - {name}: {msg}")


if __name__ == "__main__":
    script_dir = Path(__file__).resolve().parent.parent
    card_list = script_dir / "data" / "foundations_cards.txt"
    cardsfolder = script_dir / "cardsfolder"

    if len(sys.argv) > 1:
        card_list = Path(sys.argv[1])

    if not card_list.exists():
        print(f"Card list not found: {card_list}")
        sys.exit(1)

    download_all(card_list, cardsfolder)
