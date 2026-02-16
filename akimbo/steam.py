"""Steam API integration."""

import sys

import requests

from .display import COLORS
from .models import Game

_app_name_cache: dict[str, str] = {}


def resolve_steam_id(api_key: str, steam_id_or_vanity: str) -> str:
    """
    Accept either a 64-bit Steam ID or a vanity URL name.
    If numeric and 17 digits, use as-is.
    Otherwise, resolve via the Steam API.
    """
    if steam_id_or_vanity.isdigit() and len(steam_id_or_vanity) == 17:
        return steam_id_or_vanity

    url = "https://api.steampowered.com/ISteamUser/ResolveVanityURL/v1/"
    params = {"key": api_key, "vanityurl": steam_id_or_vanity}
    r = requests.get(url, params=params)
    r.raise_for_status()
    data = r.json().get("response", {})

    if data.get("success") == 1:
        steam_id = data["steamid"]
        print(
            f"  Resolved vanity URL '{steam_id_or_vanity}' → {steam_id}"
        )
        return steam_id

    c = COLORS
    print(
        f"{c['red']}ERROR:{c['reset']} Could not resolve "
        f"'{steam_id_or_vanity}' to a Steam ID.\n"
        f"  Pass your 17-digit Steam64 ID directly, or check your "
        f"vanity URL.\n"
        f"  Find it at: https://steamid.io\n"
    )
    sys.exit(1)


def get_owned_games(api_key: str, steam_id: str) -> list[Game]:
    """Fetch owned games including free-to-play titles."""
    c = COLORS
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
        print(f"{c['red']}ERROR:{c['reset']} Invalid Steam API key.")
        sys.exit(1)
    if r.status_code == 400:
        print(
            f"{c['red']}ERROR:{c['reset']} Bad request — Steam ID "
            f"'{steam_id}' may be invalid."
        )
        sys.exit(1)

    r.raise_for_status()
    data = r.json().get("response", {})
    games = data.get("games", [])

    if not games:
        print(
            f"  {c['yellow']}WARNING:{c['reset']} No games returned. "
            f"Is your Steam profile & game details PUBLIC?"
        )

    return [
        Game(title=g["name"], source="steam", app_id=str(g["appid"]))
        for g in games
    ]


def _load_app_name_cache(api_key: str) -> dict[str, str]:
    """
    Fetch the full Steam app list via IStoreService/GetAppList/v1/.
    Paginated; requires API key.
    """
    global _app_name_cache
    if _app_name_cache:
        return _app_name_cache

    c = COLORS
    print("  Loading Steam app name database...")
    all_apps: list[dict] = []
    last_appid = 0
    max_results = 50000

    while True:
        url = (
            "https://api.steampowered.com/IStoreService/GetAppList/v1/"
        )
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
            if len(apps) < max_results:
                break
        except requests.RequestException as e:
            print(
                f"  {c['yellow']}WARNING:{c['reset']} "
                f"Error loading app list: {e}"
            )
            break

    _app_name_cache = {
        str(app["appid"]): app["name"]
        for app in all_apps
        if app.get("name")
    }
    print(f"  Loaded {len(_app_name_cache)} app names.")
    return _app_name_cache


def _resolve_app_names(
    api_key: str, appids: list[str]
) -> dict[str, str]:
    """Resolve Steam app IDs to names via the cached full app list."""
    cache = _load_app_name_cache(api_key)
    return {appid: cache.get(appid, f"App {appid}") for appid in appids}


def get_wishlist(api_key: str, steam_id: str) -> list[Game]:
    """Fetch Steam wishlist via IWishlistService."""
    c = COLORS
    url = (
        "https://api.steampowered.com/IWishlistService/GetWishlist/v1/"
    )
    params = {"key": api_key, "steamid": steam_id}
    r = requests.get(url, params=params)

    if r.status_code != 200:
        print(
            f"  {c['yellow']}WARNING:{c['reset']} Could not fetch "
            f"Steam wishlist (HTTP {r.status_code}). "
            f"Is your profile public?"
        )
        return []

    data = r.json().get("response", {})
    items = data.get("items", [])

    if not items:
        print(
            f"  {c['yellow']}NOTE:{c['reset']} Steam wishlist is "
            f"empty or profile is not public."
        )
        return []

    appids = [str(item["appid"]) for item in items]
    print(f"  Resolving names for {len(appids)} wishlist items...")
    names = _resolve_app_names(api_key, appids)

    return [
        Game(
            title=names.get(
                str(item["appid"]), f"App {item['appid']}"
            ),
            source="steam",
            app_id=str(item["appid"]),
        )
        for item in items
    ]