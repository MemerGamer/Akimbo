"""Core data types and normalization."""

import re
from dataclasses import dataclass

STRIP_SUFFIXES = [
    "game of the year edition",
    "goty edition",
    "definitive edition",
    "complete edition",
    "deluxe edition",
    "standard edition",
    "enhanced edition",
]


def normalize(name: str) -> str:
    """Lowercase, strip punctuation/whitespace for comparison."""
    name = name.lower().strip()
    name = re.sub(r"[^\w\s]", "", name)
    name = re.sub(r"\s+", " ", name)
    for suffix in STRIP_SUFFIXES:
        name = name.replace(suffix, "").strip()
    return name


@dataclass
class Game:
    title: str
    source: str  # "steam" | "epic"
    app_id: str = ""

    @property
    def normalized(self) -> str:
        return normalize(self.title)