"""Tests for ESI OpenFOAM v2412 and OpenFOAM Foundation v12 dialect support."""
from __future__ import annotations

from pathlib import Path
import re

import trimesh

from rocketcfd.geometry import to_panel_mesh
from rocketcfd.gui.studio_compute import build_condition_payload
from rocketcfd.openfoam import case_builder, runner, settings


def test_mesh_commands_respect_selected_dialect() -> None:
    """Confirm meshing uses surfaceFeatureExtract for ESI and surfaceFeatures for Foundation."""
    assert runner.mesh_commands(settings.DIALECT_ESI) == [
        "blockMesh",
        "surfaceFeatureExtract",
        "snappyHexMesh -overwrite",
    ]
    assert runner.mesh_commands(settings.DIALECT_FOUNDATION) == [
        "blockMesh",
        "surfaceFeatures",
        "snappyHexMesh -overwrite",
    ]


def test_write_mesh_case_respects_esi_and_foundation_dialects(tmp_path: Path) -> None:
    """Write ESI triSurface/surfaceFeatureExtractDict vs Foundation geometry/surfaceFeaturesDict."""
    sphere = trimesh.creation.icosphere(radius=0.3, subdivisions=2)
    panel = to_panel_mesh(sphere)

    esi_dir = tmp_path / "mesh_esi"
    case_builder.write_mesh_case(esi_dir, panel, settings.MeshSettings(), dialect=settings.DIALECT_ESI)
    assert (esi_dir / "constant" / "triSurface" / "body.stl").is_file()
    extract_path = esi_dir / "system" / "surfaceFeatureExtractDict"
    assert extract_path.is_file()
    assert not (esi_dir / "system" / "surfaceFeaturesDict").exists()
    content = extract_path.read_text(encoding="utf-8")
    assert "extractionMethod    extractFromSurface;" in content
    assert "body.stl" in content

    found_dir = tmp_path / "mesh_foundation"
    case_builder.write_mesh_case(found_dir, panel, settings.MeshSettings(), dialect=settings.DIALECT_FOUNDATION)
    assert (found_dir / "constant" / "geometry" / "body.stl").is_file()
    feat_path = found_dir / "system" / "surfaceFeaturesDict"
    assert feat_path.is_file()
    assert 'surfaces ("body.stl");' in feat_path.read_text(encoding="utf-8")


def test_foundation_solve_commands_use_foam_run() -> None:
    """Use foamRun for OpenFOAM Foundation v12 solver execution."""
    cfg_esi = settings.SolverSettings(n_processors=1, dialect=settings.DIALECT_ESI)
    cfg_found = settings.SolverSettings(n_processors=1, dialect=settings.DIALECT_FOUNDATION)
    assert runner.solve_commands("simpleFoam", cfg_esi) == ["simpleFoam | tee log.simpleFoam"]
    assert runner.solve_commands("simpleFoam", cfg_found) == ["foamRun | tee log.simpleFoam"]
    assert settings.foundation_solver_module("simpleFoam") == "incompressibleFluid"
    assert settings.foundation_solver_module("rhoSimpleFoam") == "fluid"
    assert settings.foundation_solver_module("rhoCentralFoam") == "shockFluid"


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
