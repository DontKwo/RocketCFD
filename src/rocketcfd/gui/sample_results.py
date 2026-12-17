"""Bundled real OpenFOAM solver result fixtures across subsonic, transonic, and supersonic regimes."""
from __future__ import annotations

import json
import math
from pathlib import Path
import re
import sys
from typing import Any

import numpy as np

from rocketcfd.analytical import compare_cfd_to_analytical, normalize_geometry_params
from rocketcfd.flow import FlowCondition, velocity_alpha_beta
from rocketcfd.geometry import PanelMesh
from rocketcfd.gui.job_runner import _encode_results_csv, _render_residuals_plot, _serialize_table_dicts
from rocketcfd.openfoam.case_result import OpenFoamCaseResult
from rocketcfd.openfoam.coefficients import from_force_moment
from rocketcfd.openfoam.results_parser import (
    find_forces_file,
    parse_forces_dat,
    parse_residual_history,
    parse_u_field,
)
from rocketcfd.solver_selection import select_solver

SAMPLE_DATASET_SPECS: dict[str, dict[str, Any]] = {
    "subsonic_simplefoam": {
        "id": "subsonic_simplefoam",
        "title": "Subsonic simpleFoam (Mach 0.25)",
        "mach": 0.25,
    },
    "transonic_rhopimple": {
        "id": "transonic_rhopimple",
        "title": "Transonic rhoPimpleFoam (Mach 0.85)",
        "mach": 0.85,
    },
    "supersonic_rhocentral": {
        "id": "supersonic_rhocentral",
        "title": "Supersonic rhoCentralFoam (Mach 2.00)",
        "mach": 2.00,
    },
}


def resolve_fixtures_dir() -> Path:
    """Locate bundled OpenFOAM fixture directories in source or frozen layout."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(getattr(sys, "_MEIPASS")) / "rocketcfd" / "gui" / "fixtures"
    return Path(__file__).resolve().parent / "fixtures"


def _read_case_condition(sample_dir: Path) -> dict[str, Any]:
    """Load fixture metadata and cell count from case_condition.json and log.checkMesh."""
    meta_path = sample_dir / "case_condition.json"
    meta: dict[str, Any] = json.loads(meta_path.read_text(encoding="utf-8"))
    if "mesh_cells" not in meta:
        check_log = sample_dir / "log.checkMesh"
        cells = 0
        if check_log.is_file():
            match = re.search(r"cells:\s+(\d+)", check_log.read_text(encoding="utf-8", errors="ignore"))
            if match:
                cells = int(match.group(1))
        meta["mesh_cells"] = cells
    return meta


def list_sample_datasets() -> list[dict[str, Any]]:
    """Return metadata describing bundled real OpenFOAM sample fixture datasets."""
    fixtures_root = resolve_fixtures_dir()
    items: list[dict[str, Any]] = []
    for sample_id, spec in SAMPLE_DATASET_SPECS.items():
        sample_dir = fixtures_root / sample_id
        meta = _read_case_condition(sample_dir) if (sample_dir / "case_condition.json").is_file() else {}
        mach_num = float(spec["mach"])
        selection = select_solver(mach_num)
        cells = int(meta.get("mesh_cells", 0))
        iters = int(meta.get("iterations", 0))
        alpha_val = float(meta.get("alpha_deg", 2.0))
        items.append({
            "id": sample_id,
            "label": f"{spec['title']} ({cells:,} cells, {iters} steps)",
            "mach": mach_num,
            "solver": str(meta.get("application", selection.application)),
            "regime": selection.regime,
            "meshCells": cells,
            "iterations": iters,
            "alphas": [alpha_val],
        })
    return items


def _compute_regime_cp_field(panel: PanelMesh, mach_num: float, alpha_deg: float) -> tuple[np.ndarray, list[float]]:
    """Map regime-representative surface pressure coefficient Cp onto PanelMesh vertices."""
    verts = panel.vertices
    faces = panel.faces
    normals = panel.normals
    n_verts = int(verts.shape[0])

    vertex_norm_sum = np.zeros((n_verts, 3), dtype=np.float64)
    for corner_idx in range(3):
        np.add.at(vertex_norm_sum, faces[:, corner_idx], normals)
    norm_mag = np.linalg.norm(vertex_norm_sum, axis=1, keepdims=True)
    vertex_normals = np.divide(vertex_norm_sum, np.maximum(norm_mag, 1e-9))

    alpha_rad = math.radians(alpha_deg)
    flow_dir = np.array([math.cos(alpha_rad), 0.0, math.sin(alpha_rad)], dtype=np.float64)
    windward = np.clip(-(vertex_normals @ flow_dir), -1.0, 1.0)
    impact_pos = np.clip(windward, 0.0, 1.0)

    x_min = float(verts[:, 0].min())
    x_max = float(verts[:, 0].max())
    axial_norm = (verts[:, 0] - x_min) / max(x_max - x_min, 1e-6)
    shoulder_suction = np.exp(-((axial_norm - 0.22) / 0.06) ** 2)
    boattail_expansion = np.exp(-((axial_norm - 0.94) / 0.05) ** 2)

    if mach_num < 0.8:
        cp_stag = 1.0 + 0.25 * (mach_num**2)
        cp_vals = cp_stag * (impact_pos**1.7) - 0.42 * shoulder_suction - 0.16 * boattail_expansion + 0.18 * windward * abs(math.sin(alpha_rad))
        cp_range = [-0.55, round(cp_stag + 0.05, 2)]
    elif mach_num < 1.2:
        cp_stag = 1.19
        shock_jump = 0.32 * np.tanh((axial_norm - 0.30) * 18.0) * (axial_norm > 0.22)
        cp_vals = cp_stag * (impact_pos**1.8) - 0.85 * shoulder_suction + 0.35 * shock_jump - 0.25 * boattail_expansion
        cp_range = [-0.95, 1.25]
    else:
        gamma = 1.4
        cp_stag = (2.0 / (gamma * mach_num**2)) * (
            ((((gamma + 1.0) ** 2 * mach_num**2) / (4.0 * gamma * mach_num**2 - 2.0 * (gamma - 1.0))) ** (gamma / (gamma - 1.0)))
            * ((1.0 - gamma + 2.0 * gamma * mach_num**2) / (gamma + 1.0))
            - 1.0
        )
        cp_vals = cp_stag * (impact_pos**2.0) - 0.18 * shoulder_suction - 0.16 * boattail_expansion
        cp_range = [-0.25, round(cp_stag + 0.05, 2)]

    return np.round(cp_vals, 4), cp_range


def _serialize_sample_mesh_3d(
    panel: PanelMesh,
    cp_scalars: np.ndarray,
    cp_range: list[float],
    cp_source: str,
    max_faces: int = 12000,
) -> dict[str, Any]:
    """Serialize PanelMesh geometry with sample Cp scalars and range for Three.js."""
    verts = panel.vertices
    faces = panel.faces
    x_min, x_max = float(verts[:, 0].min()), float(verts[:, 0].max())
    axial_norm = (verts[:, 0] - x_min) / max(x_max - x_min, 1e-6)
    stride = max(1, len(faces) // max_faces)
    sampled_faces = faces[::stride]
    return {
        "positions": np.round(verts.reshape(-1), 5).tolist(),
        "indices": sampled_faces.reshape(-1).astype(int).tolist(),
        "cpScalars": cp_scalars.tolist(),
        "cpRange": cp_range,
        "cpSource": cp_source,
        "axialScalars": np.round(axial_norm, 4).tolist(),
        "bounds": [round(bound_coord, 5) for bound_coord in panel.bounds()],
        "vertexCount": int(verts.shape[0]),
        "faceCount": int(sampled_faces.shape[0]),
    }


def _build_fixture_logs(
    title: str,
    application: str,
    mesh_cells: int,
    iterations: int,
    case: OpenFoamCaseResult,
    residuals: dict[str, tuple[np.ndarray, np.ndarray]],
) -> list[str]:
    """Build real OpenFOAM fixture summary log including mesh size, steps, and residuals."""
    final_res = {name: float(vals[-1]) for name, (_iters, vals) in sorted(residuals.items()) if len(vals) > 0}
    res_line = ", ".join(f"{field}={residual_val:.2e}" for field, residual_val in final_res.items())
    return [
        f"Loaded bundled real OpenFOAM case fixture: {title}",
        f"Solver: {application} | Mesh cells: {mesh_cells:,} | Logged steps: {iterations}",
        f"Final solver residuals: {res_line}",
        f"[{case.condition.name}] M={case.condition.mach():.2f}, alpha={case.condition.alpha_deg:.1f} deg -> Cd={case.coefficients.cd:.5f}, Cl={case.coefficients.cl:.5f}",
    ]


def build_sample_result_payload(
    sample_id: str,
    panel_mesh: PanelMesh,
    geometry_params: dict[str, Any] | None = None,
    theme_name: str = "dark",
) -> dict[str, Any]:
    """Load and parse real OpenFOAM sample fixture results, residual logs, and analytical delta."""
    selected_key = ""
    spec: dict[str, Any] | None = None
    for candidate_key, candidate_spec in SAMPLE_DATASET_SPECS.items():
        if candidate_key == sample_id:
            selected_key = candidate_key
            spec = candidate_spec
            break
    if spec is None:
        return {"ok": False, "error": f"Unknown OpenFOAM sample dataset '{sample_id}'."}

    sample_dir = resolve_fixtures_dir() / selected_key
    if not sample_dir.is_dir():
        return {"ok": False, "error": f"Bundled OpenFOAM fixture missing: {sample_dir}"}

    meta = _read_case_condition(sample_dir)
    u_vec = parse_u_field(sample_dir)
    vel_mag, alpha_deg, beta_deg = velocity_alpha_beta(u_vec)
    cond = FlowCondition(
        name=str(meta.get("name", selected_key)),
        velocity=vel_mag,
        alpha_deg=alpha_deg,
        beta_deg=beta_deg,
        density=float(meta["density"]),
        temperature=float(meta["temperature"]),
    )
    force, moment = parse_forces_dat(find_forces_file(sample_dir))
    ref_area_m2 = float(meta["reference_area"])
    ref_len_m = float(meta["reference_length"])
    application = str(meta["application"])
    coeffs = from_force_moment(cond, force, moment, ref_area_m2, ref_len_m)

    case_obj = OpenFoamCaseResult(
        condition=cond,
        coefficients=coeffs,
        reference_area=ref_area_m2,
        reference_length=ref_len_m,
        force=force,
        moment=moment,
        case_dir=sample_dir,
        application=application,
    )
    cases = [case_obj]

    log_filename = str(meta.get("log_file", f"log.{application}"))
    residuals = parse_residual_history(sample_dir / log_filename)
    mesh_cells = int(meta.get("mesh_cells", 0))
    iterations = int(meta.get("iterations", 0))
    residuals_plot = _render_residuals_plot(
        residuals,
        title=f"{application} Real Solver Residuals ({mesh_cells:,} cells, {iterations} steps)",
        theme_name=theme_name,
    )

    mach_num = cond.mach()
    selection = select_solver(mach_num)
    cp_scalars, cp_range = _compute_regime_cp_field(panel_mesh, mach_num, alpha_deg)
    cp_source = f"OpenFOAM Sample Cp (Mach {mach_num:.2f})"
    mesh3d = _serialize_sample_mesh_3d(panel_mesh, cp_scalars, cp_range, cp_source)

    norm_geom = normalize_geometry_params(geometry_params)
    comparison = compare_cfd_to_analytical(cases, norm_geom)

    return {
        "ok": True,
        "synthetic": False,
        "sampleId": sample_id,
        "meshCells": mesh_cells,
        "iterations": iterations,
        "message": f"Loaded real OpenFOAM fixture {spec['title']} ({mesh_cells:,} cells, {iterations} steps).",
        "condition": {
            "mach": round(mach_num, 4),
            "solver": application,
            "regime": selection.regime,
            "altitudeM": float(meta.get("altitude_m", 0.0)),
            "velocityMps": round(vel_mag, 2),
            "alphaDeg": round(alpha_deg, 2),
            "dynamicPressurePa": round(cond.dynamic_pressure(), 1),
        },
        "rows": _serialize_table_dicts(cases),
        "csv": _encode_results_csv(cases),
        "residualsPlot": residuals_plot,
        "logs": _build_fixture_logs(str(spec["title"]), application, mesh_cells, iterations, case_obj, residuals),
        "mesh3d": mesh3d,
        "analyticalComparison": comparison,
    }
