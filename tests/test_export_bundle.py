"""Tests for standalone runnable case bundle export, zip modes, and download guard."""
from __future__ import annotations

import os
from pathlib import Path
import threading
import urllib.error
import urllib.request
import zipfile

import pytest
import trimesh

from rocketcfd.flow import FlowCondition
from rocketcfd.geometry import to_panel_mesh
from rocketcfd.gui.studio_compute import export_openfoam_case_payload
from rocketcfd.gui.web_app import start_server
from rocketcfd.openfoam.export_bundle import sanitize_export_name, write_export_bundle
from rocketcfd.openfoam.settings import DIALECT_FOUNDATION, MeshSettings, SolverSettings
from rocketcfd.paths import user_data_dir
from rocketcfd.reproducibility import verify_manifest


@pytest.mark.parametrize(
    ("velocity", "expected_solver", "expect_thermo"),
    [
        (80.0, "simpleFoam", False),
        (680.0, "rhoCentralFoam", True),
    ],
)
def test_export_bundle_layout_permissions_and_unicode_dest(
    tmp_path: Path, velocity: float, expected_solver: str, expect_thermo: bool
) -> None:
    """Write complete 0.orig/constant/system/Allrun bundle and zip with 0755 script mode."""
    cone = trimesh.creation.cone(radius=0.1, height=1.2)
    panel = to_panel_mesh(cone)
    cond = FlowCondition(name="exp", velocity=velocity, alpha_deg=2.0)
    dest_root = tmp_path / "dk test \u00f1 \u65e5\u672c"
    bundle = write_export_bundle(panel, cond, MeshSettings(), SolverSettings(), dest_root, "a/b c")

    assert bundle.solver == expected_solver
    assert bundle.case_dir.name == "a_b_c"
    assert sanitize_export_name("a/b c") == "a_b_c"
    assert (bundle.case_dir / "Allrun").is_file()
    assert (bundle.case_dir / "Allclean").is_file()
    assert (bundle.case_dir / "case.foam").is_file()
    assert (bundle.case_dir / "README.txt").is_file()
    assert verify_manifest(bundle.case_dir / "rocketcfd_manifest.json") is True
    assert (bundle.case_dir / "0.orig" / "U").is_file()
    assert (bundle.case_dir / "constant" / "triSurface" / "body.stl").is_file()
    assert (bundle.case_dir / "system" / "surfaceFeatureExtractDict").is_file()
    assert (bundle.case_dir / "constant" / "thermophysicalProperties").is_file() is expect_thermo

    allrun_bytes = (bundle.case_dir / "Allrun").read_bytes()
    assert allrun_bytes.startswith(b"#!/bin/sh\n")
    assert b"\r" not in allrun_bytes
    assert b"surfaceFeatureExtract" in allrun_bytes
    assert b"0/polyMesh" in allrun_bytes
    assert f"application     {expected_solver};" in (bundle.case_dir / "system" / "controlDict").read_text()

    with zipfile.ZipFile(bundle.zip_path, "r") as zf:
        allrun_info = zf.getinfo("a_b_c/Allrun")
        assert ((allrun_info.external_attr >> 16) & 0o777) == 0o755


def test_export_download_route_and_data_dir_isolation(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Serve valid exported zip over HTTP while blocking path traversal and honoring data dir."""
    custom_data = tmp_path / "isolated_home"
    monkeypatch.setenv("ROCKETCFD_DATA_DIR", str(custom_data))
    assert user_data_dir() == custom_data

    res = export_openfoam_case_payload({"altitude_m": 100.0, "velocity_mps": 90.0})
    assert res["ok"] is True
    assert str(res["caseDir"]).startswith(str(custom_data))

    server, port = start_server(0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    try:
        for bad_path in ("/api/exports/..%2f..%2fsecret.zip", "/api/exports/x.txt"):
            with pytest.raises(urllib.error.HTTPError) as exc_info:
                urllib.request.urlopen(f"{base}{bad_path}", timeout=5)
            assert exc_info.value.code == 404

        with urllib.request.urlopen(f"{base}{res['downloadUrl']}", timeout=5) as resp:
            assert resp.status == 200
            zip_out = tmp_path / "downloaded.zip"
            zip_out.write_bytes(resp.read())
            with zipfile.ZipFile(zip_out, "r") as zf:
                assert any(name.endswith("/Allrun") for name in zf.namelist())
    finally:
        server.shutdown()
        server.server_close()
    assert os.environ.get("ROCKETCFD_DATA_DIR") == str(custom_data)

    monkeypatch.delenv("ROCKETCFD_DATA_DIR", raising=False)
    assert user_data_dir() == Path.home() / "RocketCFD"
