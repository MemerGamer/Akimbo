"""Game list matching logic — exact and fuzzy."""

from .models import Game

try:
    from thefuzz import fuzz
except ImportError:
    fuzz = None  # type: ignore[assignment]

type MatchResult = tuple[Game, Game, int]


def find_matches(
    list_a: list[Game],
    list_b: list[Game],
    threshold: int = 85,
) -> list[MatchResult]:
    """
    Compare two game lists.
    Returns list of (game_a, game_b, score) tuples.
    Pass 1: exact normalized match.
    Pass 2: fuzzy match via thefuzz (if installed).
    """
    matches: list[MatchResult] = []
    matched_b: set[int] = set()

    # Pass 1 — exact normalized
    norm_b = {g.normalized: (i, g) for i, g in enumerate(list_b)}
    for a in list_a:
        if a.normalized in norm_b:
            idx, b = norm_b[a.normalized]
            matches.append((a, b, 100))
            matched_b.add(idx)

    # Pass 2 — fuzzy
    if fuzz:
        remaining_a = [
            a for a in list_a if a.normalized not in norm_b
        ]
        remaining_b = [
            (i, g)
            for i, g in enumerate(list_b)
            if i not in matched_b
        ]
        for a in remaining_a:
            best_score = 0
            best_match = None
            best_idx = -1
            for idx, b in remaining_b:
                score = fuzz.token_sort_ratio(
                    a.normalized, b.normalized
                )
                if score > best_score:
                    best_score = score
                    best_match = b
                    best_idx = idx
            if best_match and best_score >= threshold:
                matches.append((a, best_match, best_score))
                matched_b.add(best_idx)
                remaining_b = [
                    (i, g) for i, g in remaining_b if i != best_idx
                ]

    return sorted(matches, key=lambda m: m[2], reverse=True)