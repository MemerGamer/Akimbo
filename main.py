#!/usr/bin/env python3
"""Akimbo — Steam ↔ Epic Library & Wishlist Comparator."""

import json

from akimbo.config import load_config
from akimbo.display import COLORS, print_summary, set_log_context
from akimbo.epic import get_owned_games as epic_owned
from akimbo.epic import get_wishlist as epic_wishlist
from akimbo.matcher import find_matches
from akimbo.steam import (
    get_owned_games as steam_owned_games,
    get_wishlist as steam_wishlist_games,
    resolve_steam_id,
)


def run_cli():
    """Run Akimbo in CLI mode."""
    config = load_config()
    c = COLORS

    # ── Print Akimbo ASCII Art ──
    print(f"""{c['bold']}
    ▄▄     ▄▄           ██               ▄▄                 
   ████    ██           ▀▀               ██                 
   ████    ██ ▄██▀    ████     ████▄██▄  ██▄███▄    ▄████▄  
  ██  ██   ██▄██        ██     ██ ██ ██  ██▀  ▀██  ██▀  ▀██ 
  ██████   ██▀██▄       ██     ██ ██ ██  ██    ██  ██    ██ 
 ▄██  ██▄  ██  ▀█▄   ▄▄▄██▄▄▄  ██ ██ ██  ███▄▄██▀  ▀██▄▄██▀ 
 ▀▀    ▀▀  ▀▀   ▀▀▀  ▀▀▀▀▀▀▀▀  ▀▀ ▀▀ ▀▀  ▀▀ ▀▀▀      ▀▀▀▀   
    {c['reset']}""")

    # ── Resolve Steam ID ──
    print(f"{c['bold']}Resolving Steam ID...{c['reset']}")
    steam_id = resolve_steam_id(config.steam.api_key, config.steam.steam_id)

    # ── Fetch ──
    print(f"{c['bold']}Fetching Steam owned games...{c['reset']}")
    s_owned = steam_owned_games(config.steam.api_key, steam_id)

    print(f"{c['bold']}Fetching Steam wishlist...{c['reset']}")
    cache_ttl_seconds = config.cache.steam_applist_ttl_hours * 3600
    s_wish = steam_wishlist_games(
        config.steam.api_key,
        steam_id,
        cache_ttl_seconds,
    )

    print(f"{c['bold']}Fetching Epic owned games (via legendary)...{c['reset']}")
    e_owned = epic_owned()

    print(f"{c['bold']}Fetching Epic wishlist (via legendary)...{c['reset']}")
    e_wish = epic_wishlist()

    # ── Match ──
    threshold = config.matching.threshold
    owned_dupes = find_matches(s_owned, e_owned, threshold)
    sw_in_epic = find_matches(s_wish, e_owned, threshold)
    ew_in_steam = find_matches(e_wish, s_owned, threshold)

    # ── Display ──
    print_summary(
        s_owned,
        e_owned,
        s_wish,
        e_wish,
        owned_dupes,
        sw_in_epic,
        ew_in_steam,
    )

    # ── JSON export ──
    if config.output.json_out:
        output = {
            "owned_duplicates": [
                {"steam": a.title, "epic": b.title, "score": s}
                for a, b, s in owned_dupes
            ],
            "steam_wishlist_owned_on_epic": [
                {
                    "wishlist_title": a.title,
                    "epic_title": b.title,
                    "score": s,
                }
                for a, b, s in sw_in_epic
            ],
            "epic_wishlist_owned_on_steam": [
                {
                    "wishlist_title": a.title,
                    "steam_title": b.title,
                    "score": s,
                }
                for a, b, s in ew_in_steam
            ],
        }
        with open(config.output.json_out, "w") as f:
            json.dump(output, f, indent=2)
        print(f"\n{c['green']}Results written to {config.output.json_out}{c['reset']}")


def main():
    config = load_config()
    set_log_context(gui=(config.ui.mode == "gui"), debug=config.ui.debug)

    if config.ui.mode == "gui":
        from akimbo.gui import run_gui

        run_gui(config)
    else:
        run_cli()


if __name__ == "__main__":
    main()
