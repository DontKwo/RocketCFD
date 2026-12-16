"""Tests for bundled pre-computed OpenFOAM sample result datasets and 3D Cp mapping."""
from __future__ import annotations

import pytest

from rocketcfd.gui.openfoam_results import RESULT_HEADERS
from rocketcfd.gui.sample_results import build_sample_result_payload, list_sample_datasets
from rocketcfd.gui.studio_compute import build_default_panel_mesh
from rocketcfd.solver_selection import select_solver


def test_sample_datasets_align_with_select_solver() -> None:
    """Verify all 3 sample datasets match select_solver(mach) boundaries."""
    samples = list_sample_datasets()
    assert len(samples) == 3
    by_id = {item["id"]: item for item in samples}
    assert set(by_id.keys()) == {"subsonic_simplefoam", "transonic_rhopimple", "supersonic_rhocentral"}

    for item in samples:
        expected = select_solver(float(item["mach"]))
        assert item["solver"] == expected.application
        assert item["regime"] == expected.regime


def test_build_sample_result_payloads_complete() -> None:
    """Verify each sample builds exact 18-column rows, residuals, Cp range, and analytical table."""
    panel = build_default_panel_mesh()
    expected_badges = {
        "subsonic_simplefoam": "PASS",
        "transonic_rhopimple": "CAUTION",
        "supersonic_rhocentral": "PASS",
    }
    for sample_id, expected_badge in expected_badges.items():
        res = build_sample_result_payload(sample_id, panel, {})
        assert res["ok"] is True
        assert str(res["residualsPlot"]).startswith("data:image/png;base64,")
        assert len(res["logs"]) >= 3

        rows = res["rows"]
        assert len(rows) >= 3
        for row in rows:
            assert list(row.keys()) == RESULT_HEADERS

        csv_header = str(res["csv"]).splitlines()[0].split(",")
        assert csv_header == RESULT_HEADERS

        mesh3d = res["mesh3d"]
        assert len(mesh3d["cpScalars"]) == panel.vertices.shape[0]
        cp_min, cp_max = mesh3d["cpRange"]
        assert cp_min < cp_max
        assert "OpenFOAM Sample Cp" in str(mesh3d["cpSource"])

        comp = res["analyticalComparison"]
        assert len(comp["rows"]) == len(rows)
        assert all(row["badge"] == expected_badge for row in comp["rows"])

    missing = build_sample_result_payload("unknown_sample", panel, {})
    assert missing["ok"] is False


@pytest.mark.parametrize("sample_id", ["subsonic_simplefoam", "transonic_rhopimple", "supersonic_rhocentral"])
def test_sample_payload_flags_synthetic_origin(sample_id: str) -> None:
    """Confirm every bundled demo dataset explicitly flags itself as synthetic."""
    panel = build_default_panel_mesh()
    payload = build_sample_result_payload(sample_id, panel, {})
    assert payload["synthetic"] is True
    assert "not solver output" in payload["message"]
