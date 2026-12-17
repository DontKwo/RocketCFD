"""Tests for bundled real OpenFOAM fixture datasets and 3D Cp mapping."""
from __future__ import annotations

import pytest

from rocketcfd.gui.openfoam_results import RESULT_HEADERS
from rocketcfd.gui.sample_results import build_sample_result_payload, list_sample_datasets
from rocketcfd.gui.studio_compute import build_default_panel_mesh
from rocketcfd.solver_selection import select_solver


def test_sample_datasets_align_with_select_solver() -> None:
    """Verify all 3 sample fixtures expose mesh cell count, iterations, and solver."""
    samples = list_sample_datasets()
    assert len(samples) == 3
    by_id = {item["id"]: item for item in samples}
    assert set(by_id.keys()) == {"subsonic_simplefoam", "transonic_rhopimple", "supersonic_rhocentral"}

    for item in samples:
        expected = select_solver(float(item["mach"]))
        assert item["solver"] == expected.application
        assert item["regime"] == expected.regime
        assert int(item["meshCells"]) > 1000
        assert int(item["iterations"]) > 10


def test_build_sample_result_payloads_complete() -> None:
    """Verify each real OpenFOAM fixture builds 18-column rows, residuals plot, Cp range, and analytical table."""
    panel = build_default_panel_mesh()
    for sample_id in ("subsonic_simplefoam", "transonic_rhopimple", "supersonic_rhocentral"):
        res = build_sample_result_payload(sample_id, panel, {})
        assert res["ok"] is True
        assert res["synthetic"] is False
        assert int(res["meshCells"]) > 1000
        assert int(res["iterations"]) > 10
        assert str(res["residualsPlot"]).startswith("data:image/png;base64,")
        assert len(res["logs"]) >= 3

        rows = res["rows"]
        assert len(rows) >= 1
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

    missing = build_sample_result_payload("unknown_sample", panel, {})
    assert missing["ok"] is False
