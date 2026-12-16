"""Application data directories honoring ROCKETCFD_DATA_DIR isolation."""
from __future__ import annotations

import os
from pathlib import Path


def user_data_dir() -> Path:
    """Return the user-writable RocketCFD data directory."""
    override = os.environ.get("ROCKETCFD_DATA_DIR", "").strip()
    if override:
        return Path(override).expanduser()
    return Path.home() / "RocketCFD"
