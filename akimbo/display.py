"""CLI display helpers and colors."""

from .models import Game

COLORS = {
    "cyan": "\033[96m",
    "green": "\033[92m",
    "yellow": "\033[93m",
    "red": "\033[91m",
    "bold": "\033[1m",
    "reset": "\033[0m",
}

type MatchResult = tuple[Game, Game, int]


def print_section(title: str):
    c = COLORS
    print(f"\n{c['bold']}{c['cyan']}{'═' * 60}")
    print(f"  {title}")
    print(f"{'═' * 60}{c['reset']}\n")


def print_matches(matches: list[MatchResult]):
    c = COLORS
    if not matches:
        print(
            f"  {c['green']}No matches found — no duplicates!"
            f"{c['reset']}\n"
        )
        return
    for a, b, score in matches:
        color = c["green"] if score == 100 else c["yellow"]
        tag = "exact" if score == 100 else f"fuzzy {score}%"
        print(
            f"  {color}[{tag}]{c['reset']} "
            f"{c['bold']}{a.title}{c['reset']} ({a.source})"
            f"  ↔  "
            f"{c['bold']}{b.title}{c['reset']} ({b.source})"
        )
    print()


def print_summary(
    steam_owned: list[Game],
    epic_owned: list[Game],
    steam_wish: list[Game],
    epic_wish: list[Game],
    owned_dupes: list[MatchResult],
    steam_wish_in_epic: list[MatchResult],
    epic_wish_in_steam: list[MatchResult],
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