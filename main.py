#!/usr/bin/env python3
"""
Akimbo — Steam ↔ Epic Library & Wishlist Comparator
----------------------------------------------------
Requirements:
  pip install requests thefuzz[speedup]

Also needs `legendary` CLI installed and logged in:
  pip install legendary-gl
  legendary auth
"""

import argparse
import json
import re
import subprocess
import sys
from dataclasses import dataclass

import requests

try:
    from thefuzz import fuzz
except ImportError:
    fuzz = None


# ─── Data Types ──────────────────────────────────────────────────────


@dataclass
class Game:
    title: str
    source: str  # "steam" | "epic"
    app_id: str = ""

    @property
    def normalized(self) -> str:
        return normalize(self.title)


def normalize(name: str) -> str:
    """Lowercase, strip punctuation/whitespace for comparison."""
    name = name.lower().strip()
    name = re.sub(r"[^\w\s]", "", name)
    name = re.sub(r"\s+", " ", name)
    for suffix in [
        "game of the year edition",
        "goty edition",
        "definitive edition",
        "complete edition",
        "deluxe edition",
        "standard edition",
        "enhanced edition",
    ]:
        name = name.replace(suffix, "").strip()
    return name


# ─── Steam ───────────────────────────────────────────────────────────


def resolve_steam_id(api_key: str, steam_id_or_vanity: str) -> str:
    """
    Accept either a 64-bit Steam ID or a vanity URL name.
    If it looks numeric (and 17 digits), use as-is.
    Otherwise, resolve it via the Steam API.
    """
    # Already a 64-bit numeric ID
    if steam_id_or_vanity.isdigit() and len(steam_id_or_vanity) == 17:
        return steam_id_or_vanity

    # Try resolving as vanity URL
    url = "https://api.steampowered.com/ISteamUser/ResolveVanityURL/v1/"
    params = {
        "key": api_key,
        "vanityurl": steam_id_or_vanity,
    }
    r = requests.get(url, params=params)
    r.raise_for_status()
    data = r.json().get("response", {})

    if data.get("success") == 1:
        steam_id = data["steamid"]
        print(f"  Resolved vanity URL '{steam_id_or_vanity}' → {steam_id}")
        return steam_id

    print(
        f"{RED}ERROR:{RESET} Could not resolve '{steam_id_or_vanity}' "
        f"to a Steam ID.\n"
        f"  Either pass your 17-digit Steam64 ID directly,\n"
        f"  or make sure the vanity URL is correct.\n"
        f"\n"
        f"  To find your Steam64 ID:\n"
        f"    1. Go to your Steam profile in a browser\n"
        f"    2. The URL is steamcommunity.com/id/<vanity> or\n"
        f"       steamcommunity.com/profiles/<steam64id>\n"
        f"    3. Or use https://steamid.io\n"
    )
    sys.exit(1)


def steam_owned_games(api_key: str, steam_id: str) -> list[Game]:
    url = "https://api.steampowered.com/IPlayerService/GetOwnedGames/v1/"
    params = {
        "key": api_key,
        "steamid": steam_id,
        "include_appinfo": 1,
        "include_played_free_games": 1,
        "format": "json",
    }
    r = requests.get(url, params=params)

    if r.status_code == 401:
        print(f"{RED}ERROR:{RESET} Invalid Steam API key.")
        sys.exit(1)
    if r.status_code == 400:
        print(
            f"{RED}ERROR:{RESET} Bad request — the Steam ID "
            f"'{steam_id}' may be invalid."
        )
        sys.exit(1)

    r.raise_for_status()
    data = r.json().get("response", {})
    games = data.get("games", [])

    if not games:
        print(
            f"  {YELLOW}WARNING:{RESET} No games returned. "
            f"Make sure your Steam profile & game details are PUBLIC."
        )

    return [
        Game(
            title=g["name"],
            source="steam",
            app_id=str(g["appid"]),
        )
        for g in games
    ]


_app_name_cache: dict[str, str] = {}

def load_app_name_cache(api_key: str) -> dict[str, str]:
    """
    Fetch the full Steam app list via IStoreService/GetAppList/v1/.
    This replaces the deprecated ISteamApps/GetAppList/v2/.
    Requires an API key and paginates with last_appid.
    """
    global _app_name_cache
    if _app_name_cache:
        return _app_name_cache

    print("  Loading Steam app name database...")
    all_apps: list[dict] = []
    last_appid = 0
    max_results = 50000

    while True:
        url = "https://api.steampowered.com/IStoreService/GetAppList/v1/"
        params = {
            "key": api_key,
            "max_results": max_results,
            "last_appid": last_appid,
        }
        try:
            r = requests.get(url, params=params, timeout=30)
            r.raise_for_status()
            data = r.json().get("response", {})
            apps = data.get("apps", [])
            if not apps:
                break
            all_apps.extend(apps)
            last_appid = apps[-1]["appid"]
            # If we got fewer than max_results, we've reached the end
            if len(apps) < max_results:
                break
        except requests.RequestException as e:
            print(
                f"  {YELLOW}WARNING:{RESET} Error loading app list: {e}"
            )
            break

    _app_name_cache = {
        str(app["appid"]): app["name"]
        for app in all_apps
        if app.get("name")
    }
    print(f"  Loaded {len(_app_name_cache)} app names.")
    return _app_name_cache

def resolve_app_names(api_key: str, appids: list[str]) -> dict[str, str]:
    """Resolve Steam app IDs to names via the cached full app list."""
    cache = load_app_name_cache(api_key)
    return {appid: cache.get(appid, f"App {appid}") for appid in appids}


def steam_wishlist(api_key: str, steam_id: str) -> list[Game]:
    """Fetch Steam wishlist via IWishlistService (new endpoint)."""
    url = "https://api.steampowered.com/IWishlistService/GetWishlist/v1/"
    params = {
        "key": api_key,
        "steamid": steam_id,
    }
    r = requests.get(url, params=params)

    if r.status_code != 200:
        print(
            f"  {YELLOW}WARNING:{RESET} Could not fetch Steam wishlist "
            f"(HTTP {r.status_code}). Is your profile public?"
        )
        return []

    data = r.json().get("response", {})
    items = data.get("items", [])

    if not items:
        print(
            f"  {YELLOW}NOTE:{RESET} Steam wishlist is empty or profile is not public."
        )
        return []

    appids = [str(item["appid"]) for item in items]
    print(f"  Resolving names for {len(appids)} wishlist items...")
    names = resolve_app_names(api_key, appids)

    return [
        Game(
            title=names.get(str(item["appid"]), f"App {item['appid']}"),
            source="steam",
            app_id=str(item["appid"]),
        )
        for item in items
    ]


# ─── Epic (via legendary CLI) ────────────────────────────────────────


def epic_owned_games() -> list[Game]:
    """Use `legendary list-games --json` to get Epic library."""
    try:
        result = subprocess.run(
            ["legendary", "list-games", "--json"],
            capture_output=True,
            text=True,
            check=True,
        )
    except FileNotFoundError:
        print(
            f"{RED}ERROR:{RESET} `legendary` not found. Install it:\n"
            "  pip install legendary-gl\n"
            "Then log in once:\n"
            "  legendary auth"
        )
        sys.exit(1)
    except subprocess.CalledProcessError as e:
        print(f"{RED}ERROR running legendary:{RESET} {e.stderr}")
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


def epic_wishlist() -> list[Game]:
    """
    Use `legendary wishlist --json` if available.
    Older versions may not support this.
    """
    try:
        result = subprocess.run(
            ["legendary", "wishlist", "--json"],
            capture_output=True,
            text=True,
            check=True,
        )
    except (FileNotFoundError, subprocess.CalledProcessError):
        print(
            f"  {YELLOW}NOTE:{RESET} Could not fetch Epic wishlist "
            f"via legendary. Skipping.\n"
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


# ─── Matching Logic ──────────────────────────────────────────────────


def find_matches(
    list_a: list[Game],
    list_b: list[Game],
    threshold: int = 85,
) -> list[tuple[Game, Game, int]]:
    """
    Compare two game lists. Returns (game_a, game_b, score) tuples.
    """
    matches: list[tuple[Game, Game, int]] = []
    matched_b: set[int] = set()

    # Pass 1 — exact normalized match
    norm_b = {g.normalized: (i, g) for i, g in enumerate(list_b)}
    for a in list_a:
        if a.normalized in norm_b:
            idx, b = norm_b[a.normalized]
            matches.append((a, b, 100))
            matched_b.add(idx)

    # Pass 2 — fuzzy match (optional)
    if fuzz:
        remaining_a = [a for a in list_a if a.normalized not in norm_b]
        remaining_b = [(i, g) for i, g in enumerate(list_b) if i not in matched_b]
        for a in remaining_a:
            best_score = 0
            best_match = None
            best_idx = -1
            for idx, b in remaining_b:
                score = fuzz.token_sort_ratio(a.normalized, b.normalized)
                if score > best_score:
                    best_score = score
                    best_match = b
                    best_idx = idx
            if best_match and best_score >= threshold:
                matches.append((a, best_match, best_score))
                matched_b.add(best_idx)
                remaining_b = [(i, g) for i, g in remaining_b if i != best_idx]

    return sorted(matches, key=lambda m: m[2], reverse=True)


# ─── Display ─────────────────────────────────────────────────────────

CYAN = "\033[96m"
GREEN = "\033[92m"
YELLOW = "\033[93m"
RED = "\033[91m"
BOLD = "\033[1m"
RESET = "\033[0m"


def print_section(title: str):
    print(f"\n{BOLD}{CYAN}{'═' * 60}")
    print(f"  {title}")
    print(f"{'═' * 60}{RESET}\n")


def print_matches(matches: list[tuple[Game, Game, int]]):
    if not matches:
        print(f"  {GREEN}No matches found — no duplicates!{RESET}\n")
        return
    for a, b, score in matches:
        color = GREEN if score == 100 else YELLOW
        tag = "exact" if score == 100 else f"fuzzy {score}%"
        print(
            f"  {color}[{tag}]{RESET} "
            f"{BOLD}{a.title}{RESET} ({a.source})"
            f"  ↔  "
            f"{BOLD}{b.title}{RESET} ({b.source})"
        )
    print()


def print_summary(
    steam_owned: list[Game],
    epic_owned: list[Game],
    steam_wish: list[Game],
    epic_wish: list[Game],
    owned_dupes: list[tuple[Game, Game, int]],
    steam_wish_in_epic: list[tuple[Game, Game, int]],
    epic_wish_in_steam: list[tuple[Game, Game, int]],
):
    print_section("LIBRARY SIZES")
    print(f"  Steam owned   : {len(steam_owned)}")
    print(f"  Epic owned    : {len(epic_owned)}")
    print(f"  Steam wishlist: {len(steam_wish)}")
    print(f"  Epic wishlist : {len(epic_wish)}")

    print_section("DUPLICATE OWNED GAMES (own on BOTH stores)")
    print_matches(owned_dupes)

    print_section("STEAM WISHLIST → already OWN on Epic")
    print_matches(steam_wish_in_epic)

    print_section("EPIC WISHLIST → already OWN on Steam")
    print_matches(epic_wish_in_steam)


# ─── CLI ─────────────────────────────────────────────────────────────


def main():
    parser = argparse.ArgumentParser(
        prog="akimbo",
        description="Akimbo — Compare Steam & Epic libraries and wishlists.",
    )
    parser.add_argument("--steam-key", required=True, help="Steam Web API key")
    parser.add_argument(
        "--steam-id",
        required=True,
        help="Your 64-bit Steam ID OR vanity URL name",
    )
    parser.add_argument(
        "--threshold",
        type=int,
        default=85,
        help="Fuzzy match threshold 0-100 (default: 85)",
    )
    parser.add_argument(
        "--json-out",
        type=str,
        default=None,
        help="Optional: write results to a JSON file",
    )
    args = parser.parse_args()

    # ── Resolve Steam ID ──
    print(f"{BOLD}Resolving Steam ID...{RESET}")
    steam_id = resolve_steam_id(args.steam_key, args.steam_id)

    # ── Fetch everything ──
    print(f"{BOLD}Fetching Steam owned games...{RESET}")
    steam_owned = steam_owned_games(args.steam_key, steam_id)

    print(f"{BOLD}Fetching Steam wishlist...{RESET}")
    steam_wish = steam_wishlist(args.steam_key, steam_id)  # ← added args.steam_key

    print(f"{BOLD}Fetching Epic owned games (via legendary)...{RESET}")
    epic_owned = epic_owned_games()

    print(f"{BOLD}Fetching Epic wishlist (via legendary)...{RESET}")
    epic_wish = epic_wishlist()

    # ── Compare ──
    owned_dupes = find_matches(steam_owned, epic_owned, args.threshold)
    steam_wish_in_epic = find_matches(steam_wish, epic_owned, args.threshold)
    epic_wish_in_steam = find_matches(epic_wish, steam_owned, args.threshold)

    # ── Display ──
    print_summary(
        steam_owned,
        epic_owned,
        steam_wish,
        epic_wish,
        owned_dupes,
        steam_wish_in_epic,
        epic_wish_in_steam,
    )

    # ── Optional JSON export ──
    if args.json_out:
        output = {
            "owned_duplicates": [
                {"steam": a.title, "epic": b.title, "score": s}
                for a, b, s in owned_dupes
            ],
            "steam_wishlist_owned_on_epic": [
                {"wishlist_title": a.title, "epic_title": b.title, "score": s}
                for a, b, s in steam_wish_in_epic
            ],
            "epic_wishlist_owned_on_steam": [
                {
                    "wishlist_title": a.title,
                    "steam_title": b.title,
                    "score": s,
                }
                for a, b, s in epic_wish_in_steam
            ],
        }
        with open(args.json_out, "w") as f:
            json.dump(output, f, indent=2)
        print(f"\n{GREEN}Results written to {args.json_out}{RESET}")


if __name__ == "__main__":
    main()
