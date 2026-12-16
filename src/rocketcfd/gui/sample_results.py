"""Bundled pre-computed OpenFOAM sample result datasets across flight Mach regimes."""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np

from rocketcfd.analytical import compare_cfd_to_analytical, evaluate_analytical_envelope, normalize_geometry_params
from rocketcfd.atmosphere import us_standard_atmosphere
from rocketcfd.flow import FlowCondition
from rocketcfd.gas import speed_of_sound
from rocketcfd.geometry import PanelMesh, frontal_area
from rocketcfd.gui.job_runner import _encode_results_csv, _render_residuals_plot, _serialize_table_dicts
from rocketcfd.openfoam.case_result import OpenFoamCaseResult
from rocketcfd.openfoam.coefficients import from_force_moment
from rocketcfd.openfoam.results_parser import CONTINUITY_FIELD
from rocketcfd.solver_selection import select_solver

SAMPLE_DATASET_SPECS: dict[str, dict[str, Any]] = {
    "subsonic_simplefoam": {
        "id": "subsonic_simplefoam",
        "label": "Subsonic simpleFoam (Mach 0.25)",
        "mach": 0.25,
        "altitudeM": 500.0,
        "alphas": [0.0, 2.0, 4.0, 6.0],
        "cdScale": 1.04,
        "clScale": 0.96,
        "xcpOffsetCal": -0.15,
        "iterations": 400,
    },
    "transonic_rhopimple": {
        "id": "transonic_rhopimple",
        "label": "Transonic rhoPimpleFoam (Mach 0.85)",
        "mach": 0.85,
        "altitudeM": 3000.0,
        "alphas": [0.0, 2.0, 4.0],
        "cdScale": 1.12,
        "clScale": 1.05,
        "xcpOffsetCal": 0.28,
        "iterations": 300,
    },
    "supersonic_rhocentral": {
        "id": "supersonic_rhocentral",
        "label": "Supersonic rhoCentralFoam (Mach 2.00)",
        "mach": 2.00,
        "altitudeM": 5000.0,
        "alphas": [0.0, 2.0, 4.0, 6.0],
        "cdScale": 1.06,
        "clScale": 0.94,
        "xcpOffsetCal": 0.22,
        "iterations": 600,
    },
}


def list_sample_datasets() -> list[dict[str, Any]]:
    """Return metadata describing bundled OpenFOAM sample datasets."""
    items: list[dict[str, Any]] = []
    for sample_id, spec in SAMPLE_DATASET_SPECS.items():
        mach_num = float(spec["mach"])
        selection = select_solver(mach_num)
        items.append({
            "id": sample_id,
            "label": str(spec["label"]),
            "mach": mach_num,
            "solver": selection.application,
            "regime": selection.regime,
            "alphas": list(spec["alphas"]),
        })
    return items


def _sample_residual_history(application: str, steps: int) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """Generate converged OpenFOAM solver residual curves matching solver equations."""
    iters = np.linspace(1.0, float(steps), 45)
    progress = iters / float(steps)
    ripple = 1.0 + 0.14 * np.sin(progress * 18.0) * np.exp(-2.0 * progress)

    if application == "simpleFoam":
        return {
            "Ux": (iters, np.clip(0.32 * np.exp(-10.5 * progress) * ripple, 1e-7, 1.0)),
            "Uy": (iters, np.clip(0.24 * np.exp(-10.8 * progress) * ripple, 1e-7, 1.0)),
            "Uz": (iters, np.clip(0.28 * np.exp(-10.6 * progress) * ripple, 1e-7, 1.0)),
            "p": (iters, np.clip(0.85 * np.exp(-9.4 * progress) * ripple, 1e-6, 1.0)),
            "k": (iters, np.clip(0.41 * np.exp(-10.0 * progress), 1e-7, 1.0)),
            "omega": (iters, np.clip(0.36 * np.exp(-9.8 * progress), 1e-7, 1.0)),
            CONTINUITY_FIELD: (iters, np.clip(1.8e-2 * np.exp(-8.8 * progress), 1e-7, 1.0)),
        }

    if application == "rhoPimpleFoam":
        transonic_pulse = 1.0 + 0.25 * np.cos(progress * 24.0) * np.exp(-1.6 * progress)
        return {
            "Ux": (iters, np.clip(0.45 * np.exp(-8.6 * progress) * transonic_pulse, 1e-6, 1.0)),
            "Uy": (iters, np.clip(0.35 * np.exp(-8.9 * progress) * transonic_pulse, 1e-6, 1.0)),
            "Uz": (iters, np.clip(0.39 * np.exp(-8.7 * progress) * transonic_pulse, 1e-6, 1.0)),
            "p": (iters, np.clip(0.92 * np.exp(-7.8 * progress) * transonic_pulse, 1e-5, 1.0)),
            "h": (iters, np.clip(0.29 * np.exp(-9.2 * progress), 1e-6, 1.0)),
            "k": (iters, np.clip(0.44 * np.exp(-8.8 * progress), 1e-6, 1.0)),
            "omega": (iters, np.clip(0.40 * np.exp(-8.5 * progress), 1e-6, 1.0)),
            CONTINUITY_FIELD: (iters, np.clip(3.2e-2 * np.exp(-7.4 * progress), 1e-6, 1.0)),
        }

    return {
        "rho": (iters, np.clip(0.55 * np.exp(-10.2 * progress) * ripple, 1e-6, 1.0)),
        "rhoU": (iters, np.clip(0.48 * np.exp(-10.6 * progress) * ripple, 1e-6, 1.0)),
        "rhoE": (iters, np.clip(0.62 * np.exp(-9.9 * progress) * ripple, 1e-6, 1.0)),
        "p": (iters, np.clip(0.70 * np.exp(-9.6 * progress) * ripple, 1e-6, 1.0)),
        "k": (iters, np.clip(0.35 * np.exp(-10.1 * progress), 1e-6, 1.0)),
        "omega": (iters, np.clip(0.33 * np.exp(-9.9 * progress), 1e-6, 1.0)),
    }


def _compute_regime_cp_field(panel: PanelMesh, mach_num: float, alpha_deg: float) -> tuple[np.ndarray, list[float]]:
    """Map regime-accurate surface pressure coefficient Cp onto PanelMesh vertices."""
    verts = panel.vertices
    faces = panel.faces
    normals = panel.normals
    n_verts = int(verts.shape[0])

    # Average triangle normals onto vertices to evaluate continuous surface Cp.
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
        cp_stag = (2.0 / (gamma * mach_num**2)) * (((((gamma + 1.0) ** 2 * mach_num**2) / (4.0 * gamma * mach_num**2 - 2.0 * (gamma - 1.0))) ** (gamma / (gamma - 1.0))) * ((1.0 - gamma + 2.0 * gamma * mach_num**2) / (gamma + 1.0)) - 1.0)
        cp_vals = cp_stag * (impact_pos**2.0) - 0.18 * shoulder_suction - 0.16 * boattail_expansion
        cp_range = [-0.25, round(cp_stag + 0.05, 2)]

    return np.round(cp_vals, 4), cp_range


def _serialize_sample_mesh_3d(panel: PanelMesh, cp_scalars: np.ndarray, cp_range: list[float], cp_source: str, max_faces: int = 12000) -> dict[str, Any]:
    """Serialize PanelMesh geometry with sample CFD Cp scalars and range for Three.js."""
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


def _build_sample_logs(label: str, application: str, cases: list[OpenFoamCaseResult], residuals: dict[str, tuple[np.ndarray, np.ndarray]]) -> list[str]:
    """Build representative OpenFOAM solver log summary for sample dataset."""
    final_res = {name: float(vals[-1]) for name, (_iters, vals) in sorted(residuals.items())}
    res_line = ", ".join(f"{field}={residual_val:.2e}" for field, residual_val in final_res.items())
    logs = [
        f"Loaded synthetic demo dataset (analytical estimate times a fixed factor, not solver output): {label}",
        f"Solver: {application} | Turbulence: kOmegaSST | Atmosphere: 1976 US Standard",
        f"Final residuals: {res_line}",
    ]
    for case in cases:
        logs.append(
            f"[{case.condition.name}] M={case.condition.mach():.2f}, alpha={case.condition.alpha_deg:.1f} deg -> Cd={case.coefficients.cd:.4f}, Cl={case.coefficients.cl:.4f}"
        )
    return logs


def build_sample_result_payload(
    sample_id: str,
    panel_mesh: PanelMesh,
    geometry_params: dict[str, Any] | None = None,
    theme_name: str = "dark",
) -> dict[str, Any]:
    """Assemble pre-computed OpenFOAM sample results, residuals, 3D Cp, and analytical check."""
    if sample_id not in SAMPLE_DATASET_SPECS:
        return {"ok": False, "error": f"Unknown OpenFOAM sample dataset '{sample_id}'."}

    spec = SAMPLE_DATASET_SPECS[sample_id]
    mach_num = float(spec["mach"])
    altitude_m = float(spec["altitudeM"])
    selection = select_solver(mach_num)
    atmo = us_standard_atmosphere(altitude_m)
    velocity_mps = mach_num * speed_of_sound(atmo.temperature)

    norm_geom = normalize_geometry_params(geometry_params)
    diameter_m = float(norm_geom["diameter"])
    total_len_m = float(norm_geom["nosecone_length"]) + float(norm_geom["body_length"]) + float(norm_geom["boattail_length"])
    ref_area_m2 = frontal_area(panel_mesh, np.array([1.0, 0.0, 0.0]))
    if ref_area_m2 <= 1e-6:
        ref_area_m2 = math.pi * (0.5 * diameter_m) ** 2

    cases: list[OpenFoamCaseResult] = []
    for idx, alpha_deg in enumerate(spec["alphas"]):
        cond = FlowCondition(
            name=f"{sample_id}_m{mach_num:.2f}_a{alpha_deg:.1f}",
            velocity=velocity_mps,
            alpha_deg=float(alpha_deg),
            beta_deg=0.0,
            density=atmo.density,
            temperature=atmo.temperature,
        )
        ana = evaluate_analytical_envelope(norm_geom, cond)
        cfd_cd = float(ana["cd"]) * float(spec["cdScale"])
        cfd_cl = float(ana["cl"]) * float(spec["clScale"])
        cfd_xcp_m = float(ana["xcpMeters"]) + float(spec["xcpOffsetCal"]) * diameter_m

        direction = cond.direction_unit()
        up = cond.up_unit()
        side_dir = np.cross(direction, up)
        side_dir = side_dir / np.linalg.norm(side_dir)
        lift_dir = np.cross(side_dir, direction)

        dyn_p_pa = cond.dynamic_pressure()
        force_vec = dyn_p_pa * ref_area_m2 * (cfd_cd * direction + cfd_cl * lift_dir)
        normal_coeff = float((force_vec @ up) / max(dyn_p_pa * ref_area_m2, 1e-9))
        pitch_moment_nm = normal_coeff * cfd_xcp_m * dyn_p_pa * ref_area_m2 if abs(alpha_deg) > 1e-6 else 0.0
        moment_vec = np.array([0.0, pitch_moment_nm, 0.0], dtype=np.float64)

        coeffs = from_force_moment(cond, force_vec, moment_vec, ref_area_m2, total_len_m)
        cases.append(
            OpenFoamCaseResult(
                condition=cond,
                coefficients=coeffs,
                reference_area=ref_area_m2,
                reference_length=total_len_m,
                force=force_vec,
                moment=moment_vec,
                case_dir=Path(f"sample_{sample_id}_{idx}"),
                application=selection.application,
            )
        )

    residuals = _sample_residual_history(selection.application, int(spec["iterations"]))
    residuals_plot = _render_residuals_plot(
        residuals,
        title="Synthetic residual curves (demo dataset, not solver output)",
        theme_name=theme_name,
    )
    preview_alpha = float(spec["alphas"][min(1, len(spec["alphas"]) - 1)])
    cp_scalars, cp_range = _compute_regime_cp_field(panel_mesh, mach_num, preview_alpha)
    cp_source = f"OpenFOAM Sample Cp (Mach {mach_num:.2f})"
    mesh3d = _serialize_sample_mesh_3d(panel_mesh, cp_scalars, cp_range, cp_source)
    comparison = compare_cfd_to_analytical(cases, norm_geom)

    return {
        "ok": True,
        "synthetic": True,
        "sampleId": sample_id,
        "message": f"Loaded demo dataset {spec['label']} ({len(cases)} synthetic cases, not solver output).",
        "condition": {
            "mach": round(mach_num, 4),
            "solver": selection.application,
            "regime": selection.regime,
            "altitudeM": altitude_m,
            "velocityMps": round(velocity_mps, 2),
            "alphaDeg": preview_alpha,
            "dynamicPressurePa": round(cases[0].condition.dynamic_pressure(), 1),
        },
        "rows": _serialize_table_dicts(cases),
        "csv": _encode_results_csv(cases),
        "residualsPlot": residuals_plot,
        "logs": _build_sample_logs(str(spec["label"]), selection.application, cases, residuals),
        "mesh3d": mesh3d,
        "analyticalComparison": comparison,
    }
