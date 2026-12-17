"""Builds a self-contained runnable OpenFOAM v2412 case directory and zip archive."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import re
import zipfile

import numpy as np

from rocketcfd.flow import FlowCondition
from rocketcfd.geometry import PanelMesh, frontal_area
from rocketcfd.reproducibility import build_manifest, save_manifest
from rocketcfd.openfoam.case_builder import write_mesh_case, write_solver_files
from rocketcfd.openfoam.settings import (
    DIALECT_FOUNDATION,
    OPENFOAM_TARGET,
    VERIFIED_SOLVERS,
    GroundPlane,
    MeshSettings,
    SolverSettings,
    SymmetryPlane,
    normalize_dialect,
)

ALLRUN_SCRIPT_ESI = (
    "#!/bin/sh\n"
    "# Runs the whole case in serial. Source the OpenFOAM v2412 bashrc first.\n"
    'cd "${0%/*}" || exit 1\n'
    '. "${WM_PROJECT_DIR:?OpenFOAM environment not loaded}/bin/tools/RunFunctions"\n'
    "runApplication blockMesh\n"
    "runApplication surfaceFeatureExtract\n"
    "runApplication snappyHexMesh -overwrite\n"
    "if [ -d 0/polyMesh ]; then cp -r 0/polyMesh/. constant/polyMesh/; fi\n"
    "restore0Dir\n"
    'runApplication "$(getApplication)"\n'
)

ALLRUN_SCRIPT_FOUNDATION = (
    "#!/bin/sh\n"
    "# Runs the whole case in serial. Source the OpenFOAM Foundation bashrc first.\n"
    'cd "${0%/*}" || exit 1\n'
    '. "${WM_PROJECT_DIR:?OpenFOAM environment not loaded}/bin/tools/RunFunctions"\n'
    "runApplication blockMesh\n"
    "runApplication surfaceFeatures\n"
    "runApplication snappyHexMesh -overwrite\n"
    "if [ -d 0/polyMesh ]; then cp -r 0/polyMesh/. constant/polyMesh/; fi\n"
    "rm -rf 0 && cp -r 0.orig 0\n"
    'runApplication "$(getApplication)"\n'
)

ALLCLEAN_SCRIPT = (
    "#!/bin/sh\n"
    'cd "${0%/*}" || exit 1\n'
    '. "${WM_PROJECT_DIR:?OpenFOAM environment not loaded}/bin/tools/CleanFunctions"\n'
    "cleanCase0\n"
)


@dataclass
class ExportBundle:
    """Generated OpenFOAM case directory, zip archive, relative file list, and solver."""

    case_dir: Path
    zip_path: Path
    files: list[str]
    solver: str


def sanitize_export_name(name: str) -> str:
    """Replace characters outside [A-Za-z0-9_.-] with underscores for safe folder/zip names."""
    cleaned = re.sub(r"[^A-Za-z0-9_.-]", "_", str(name).strip())
    return cleaned or "rocket_case"


def write_export_bundle(
    panel_mesh: PanelMesh,
    flow: FlowCondition,
    mesh_settings: MeshSettings,
    solver_settings: SolverSettings,
    dest_root: Path,
    name: str,
    altitude_m: float = 0.0,
    ground_plane: GroundPlane | None = None,
    symmetry_planes: tuple[SymmetryPlane, ...] = (),
) -> ExportBundle:
    """Write a standalone OpenFOAM v2412 case directory and zip archive under dest_root."""
    safe_name = sanitize_export_name(name)
    resolved_root = dest_root.expanduser().resolve()
    resolved_root.mkdir(parents=True, exist_ok=True)
    case_dir = resolved_root / safe_name
    case_dir.mkdir(parents=True, exist_ok=True)

    mach = flow.mach()
    bounds = panel_mesh.bounds()
    reference_length = max(bounds[1] - bounds[0], 1e-6)

    norm_dialect = normalize_dialect(solver_settings.dialect)
    write_mesh_case(
        case_dir,
        panel_mesh,
        mesh_settings,
        ground_plane=ground_plane,
        symmetry_planes=symmetry_planes,
        mach=mach,
        reference_condition=flow,
        dialect=norm_dialect,
    )
    serial_solver = SolverSettings(
        turbulence_model=solver_settings.turbulence_model,
        turbulence_intensity=solver_settings.turbulence_intensity,
        max_iterations=solver_settings.max_iterations,
        convergence_residual=solver_settings.convergence_residual,
        n_processors=1,
        mach_ceiling=solver_settings.mach_ceiling,
        flow_through_times=solver_settings.flow_through_times,
        dialect=norm_dialect,
    )
    selection = write_solver_files(
        case_dir,
        flow,
        serial_solver,
        np.zeros(3),
        ground_plane,
        reference_length,
        symmetry_planes=symmetry_planes,
        field_dir_name="0.orig",
    )

    allrun_path = case_dir / "Allrun"
    allclean_path = case_dir / "Allclean"
    allrun_text = ALLRUN_SCRIPT_FOUNDATION if norm_dialect == DIALECT_FOUNDATION else ALLRUN_SCRIPT_ESI
    allrun_path.write_text(allrun_text, encoding="utf-8", newline="\n")
    allclean_path.write_text(ALLCLEAN_SCRIPT, encoding="utf-8", newline="\n")
    (case_dir / "case.foam").write_text("", encoding="utf-8", newline="\n")
    if os.name != "nt":
        allrun_path.chmod(0o755)
        allclean_path.chmod(0o755)

    target_desc = "OpenFOAM Foundation v12 (openfoam.org)" if norm_dialect == DIALECT_FOUNDATION else OPENFOAM_TARGET
    readme_lines = [
        f"Target: {target_desc}",
        f"Solver: {selection.application}",
        f"Condition: Mach {mach:.3f}, Altitude {altitude_m:.1f} m, Alpha {flow.alpha_deg:.2f} deg",
        "Run: ./Allrun (after sourcing the OpenFOAM bashrc); open case.foam in ParaView.",
        "Forces: postProcessing/forces1/0/force.dat",
    ]
    if selection.application not in VERIFIED_SOLVERS:
        readme_lines.append(
            "Experimental: this solver setup has not yet completed a run in continuous integration."
        )
    (case_dir / "README.txt").write_text("\n".join(readme_lines) + "\n", encoding="utf-8", newline="\n")

    geom_hasher = hashlib.sha256()
    geom_hasher.update(panel_mesh.vertices.tobytes())
    geom_hasher.update(panel_mesh.faces.tobytes())
    ref_area = frontal_area(panel_mesh, np.array([1.0, 0.0, 0.0]))
    manifest = build_manifest(
        geometry_hash=geom_hasher.hexdigest(),
        units="m",
        reference_area=ref_area,
        reference_length=reference_length,
        condition=flow,
        mesh_settings=mesh_settings,
        solver_settings=serial_solver,
        solver_application=selection.application,
        mesh_quality_metrics={},
        convergence_summary={"status": "exported_not_solved"},
        coefficients={},
    )
    save_manifest(manifest, case_dir / "rocketcfd_manifest.json")

    rel_files = sorted(str(item.relative_to(case_dir)).replace("\\", "/") for item in case_dir.rglob("*") if item.is_file())
    zip_path = resolved_root / f"{safe_name}.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for rel in rel_files:
            src_file = case_dir / rel
            arcname = f"{safe_name}/{rel}"
            info = zipfile.ZipInfo(arcname)
            info.create_system = 3
            mode = 0o755 if rel in {"Allrun", "Allclean"} else 0o644
            info.external_attr = (mode & 0xFFFF) << 16
            archive.writestr(info, src_file.read_bytes(), compress_type=zipfile.ZIP_DEFLATED)

    return ExportBundle(case_dir=case_dir, zip_path=zip_path, files=rel_files, solver=selection.application)
