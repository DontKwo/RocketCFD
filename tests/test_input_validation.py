"""Tests for parametric geometry validation, flow condition bounds, and unreadable CAD files."""
from __future__ import annotations

from pathlib import Path

import pytest

from rocketcfd.gui.studio_compute import (
    build_condition_payload,
    build_defaults_payload,
    build_geometry_with_panel,
    import_cad_payload,
)


@pytest.mark.parametrize("fin_count", [0, 2, 9, 500])
def test_fin_count_out_of_range_warns(fin_count: int) -> None:
    """Record explicit warning when fin count is clamped into [3, 8]."""
    res, panel = build_geometry_with_panel({"fin_count": fin_count})
    assert res["ok"] is True
    assert panel is not None
    expected = max(3, min(8, fin_count))
    assert any(f"using {expected}" in w for w in res["warnings"])


@pytest.mark.parametrize("bad_fin_count", [2.5, "abc"])
def test_non_integer_fin_count_rejected(bad_fin_count: object) -> None:
    """Reject fractional or non-numeric fin counts explicitly."""
    res, panel = build_geometry_with_panel({"fin_count": bad_fin_count})
    assert res["ok"] is False
    assert panel is None
    assert res["error"] == "Fin count must be a whole number from 3 to 8."


@pytest.mark.parametrize("bad_diameter", [1e9, float("inf"), float("nan")])
def test_invalid_diameter_rejected(bad_diameter: float) -> None:
    """Reject non-finite or excessively large diameters."""
    res, panel = build_geometry_with_panel({"diameter": bad_diameter})
    assert res["ok"] is False
    assert panel is None
    assert "must be a number between 0 and 100 m." in res["error"]


@pytest.mark.parametrize("bad_altitude", [-100.0, 200000.0])
def test_out_of_range_altitude_rejected(bad_altitude: float) -> None:
    """Reject altitudes outside [0, 80000] m."""
    res = build_condition_payload({"altitude_m": bad_altitude})
    assert res["ok"] is False
    assert res["error"] == "Altitude must be between 0 and 80000 m."


def test_out_of_range_alpha_rejected() -> None:
    """Reject angles of attack outside [-25, 25] degrees."""
    res = build_condition_payload({"alpha_deg": 95.0})
    assert res["ok"] is False
    assert res["error"] == "Angle of attack must be between -25 and 25 degrees."


def test_valid_defaults_emit_no_warnings() -> None:
    """Produce zero validation warnings for default geometry and flow inputs."""
    res, panel = build_geometry_with_panel({})
    assert res["ok"] is True
    assert panel is not None
    assert res["warnings"] == []

    cond = build_condition_payload({})
    assert cond["ok"] is True
    assert cond["warnings"] == []


@pytest.mark.parametrize("subdir", ["", "dk test \u00f1 \u65e5\u672c"])
def test_unreadable_stl_returns_friendly_error(tmp_path: Path, subdir: str) -> None:
    """Return a user-facing surface-mesh error on garbage STL paths including Unicode dirs."""
    folder = tmp_path / subdir if subdir else tmp_path
    folder.mkdir(parents=True, exist_ok=True)
    bad_file = folder / "garbage.stl"
    bad_file.write_bytes(b"not an stl")
    res, panel = import_cad_payload({"filePath": str(bad_file)})
    assert res["ok"] is False
    assert panel is None
    assert "not a valid STL" in res["error"]


def test_defaults_payload_reports_boolean_brep_available() -> None:
    """Expose boolean brepAvailable flag in /api/defaults payload."""
    defaults = build_defaults_payload()
    assert defaults["ok"] is True
    assert isinstance(defaults["brepAvailable"], bool)
