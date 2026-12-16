"""Validation for runner settings that end up inside shell command strings."""
from __future__ import annotations

import re

_PATH_RE = re.compile(r"[A-Za-z0-9_./~:\\ -]+")
_NAME_RE = re.compile(r"[A-Za-z0-9_.:/-]+")
_NAME_KEYS = frozenset({"wsl_distro", "docker_image"})


def validated_runner_setting(key: str, value: str) -> str:
    """Validate a runner path or image/distro identifier against safe characters."""
    pattern = _NAME_RE if key in _NAME_KEYS else _PATH_RE
    if not value or len(value) > 260 or value.startswith("-") or pattern.fullmatch(value) is None:
        raise ValueError(f"Runner setting '{key}' is empty or contains characters that are not allowed.")
    return value
