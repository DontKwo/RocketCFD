"""Container end-to-end proof running generated cases inside ESI OpenFOAM v2412."""
from __future__ import annotations

from pathlib import Path
import json
import math
import os
import shutil
import subprocess
import sys

import numpy as np
import pytest

from rocketcfd.analytical import evaluate_analytical_envelope, normalize_geometry_params
from rocketcfd.atmosphere import us_standard_atmosphere
from rocketcfd.flow import FlowCondition
from rocketcfd.gui.job_runner import DockerExecutionBackend, DockerSettings
from rocketcfd.gui.studio_compute import _assemble_panel_mesh
from rocketcfd.openfoam.case_result import run_openfoam_sweep
from rocketcfd.openfoam.export_bundle import write_export_bundle
from rocketcfd.openfoam.results_parser import find_forces_file, parse_force_components, parse_residual_history
from rocketcfd.openfoam.settings import MESH_PRESET_NAMES, SolverSettings, mesh_settings_for_preset
from rocketcfd.solver_selection import select_solver

pytestmark = pytest.mark.skipif(
    os.environ.get("ROCKETCFD_E2E_DOCKER") != "1",
    reason="Set ROCKETCFD_E2E_DOCKER=1 with Docker running to execute OpenFOAM container E2E proof.",
)

_SOLVER_MATRIX: dict[str, tuple[float, int, float]] = {
    "simpleFoam": (100.0, 200, 5.0),
    "rhoSimpleFoam": (200.0, 200, 5.0),
    "rhoPimpleFoam": (320.0, 50, 0.05),
    "rhoCentralFoam": (680.0, 50, 0.05),
}


def _collect_e2e_artifacts(case_dir: Path, artifacts_dir: Path) -> None:
    """Copy solver logs, polyMesh boundary summary, and force.dat lines for inspection."""
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    for log_file in sorted(case_dir.glob("log.*")):
        shutil.copy2(log_file, artifacts_dir / log_file.name)
    boundary_file = case_dir / "constant" / "polyMesh" / "boundary"
    if boundary_file.is_file():
        shutil.copy2(boundary_file, artifacts_dir / "polyMesh_boundary")
    for rel in ("0/p", "0/U", "system/fvSchemes", "system/fvSolution"):
        src_file = case_dir / rel
        if src_file.is_file():
            shutil.copy2(src_file, artifacts_dir / src_file.name)
    try:
        forces_path = find_forces_file(case_dir)
    except FileNotFoundError:
        return
    force_lines = forces_path.read_text(encoding="utf-8", errors="ignore").splitlines()[:12]
    (artifacts_dir / "force.dat").write_text("\n".join(force_lines) + "\n", encoding="utf-8")


def _run_failure_diagnostic(case_root: Path, execution: DockerExecutionBackend, artifacts_dir: Path) -> None:
    """Isolate why run_dir checkMesh differs from mesh_dir checkMesh inside Docker."""
    run_dirs = sorted(case_root.glob("run_*"))
    mesh_dir = case_root / "mesh"
    if not run_dirs or not mesh_dir.is_dir():
        return
    run_dir = run_dirs[0]
    probe_script = (
        f"source {execution.settings.openfoam_bashrc} && "
        "{ "
        "echo '=== ls /mesh /case ==='; ls -la /mesh /case /case/0 /case/constant /case/system; "
        "echo '=== ls -laR /mesh/0 ==='; ls -laR /mesh/0 2>&1 || true; "
        "echo '=== sha256sum ==='; sha256sum /mesh/constant/polyMesh/* /case/constant/polyMesh/*; "
        "echo '=== checkMesh /mesh ==='; (cd /mesh && checkMesh -allGeometry -allTopology | head -n 55); "
        "echo '=== checkMesh /case ==='; (cd /case && checkMesh | head -n 55); "
        "echo '=== cp -a /mesh + simpleFoam ==='; "
        "rm -rf /tmp/probe && cp -a /mesh /tmp/probe && cp -a /case/0 /tmp/probe/0 && "
        "cp -a /case/constant/transportProperties /case/constant/turbulenceProperties /tmp/probe/constant/ && "
        "cp -a /case/system/controlDict /case/system/fvSchemes /case/system/fvSolution /tmp/probe/system/ && "
        "cd /tmp/probe && checkMesh | tail -n 30 && "
        "foamDictionary system/controlDict -entry endTime -set 3 && "
        "(simpleFoam 2>&1 | tail -n 40); "
        "} > /case/log.diag_full 2>&1 || true"
    )
    cmd = [
        "docker", "run", "--rm",
        "-v", f"{mesh_dir.resolve()}:/mesh",
        "-v", f"{run_dir.resolve()}:/case",
        execution.settings.image,
        "bash", "-lc", probe_script,
    ]
    diag = subprocess.run(cmd, capture_output=True, text=True, timeout=180, check=False)
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    parts = [f"returncode={diag.returncode}\n{diag.stdout}\n{diag.stderr}"]
    diag_full = run_dir / "log.diag_full"
    if diag_full.is_file():
        parts.append(diag_full.read_text(encoding="utf-8", errors="ignore"))
    (artifacts_dir / "diagnostic.log").write_text("\n".join(parts), encoding="utf-8")


def test_openfoam_v2412_docker_e2e(tmp_path: Path) -> None:
    """Generate a default rocket case, mesh and solve in OpenFOAM v2412 Docker, and verify forces."""
    solver_name = os.environ.get("ROCKETCFD_E2E_SOLVER", "simpleFoam").strip() or "simpleFoam"
    if solver_name not in _SOLVER_MATRIX:
        raise ValueError(f"Unsupported E2E solver '{solver_name}'.")
    velocity_mps, max_iters, flow_through = _SOLVER_MATRIX[solver_name]

    panel, _report, _geom_params = _assemble_panel_mesh({})
    norm_geom = normalize_geometry_params({})
    atmo = us_standard_atmosphere(0.0)
    condition = FlowCondition(
        name=f"e2e_{solver_name}",
        velocity=velocity_mps,
        alpha_deg=0.0,
        beta_deg=0.0,
        density=atmo.density,
        temperature=atmo.temperature,
    )
    selected = select_solver(condition.mach())
    assert selected.application == solver_name

    mesh_cfg = mesh_settings_for_preset(MESH_PRESET_NAMES[0])
    solver_cfg = SolverSettings(
        n_processors=1,
        max_iterations=max_iters,
        flow_through_times=flow_through,
    )
    case_root = tmp_path / "e2e_cases"
    execution = DockerExecutionBackend(DockerSettings(case_root=case_root))
    logs: list[str] = []
    artifacts_dir = Path(__file__).resolve().parents[1] / "e2e-artifacts" / solver_name
    case_res = None

    try:
        results = run_openfoam_sweep(
            panel_mesh=panel,
            conditions=[condition],
            moment_ref=np.zeros(3),
            ground_plane=None,
            mesh_settings=mesh_cfg,
            solver_settings=solver_cfg,
            execution=execution,
            reference_area=None,
            reference_length=None,
            on_log=logs.append,
            on_progress=lambda _d, _t: None,
            model_name="rocket",
        )
        assert len(results) == 1
        case_res = results[0]
        cd = float(case_res.coefficients.cd)
        assert math.isfinite(cd)
        assert 0.05 < cd < 3.0, f"Unexpected cd={cd}, force={case_res.force.tolist()}"

        forces_path = find_forces_file(case_res.case_dir)
        total_f, press_f, visc_f = parse_force_components(forces_path)
        assert np.allclose(total_f, press_f + visc_f, rtol=1e-6, atol=1e-9)
    except Exception:
        _run_failure_diagnostic(case_root, execution, artifacts_dir)
        raise
    finally:
        artifacts_dir.mkdir(parents=True, exist_ok=True)
        (artifacts_dir / "runner_output.log").write_text("\n".join(logs) + "\n", encoding="utf-8")
        mesh_dir = case_root / "mesh"
        if mesh_dir.is_dir():
            _collect_e2e_artifacts(mesh_dir, artifacts_dir / "mesh")
        if case_res is not None:
            _collect_e2e_artifacts(case_res.case_dir, artifacts_dir)
        else:
            for run_dir in sorted(case_root.glob("run_*")):
                _collect_e2e_artifacts(run_dir, artifacts_dir)

    cell_count = None
    final_residuals: dict[str, float] = {}
    log_sources = list(sorted((case_root / "mesh").glob("log.*"))) + list(sorted(case_res.case_dir.glob("log.*")))
    for log_file in log_sources:
        text = log_file.read_text(encoding="utf-8", errors="ignore")
        assert "FOAM FATAL" not in text, f"FOAM FATAL found in {log_file.name}"
        if log_file.name == f"log.{solver_name}":
            hist = parse_residual_history(log_file)
            final_residuals = {field: float(vals[-1]) for field, (_t, vals) in sorted(hist.items()) if len(vals) > 0}
        if log_file.name == "log.checkMesh":
            for line in text.splitlines():
                if "cells:" in line:
                    tokens = line.strip().split()
                    if len(tokens) >= 2 and tokens[1].isdigit():
                        cell_count = int(tokens[1])

    analytical = evaluate_analytical_envelope(norm_geom, condition)
    summary = {
        "solver": solver_name,
        "mach": round(condition.mach(), 4),
        "cell_count": cell_count,
        "cd": round(cd, 5),
        "analytical_cd": round(float(analytical["cd"]), 5),
        "residuals": final_residuals,
    }
    sys.stdout.write(f"E2E_RESULT {json.dumps(summary)}\n")
    sys.stdout.flush()

    export_root = tmp_path / "export_root"
    bundle = write_export_bundle(panel, condition, mesh_cfg, solver_cfg, export_root, f"allrun_{solver_name}")
    allrun_cmd = [
        "docker",
        "run",
        "--rm",
        "-e",
        "OMPI_ALLOW_RUN_AS_ROOT=1",
        "-e",
        "OMPI_ALLOW_RUN_AS_ROOT_CONFIRM=1",
        "-v",
        f"{bundle.case_dir.resolve()}:/case",
        execution.settings.image,
        "bash",
        "-lc",
        f"source {execution.settings.openfoam_bashrc} && cd /case && ./Allrun",
    ]
    completed = subprocess.run(allrun_cmd, capture_output=True, text=True, timeout=900, check=False)
    assert completed.returncode == 0, completed.stdout + "\n" + completed.stderr
    solver_log = bundle.case_dir / f"log.{solver_name}"
    assert solver_log.is_file()
    assert "FOAM FATAL" not in solver_log.read_text(encoding="utf-8", errors="ignore")
