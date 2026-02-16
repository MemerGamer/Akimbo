"""Configuration loading from TOML."""

import sys
from dataclasses import dataclass, field
from pathlib import Path

if sys.version_info >= (3, 11):
    import tomllib
else:
    try:
        import tomllib
    except ModuleNotFoundError:
        import tomli as tomllib  # type: ignore[no-redef]


CONFIG_PATH = Path("config.toml")
EXAMPLE_PATH = Path("example.config.toml")


@dataclass
class SteamConfig:
    api_key: str = ""
    steam_id: str = ""


@dataclass
class MatchingConfig:
    threshold: int = 85


@dataclass
class OutputConfig:
    json_out: str = ""


@dataclass
class UIConfig:
    mode: str = "cli"  # "cli" or "gui"
    debug: bool = False  # when true, log progress/debug to console (including in GUI)

@dataclass
class CacheConfig:
    steam_applist_ttl_hours: int = 24


@dataclass
class AppConfig:
    steam: SteamConfig = field(default_factory=SteamConfig)
    matching: MatchingConfig = field(default_factory=MatchingConfig)
    output: OutputConfig = field(default_factory=OutputConfig)
    ui: UIConfig = field(default_factory=UIConfig)
    cache: CacheConfig = field(default_factory=CacheConfig)

def load_config(path: Path = CONFIG_PATH) -> AppConfig:
    """Load config from TOML file, falling back to defaults."""
    if not path.exists():
        print(
            f"WARNING: {path} not found.\n"
            f"  Copy {EXAMPLE_PATH} → {path} and fill in your details.\n"
        )
        sys.exit(1)

    with open(path, "rb") as f:
        raw = tomllib.load(f)

    steam_raw = raw.get("steam", {})
    matching_raw = raw.get("matching", {})
    output_raw = raw.get("output", {})
    ui_raw = raw.get("ui", {})
    cache_raw = raw.get("cache", {})
    
    config = AppConfig(
        steam=SteamConfig(
            api_key=steam_raw.get("api_key", ""),
            steam_id=steam_raw.get("steam_id", ""),
        ),
        matching=MatchingConfig(
            threshold=matching_raw.get("threshold", 85),
        ),
        output=OutputConfig(
            json_out=output_raw.get("json_out", ""),
        ),
        ui=UIConfig(
            mode=ui_raw.get("mode", "cli"),
            debug=ui_raw.get("debug", False),
        ),
        cache=CacheConfig(
            steam_applist_ttl_hours=cache_raw.get(
                "steam_applist_ttl_hours", 24
            ),
        ),
    )

    if not config.steam.api_key or not config.steam.steam_id:
        print(
            "ERROR: steam.api_key and steam.steam_id must be set "
            "in config.toml"
        )
        sys.exit(1)

    return config