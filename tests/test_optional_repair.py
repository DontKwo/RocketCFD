"""Tests confirming the core app imports cleanly without copyleft repair packages."""
from __future__ import annotations

import subprocess
import sys

import numpy as np
import pytest
import trimesh

from rocketcfd import geometry


def test_web_app_imports_without_copyleft_repair_stack() -> None:
    """Ensure rocketcfd.gui.web_app imports when pymeshfix, pyvista, and vtk are unavailable."""
    code = (
        "import sys; "
        "[sys.modules.__setitem__(n, None) for n in ('pymeshfix', 'pyvista', 'vtkmodules', 'vtk')]; "
        "import rocketcfd.gui.web_app"
    )
    completed = subprocess.run([sys.executable, "-c", code], check=True)
    assert completed.returncode == 0


def test_ensure_watertight_fallback_when_pymeshfix_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pass watertight meshes and raise repair-extra hint when open meshes cannot be closed."""
    monkeypatch.setattr(geometry, "pymeshfix", None)

    closed = trimesh.creation.box(extents=[1.0, 1.0, 1.0])
    repaired_closed, report = geometry.ensure_watertight(closed)
    assert repaired_closed.is_watertight
    assert report.was_watertight is True

    raw_box = trimesh.creation.box(extents=[1.0, 1.0, 1.0])
    open_mesh = trimesh.Trimesh(vertices=np.asarray(raw_box.vertices), faces=np.asarray(raw_box.faces[:-4]))
    try:
        repaired_open, _open_report = geometry.ensure_watertight(open_mesh)
        assert repaired_open.is_watertight
    except geometry.GeometryNotWatertightError as exc:
        assert "uv sync --extra repair" in str(exc)
