#!/usr/bin/env python3
"""Shared configuration for Yandex SEO tools.

Loads settings from environment variables or ~/.yandex-seo/config.json.
"""

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

CONFIG_DIR = Path.home() / ".yandex-seo"
CONFIG_FILE = CONFIG_DIR / "config.json"
DEFAULT_CACHE_DIR = CONFIG_DIR / "cache"

# Region presets: (search_type, localization, lang, geo_id)
REGION_PRESETS = {
    "ru": {
        "search_type": "SEARCH_TYPE_RU",
        "localization": "LOCALIZATION_RU",
        "lang": "ru",
        "geo_id": 225,  # Russia
    },
    "en": {
        "search_type": "SEARCH_TYPE_WORLD",
        "localization": "LOCALIZATION_EN",
        "lang": "en",
        "geo_id": 0,
    },
    "tr": {
        "search_type": "SEARCH_TYPE_TR",
        "localization": "LOCALIZATION_TR",
        "lang": "tr",
        "geo_id": 983,  # Turkey
    },
}


@dataclass
class Config:
    api_key: str = ""
    folder_id: str = ""
    default_region: str = "ru"
    default_limit: int = 10
    cache_dir: str = str(DEFAULT_CACHE_DIR)

    @classmethod
    def load(cls) -> "Config":
        """Load config from env vars first, then fall back to config file."""
        cfg = cls()

        # Try loading from config file first (lower priority)
        if CONFIG_FILE.exists():
            try:
                with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                cfg.api_key = data.get("api_key", "")
                cfg.folder_id = data.get("folder_id", "")
                cfg.default_region = data.get("default_region", "ru")
                cfg.default_limit = data.get("default_limit", 10)
                cfg.cache_dir = data.get("cache_dir", str(DEFAULT_CACHE_DIR))
            except (json.JSONDecodeError, OSError):
                pass

        # Environment variables override config file
        if os.environ.get("YANDEX_SEARCH_API_KEY"):
            cfg.api_key = os.environ["YANDEX_SEARCH_API_KEY"]
        if os.environ.get("YANDEX_FOLDER_ID"):
            cfg.folder_id = os.environ["YANDEX_FOLDER_ID"]

        return cfg

    def save(self) -> None:
        """Save current config to ~/.yandex-seo/config.json."""
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        data = {
            "api_key": self.api_key,
            "folder_id": self.folder_id,
            "default_region": self.default_region,
            "default_limit": self.default_limit,
            "cache_dir": self.cache_dir,
        }
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)

    def ensure_cache_dir(self) -> Path:
        """Create and return the cache directory path."""
        p = Path(self.cache_dir)
        p.mkdir(parents=True, exist_ok=True)
        return p

    def get_region_preset(self, region: Optional[str] = None) -> dict:
        """Get region preset dict. Falls back to default_region."""
        r = region or self.default_region
        if r not in REGION_PRESETS:
            raise ValueError(
                f"Unknown region '{r}'. Supported: {', '.join(REGION_PRESETS.keys())}"
            )
        return REGION_PRESETS[r]

    def validate(self) -> None:
        """Raise ValueError if required fields are missing."""
        if not self.api_key:
            raise ValueError(
                "YANDEX_SEARCH_API_KEY not set. "
                "Set env var or add to ~/.yandex-seo/config.json"
            )
        if not self.folder_id:
            raise ValueError(
                "YANDEX_FOLDER_ID not set. "
                "Set env var or add to ~/.yandex-seo/config.json"
            )


if __name__ == "__main__":
    import sys

    cfg = Config.load()
    print(json.dumps({
        "api_key": cfg.api_key[:8] + "..." if cfg.api_key else "(not set)",
        "folder_id": cfg.folder_id or "(not set)",
        "default_region": cfg.default_region,
        "default_limit": cfg.default_limit,
        "cache_dir": cfg.cache_dir,
    }, indent=2, ensure_ascii=False))
