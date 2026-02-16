"""Epic Games integration via legendary CLI."""

import json
import subprocess
import sys

from .display import COLORS
from .models import Game


def get_owned_games() -> list[Game]:
    """Use `legendary list-games --json` to get Epic library."""
    c = COLORS
    try:
        result = subprocess.run(
            ["legendary", "list-games", "--json"],
            capture_output=True,
            text=True,
            check=True,
        )
    except FileNotFoundError:
        print(
            f"{c['red']}ERROR:{c['reset']} `legendary` not found.\n"
            "  pip install legendary-gl\n"
            "  legendary auth"
        )
        sys.exit(1)
    except subprocess.CalledProcessError as e:
        print(
            f"{c['red']}ERROR running legendary:{c['reset']} {e.stderr}"
        )
        sys.exit(1)

    data = json.loads(result.stdout)
    return [
        Game(
            title=g.get("title", g.get("app_title", "Unknown")),
            source="epic",
            app_id=g.get("app_name", ""),
        )
        for g in data
    ]


def get_wishlist() -> list[Game]:
    """
    Use `legendary wishlist --json` if available.
    Older versions may not support this.
    """
    c = COLORS
    try:
        result = subprocess.run(
            ["legendary", "wishlist", "--json"],
            capture_output=True,
            text=True,
            check=True,
        )
    except (FileNotFoundError, subprocess.CalledProcessError):
        print(
            f"  {c['yellow']}NOTE:{c['reset']} Could not fetch Epic "
            f"wishlist via legendary. Skipping.\n"
        )
        return []

    data = json.loads(result.stdout)
    return [
        Game(
            title=g.get("title", g.get("app_title", "Unknown")),
            source="epic",
            app_id=g.get("app_name", ""),
        )
        for g in data
    ]