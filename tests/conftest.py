"""Pytest fixtures and test helpers for RocketCFD."""  # noqa: 29
from __future__ import annotations

import subprocess
import tempfile
from collections.abc import Callable
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def isolated_tempdir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Redirect temporary files and app data to pytest's tmp_path for every test."""
    scratch = tmp_path / "tmp"
    scratch.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(scratch))
    monkeypatch.setenv("ROCKETCFD_DATA_DIR", str(tmp_path / "data"))


def fake_subprocess_run(returncode: int = 0, stdout: str = "", stderr: str = "") -> Callable[..., subprocess.CompletedProcess]:
    """Return a subprocess.run monkeypatch target returning a fixed CompletedProcess."""

    def _fake_run(*_args: object, **_kwargs: object) -> subprocess.CompletedProcess:
        return subprocess.CompletedProcess(args=[], returncode=returncode, stdout=stdout, stderr=stderr)

    return _fake_run


class FakeOpenFOAMReaderTimeMixin:
    """Shared no-op time-selection method for fake pyvista reader test doubles."""

    def set_active_time_value(self, value: float) -> None:  # noqa: 21
        """Ignore active time selection in mocked reader tests."""
        del value
        return None
