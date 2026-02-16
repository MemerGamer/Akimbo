"""Steam API integration."""

from pathlib import Path
import sys
import time
import json as _json
import requests

from .display import COLORS, log_verbose
from .models import Game

_CACHE_DIR = Path.home() / ".cache" / "akimbo"
_CACHE_FILE = _CACHE_DIR / "steam_applist.json"


_app_name_cache: dict[str, str] = {}
_app_name_cache_loaded_at: float | None = None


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
        log_verbose(f"  Resolved vanity URL '{steam_id_or_vanity}' → {steam_id}")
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
        log_verbose(
            f"  {c['yellow']}WARNING:{c['reset']} No games returned. "
            f"Is your Steam profile & game details PUBLIC?"
        )

    return [
        Game(title=g["name"], source="steam", app_id=str(g["appid"])) for g in games
    ]


def _load_app_name_cache(
    api_key: str,
    cache_ttl_seconds: int = 86400,
) -> dict[str, str]:
    """
    Fetch the full Steam app list via IStoreService/GetAppList/v1/.
    Caches to disk; invalidates after `cache_ttl_seconds`.
    Also enforces TTL for the in-memory cache (important for GUI runs).
    """
    global _app_name_cache, _app_name_cache_loaded_at
    c = COLORS

    # 1) In-memory TTL check
    if _app_name_cache and _app_name_cache_loaded_at is not None:
        age = time.time() - _app_name_cache_loaded_at
        if age < cache_ttl_seconds:
            return _app_name_cache

        # Expired -> drop it so we reload from disk/API
        _app_name_cache = {}
        _app_name_cache_loaded_at = None

    # 2) Disk cache TTL check
    if _CACHE_FILE.exists():
        age = time.time() - _CACHE_FILE.stat().st_mtime
        if age < cache_ttl_seconds:
            log_verbose(
                f"  Loading Steam app names from cache "
                f"(age: {int(age // 3600)}h {int((age % 3600) // 60)}m)..."
            )
            try:
                with open(_CACHE_FILE, "r", encoding="utf-8") as f:
                    _app_name_cache = _json.load(f)
                _app_name_cache_loaded_at = time.time()
                log_verbose(f"  Loaded {len(_app_name_cache)} app names from cache.")
                return _app_name_cache
            except (_json.JSONDecodeError, OSError):
                # corrupted / partial file -> fall through to fresh fetch
                pass
        else:
            log_verbose("  Steam app name cache expired, refreshing...")

    # 3) Fresh fetch from Steam
    log_verbose("  Downloading Steam app name database...")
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

            if len(apps) < max_results:
                break
        except requests.RequestException as e:
            log_verbose(f"  {c['yellow']}WARNING:{c['reset']} Error loading app list: {e}")
            break

    _app_name_cache = {
        str(app["appid"]): app["name"] for app in all_apps if app.get("name")
    }
    _app_name_cache_loaded_at = time.time()
    log_verbose(f"  Loaded {len(_app_name_cache)} app names.")

    # 4) Atomic write (prevents partial JSON on crash)
    try:
        _CACHE_DIR.mkdir(parents=True, exist_ok=True)
        tmp = _CACHE_FILE.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            _json.dump(_app_name_cache, f)
        tmp.replace(_CACHE_FILE)
    except OSError as e:
        log_verbose(f"  {c['yellow']}WARNING:{c['reset']} Could not write cache: {e}")

    return _app_name_cache


def _resolve_app_names(
    api_key: str,
    appids: list[str],
    cache_ttl_seconds: int,
) -> dict[str, str]:
    cache = _load_app_name_cache(api_key, cache_ttl_seconds=cache_ttl_seconds)
    return {appid: cache.get(appid, f"App {appid}") for appid in appids}


def get_wishlist(
    api_key: str,
    steam_id: str,
    cache_ttl_seconds: int = 86400,
) -> list[Game]:
    """Fetch Steam wishlist via IWishlistService."""
    c = COLORS
    url = "https://api.steampowered.com/IWishlistService/GetWishlist/v1/"
    params = {"key": api_key, "steamid": steam_id}
    r = requests.get(url, params=params, timeout=30)

    if r.status_code != 200:
        log_verbose(
            f"  {c['yellow']}WARNING:{c['reset']} Could not fetch "
            f"Steam wishlist (HTTP {r.status_code}). Is your profile public?"
        )
        return []

    data = r.json().get("response", {})
    items = data.get("items", [])

    if not items:
        log_verbose(
            f"  {c['yellow']}NOTE:{c['reset']} Steam wishlist is "
            f"empty or profile is not public."
        )
        return []

    appids = [str(item["appid"]) for item in items]
    log_verbose(f"  Resolving names for {len(appids)} wishlist items...")
    names = _resolve_app_names(api_key, appids, cache_ttl_seconds=cache_ttl_seconds)

    return [
        Game(
            title=names.get(str(item["appid"]), f"App {item['appid']}"),
            source="steam",
            app_id=str(item["appid"]),
        )
        for item in items
    ]
