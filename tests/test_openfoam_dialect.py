"""Tests for ESI OpenFOAM v2412 dialect naming and solver verification status."""
from __future__ import annotations

from pathlib import Path
import re

import trimesh

from rocketcfd.geometry import to_panel_mesh
from rocketcfd.gui.studio_compute import build_condition_payload
from rocketcfd.openfoam import case_builder, runner, settings


def test_mesh_commands_use_esi_surface_feature_extract() -> None:
    """Confirm meshing uses ESI surfaceFeatureExtract rather than Foundation utility names."""
    assert runner.mesh_commands() == ["blockMesh", "surfaceFeatureExtract", "snappyHexMesh -overwrite"]


def test_write_mesh_case_writes_surface_feature_extract_dict(tmp_path: Path) -> None:
    """Write system/surfaceFeatureExtractDict with extractFromSurface for body.stl."""
    sphere = trimesh.creation.icosphere(radius=0.3, subdivisions=2)
    mesh_dir = tmp_path / "mesh_esi"
    case_builder.write_mesh_case(mesh_dir, to_panel_mesh(sphere), settings.MeshSettings())

    extract_path = mesh_dir / "system" / "surfaceFeatureExtractDict"
    legacy_path = mesh_dir / "system" / "surfaceFeaturesDict"
    assert extract_path.is_file()
    assert not legacy_path.exists()
    content = extract_path.read_text(encoding="utf-8")
    assert "extractionMethod    extractFromSurface;" in content
    assert "body.stl" in content


def test_openfoam_package_has_no_foundation_surface_features_name() -> None:
    """Ensure no Python file under openfoam/ references Foundation surfaceFeatures."""
    openfoam_dir = Path(runner.__file__).resolve().parent
    pattern = re.compile(r"\bsurfaceFeatures\b")
    for py_file in openfoam_dir.glob("*.py"):
        assert pattern.search(py_file.read_text(encoding="utf-8")) is None, f"Found surfaceFeatures in {py_file}"


def test_condition_payload_reports_solver_verified_flag() -> None:
    """Expose solverVerified boolean matching VERIFIED_SOLVERS membership."""
    subsonic = build_condition_payload({"altitude_m": 0.0, "velocity_mps": 80.0})
    assert subsonic["ok"] is True
    assert subsonic["condition"]["solver"] == "simpleFoam"
    assert subsonic["condition"]["solverVerified"] == ("simpleFoam" in settings.VERIFIED_SOLVERS)

    supersonic = build_condition_payload({"altitude_m": 0.0, "velocity_mps": 680.0})
    assert supersonic["ok"] is True
    assert supersonic["condition"]["solverVerified"] == (supersonic["condition"]["solver"] in settings.VERIFIED_SOLVERS)


def test_verified_solvers_match_ci_matrix() -> None:
    """Keep settings.VERIFIED_SOLVERS synchronized with .github/workflows/ci.yml openfoam-e2e matrix."""
    ci_path = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "ci.yml"
    ci_text = ci_path.read_text(encoding="utf-8")
    match = re.search(r"solver:\s*\[([^\]]+)\]", ci_text)
    assert match is not None
    ci_solvers = {item.strip() for item in match.group(1).split(",") if item.strip()}
    assert ci_solvers == settings.VERIFIED_SOLVERS
