"""Helpers for per-platform persistent browser profiles."""

from pathlib import Path


def get_profile_dir(platform: str) -> Path:
    """
    Return a persistent profile directory for a given platform.

    Using separate profiles reduces cross-site contamination and makes it
    easier to debug login persistence per platform.
    """
    safe = (platform or "default").lower().strip()
    return Path("./data/browser_profiles") / safe

