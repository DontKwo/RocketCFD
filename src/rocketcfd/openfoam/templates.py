"""OpenFOAM dictionary/field-file text builders (pure strings, no disk I/O)."""
from __future__ import annotations

import math
import numpy as np

from rocketcfd.gas import R_AIR, SUTHERLAND_MU_REF, SUTHERLAND_S, SUTHERLAND_T_REF
from rocketcfd.openfoam.settings import (
    DIALECT_ESI,
    DIALECT_FOUNDATION,
    GroundPlane,
    MeshSettings,
    SymmetryPlane,
    foundation_solver_module,
    normalize_dialect,
    validate_domain_planes,
)

Bounds = tuple[float, float, float, float, float, float]  # xmin xmax ymin ymax zmin zmax


def _header(foam_class: str, obj: str) -> str:
    return (
        "FoamFile\n"
        "{\n"
        "    version     2.0;\n"
        "    format      ascii;\n"
        f"    class       {foam_class};\n"
        f"    object      {obj};\n"
        "}\n"
    )


def _vec(v: np.ndarray | tuple[float, float, float]) -> str:
    return f"({v[0]:.9g} {v[1]:.9g} {v[2]:.9g})"


SUPERSONIC_DOMAIN_MACH = 1.2
SUPERSONIC_DOWNSTREAM_GROWTH_PER_MACH = 0.75


def _downstream_mach_scale(mach: float) -> float:
    """Widens the downstream margin for supersonic runs: a trailing oblique shock/wake
    needs more room to leave the domain cleanly than the low-speed default provides, and
    that room grows with Mach number."""
    return 1.0 + max(0.0, mach - SUPERSONIC_DOMAIN_MACH) * SUPERSONIC_DOWNSTREAM_GROWTH_PER_MACH


def domain_bounds(
    body_bounds: Bounds,
    mesh_settings: MeshSettings,
    ground_plane: GroundPlane | None = None,
    symmetry_planes: tuple[SymmetryPlane, ...] = (),
    mach: float = 0.0,
) -> Bounds:
    """Body-length-scaled far-field box, assuming the dominant flow direction is close to
    +x since the mesh is built once and reused across an alpha/beta sweep. Each symmetry
    plane clips its own axis to >= its offset (halving cell count, or quartering it with
    two planes on different axes); ground_plane replaces one domain face with a no-slip
    wall instead of far-field. mach is the highest Mach reached across the sweep (see
    _downstream_mach_scale)."""
    validate_domain_planes(ground_plane, symmetry_planes)
    xmin, xmax, ymin, ymax, zmin, zmax = body_bounds
    length = max(xmax - xmin, 1e-9)
    body_min = {"x": xmin, "y": ymin, "z": zmin}
    body_max = {"x": xmax, "y": ymax, "z": zmax}
    pad_lengths = {"x": mesh_settings.side_lengths, "y": mesh_settings.side_lengths, "z": mesh_settings.top_lengths}
    symmetry_by_axis = {plane.axis: plane for plane in symmetry_planes}
    downstream = mesh_settings.downstream_lengths * _downstream_mach_scale(mach) * length

    def axis_bounds(axis: str) -> tuple[float, float]:
        if axis == "x":
            lo, hi = xmin - mesh_settings.upstream_lengths * length, xmax + downstream
        else:
            lo, hi = body_min[axis] - pad_lengths[axis] * length, body_max[axis] + pad_lengths[axis] * length
        if ground_plane is not None and ground_plane.axis == axis:
            if ground_plane.side == "min":
                lo = body_min[axis]
            else:
                hi = body_max[axis]
        if axis in symmetry_by_axis:
            lo = symmetry_by_axis[axis].offset
        return lo, hi

    x_lo, x_hi = axis_bounds("x")
    y_lo, y_hi = axis_bounds("y")
    z_lo, z_hi = axis_bounds("z")
    return (x_lo, x_hi, y_lo, y_hi, z_lo, z_hi)


def background_cell_counts(domain: Bounds, body_bounds: Bounds, mesh_settings: MeshSettings) -> tuple[int, int, int]:
    body_length = max(body_bounds[1] - body_bounds[0], 1e-9)
    cell_size = body_length / max(mesh_settings.background_cell_count, 1)
    xmin, xmax, ymin, ymax, zmin, zmax = domain
    return (
        max(int(round((xmax - xmin) / cell_size)), 1),
        max(int(round((ymax - ymin) / cell_size)), 1),
        max(int(round((zmax - zmin) / cell_size)), 1),
    )


def _clamped_midpoint(body_lo: float, body_hi: float, domain_lo: float, domain_hi: float) -> float:
    """The snappyHexMesh seed point must land inside the meshed domain even when a
    symmetry/ground plane trims off the half of the body bounds it would otherwise sit
    in (e.g. a body centered below a symmetry offset)."""
    mid = 0.5 * (body_lo + body_hi)
    margin = 0.01 * max(domain_hi - domain_lo, 1e-9)
    return min(max(mid, domain_lo + margin), domain_hi - margin)


def location_in_mesh(domain: Bounds, body_bounds: Bounds, mesh_settings: MeshSettings) -> tuple[float, float, float]:
    body_length = max(body_bounds[1] - body_bounds[0], 1e-9)
    upstream = mesh_settings.upstream_lengths * body_length
    x = domain[0] + 0.5 * upstream
    y = _clamped_midpoint(body_bounds[2], body_bounds[3], domain[2], domain[3])
    z = _clamped_midpoint(body_bounds[4], body_bounds[5], domain[4], domain[5])
    return (x, y, z)


def block_mesh_dict(
    domain: Bounds,
    cell_counts: tuple[int, int, int],
    ground_plane: GroundPlane | None = None,
    symmetry_planes: tuple[SymmetryPlane, ...] = (),
) -> str:
    validate_domain_planes(ground_plane, symmetry_planes)
    xmin, xmax, ymin, ymax, zmin, zmax = domain
    nx, ny, nz = cell_counts
    vertices = [
        (xmin, ymin, zmin),
        (xmax, ymin, zmin),
        (xmax, ymax, zmin),
        (xmin, ymax, zmin),
        (xmin, ymin, zmax),
        (xmax, ymin, zmax),
        (xmax, ymax, zmax),
        (xmin, ymax, zmax),
    ]
    vertices_str = "\n".join(f"    ({v[0]:.9g} {v[1]:.9g} {v[2]:.9g})" for v in vertices)

    faces = {
        "xmin": "(0 4 7 3)",
        "xmax": "(2 6 5 1)",
        "ymin": "(1 5 4 0)",
        "ymax": "(3 7 6 2)",
        "zmin": "(0 3 2 1)",
        "zmax": "(4 5 6 7)",
    }

    overrides: dict[str, tuple[str, str]] = {}
    if ground_plane is not None:
        overrides[f"{ground_plane.axis}{ground_plane.side}"] = ("ground", "wall")
    for plane in symmetry_planes:
        overrides[f"{plane.axis}min"] = (_symmetry_patch_name(plane.axis), "symmetryPlane")

    far_field_faces = [key for key in faces if key not in overrides]
    patches: list[tuple[str, str, list[str]]] = [
        (name, patch_type, [face_key]) for face_key, (name, patch_type) in overrides.items()
    ]
    patches.append(("farField", "patch", far_field_faces))

    boundary_blocks = []
    for name, patch_type, face_keys in patches:
        faces_str = "\n            ".join(faces[key] for key in face_keys)
        boundary_blocks.append(
            f"    {name}\n    {{\n        type {patch_type};\n        faces\n        (\n            {faces_str}\n        );\n    }}"
        )
    boundary = "\n".join(boundary_blocks)

    return f"""{_header("dictionary", "blockMeshDict")}
scale 1;

vertices
(
{vertices_str}
);

blocks
(
    hex (0 1 2 3 4 5 6 7) ({nx} {ny} {nz}) simpleGrading (1 1 1)
);

edges
(
);

boundary
(
{boundary}
);

mergePatchPairs
(
);
"""


def surface_feature_extract_dict() -> str:
    """Return ESI OpenFOAM surfaceFeatureExtractDict targeting body.stl."""
    return f"""{_header("dictionary", "surfaceFeatureExtractDict")}
body.stl
{{
    extractionMethod    extractFromSurface;
    includedAngle       150;
    subsetFeatures
    {{
        nonManifoldEdges    no;
        openEdges           yes;
    }}
    writeObj            no;
}}
"""


def surface_features_dict() -> str:
    """Return OpenFOAM Foundation surfaceFeaturesDict targeting body.stl."""
    return f"""{_header("dictionary", "surfaceFeaturesDict")}
surfaces ("body.stl");
includedAngle       150;
subsetFeatures
{{
    nonManifoldEdges    no;
    openEdges           yes;
}}
writeObj            no;
"""


def _refinement_regions_block(feature_refinement: dict[str, tuple[int, int]] | None) -> str:
    if not feature_refinement:
        return ""
    region_lines = "\n".join(
        f"            {name} {{ level ({low} {high}); }}" for name, (low, high) in feature_refinement.items()
    )
    return f"\n        regions\n        {{\n{region_lines}\n        }}"


def _layers_block(mesh_settings: MeshSettings, first_layer_thickness: float | None) -> str:
    if first_layer_thickness is not None:
        return f"""relativeSizes false;

    layers
    {{
        body
        {{
            nSurfaceLayers {mesh_settings.n_boundary_layers};
        }}
    }}

    firstLayerThickness     {first_layer_thickness:.6g};
    expansionRatio          {mesh_settings.boundary_layer_expansion_ratio};"""
    return f"""relativeSizes true;

    layers
    {{
        body
        {{
            nSurfaceLayers {mesh_settings.n_boundary_layers};
        }}
    }}

    expansionRatio          {mesh_settings.boundary_layer_expansion_ratio};
    finalLayerThickness     {mesh_settings.final_layer_thickness_ratio};"""


def _near_body_refinement(
    body_bounds: Bounds | None, mesh_settings: MeshSettings, background_cell_size: float | None
) -> tuple[str, str]:
    """Return optional searchableBox geometry and refinementRegions entries wrapping body_bounds."""
    if body_bounds is None:
        return "", ""
    xmin, xmax, ymin, ymax, zmin, zmax = body_bounds
    length = max(xmax - xmin, 1e-6)
    cross_span = max(ymax - ymin, zmax - zmin, 1e-6)
    pad = min(0.25 * length, max(0.5 * cross_span, 0.15))
    cell_sz = background_cell_size if (background_cell_size is not None and background_cell_size > 0.0) else (length / max(mesh_settings.background_cell_count, 1))
    target_cell = min(max(cross_span / 10.0, 0.015), 0.03)
    needed = math.ceil(math.log2(max(cell_sz / target_cell, 1.0)))
    box_level = max(mesh_settings.surface_refinement_max, min(needed, 5))
    geom_entry = (
        "\n    body_box\n"
        "    {\n"
        "        type searchableBox;\n"
        f"        min ({xmin - pad:.9g} {ymin - pad:.9g} {zmin - pad:.9g});\n"
        f"        max ({xmax + pad:.9g} {ymax + pad:.9g} {zmax + pad:.9g});\n"
        "    }"
    )
    region_entry = (
        "\n        body_box\n"
        "        {\n"
        "            mode    inside;\n"
        f"            levels  ((1E15 {box_level}));\n"
        "        }"
    )
    return geom_entry, region_entry


def snappy_hex_mesh_dict(
    mesh_settings: MeshSettings,
    location: tuple[float, float, float],
    first_layer_thickness: float | None = None,
    feature_refinement: dict[str, tuple[int, int]] | None = None,
    body_bounds: Bounds | None = None,
    background_cell_size: float | None = None,
    dialect: str = DIALECT_ESI,
) -> str:
    """Build snappyHexMeshDict for ESI or OpenFOAM Foundation releases."""
    box_geom, box_region = _near_body_refinement(body_bounds, mesh_settings, background_cell_size)
    if normalize_dialect(dialect) == DIALECT_FOUNDATION:
        surface_geom = (
            "    body\n"
            "    {\n"
            "        type triSurfaceMesh;\n"
            '        file "body.stl";\n'
            "    }"
        )
    else:
        surface_geom = (
            "    body.stl\n"
            "    {\n"
            "        type triSurfaceMesh;\n"
            "        name body;\n"
            '        file "body.stl";\n'
            "    }"
        )
    return f"""{_header("dictionary", "snappyHexMeshDict")}
castellatedMesh true;
snap            true;
addLayers       true;

geometry
{{
{surface_geom}{box_geom}
}}

castellatedMeshControls
{{
    maxLocalCells           1000000;
    maxGlobalCells          4000000;
    minRefinementCells      10;
    maxLoadUnbalance        0.10;
    nCellsBetweenLevels     3;

    features
    (
        {{ file "body.eMesh"; level {mesh_settings.surface_refinement_max}; }}
    );

    refinementSurfaces
    {{
        body
        {{
            level ({mesh_settings.surface_refinement_min} {mesh_settings.surface_refinement_max});{_refinement_regions_block(feature_refinement)}
        }}
    }}

    resolveFeatureAngle     30;
    refinementRegions
    {{{box_region}
    }}

    locationInMesh ({location[0]:.9g} {location[1]:.9g} {location[2]:.9g});
    allowFreeStandingZoneFaces true;
}}

snapControls
{{
    nSmoothPatch        3;
    tolerance           2.0;
    nSolveIter          30;
    nRelaxIter          5;
    nFeatureSnapIter    10;
    implicitFeatureSnap false;
    explicitFeatureSnap true;
    multiRegionFeatureSnap false;
}}

addLayersControls
{{
    {_layers_block(mesh_settings, first_layer_thickness)}
    minThickness            0.1;
    nGrow                   0;
    featureAngle            60;
    nRelaxIter              5;
    nSmoothSurfaceNormals   1;
    nSmoothNormals          3;
    nSmoothThickness        10;
    maxFaceThicknessRatio   0.5;
    maxThicknessToMedialRatio 0.3;
    minMedialAxisAngle      90;
    nBufferCellsNoExtrude   0;
    nLayerIter              50;
}}

meshQualityControls
{{
    maxNonOrtho             {mesh_settings.max_non_orthogonality:.6g};
    maxBoundarySkewness     20;
    maxInternalSkewness     {mesh_settings.max_skewness:.6g};
    maxConcave              80;
    minVol                  1e-13;
    minTetQuality           1e-9;
    minArea                 -1;
    minTwist                0.02;
    minDeterminant          0.001;
    minFaceWeight           0.05;
    minVolRatio             0.01;
    minTriangleTwist        -1;
    nSmoothScale            4;
    errorReduction          0.75;
}}

mergeTolerance 1e-6;
"""


def control_dict(
    application: str,
    end_time: float,
    write_interval: float,
    forces_patches: list[str] | None = None,
    rho_inf: float | None = None,
    cofr: np.ndarray | None = None,
    compressible: bool = False,
    transient: bool = False,
    max_courant: float = 0.5,
    initial_delta_t: float = 1e-6,
    dialect: str = DIALECT_ESI,
) -> str:
    is_foundation = normalize_dialect(dialect) == DIALECT_FOUNDATION
    functions = ""
    if forces_patches is not None:
        patches_str = " ".join(forces_patches)
        rho_line = "rho             rho;" if compressible else f"rho             rhoInf;\n        rhoInf          {rho_inf:.9g};"
        functions = f"""
functions
{{
    forces1
    {{
        type            forces;
        libs            ("libforces.so");
        patches         ({patches_str});
        {rho_line}
        CofR            {_vec(cofr)};
        writeControl    timeStep;
        writeInterval   1;
    }}
    wallShearStress1
    {{
        type            wallShearStress;
        libs            ("libfieldFunctionObjects.so");
        patches         (body);
        executeControl  writeTime;
        writeControl    writeTime;
    }}
    yPlus1
    {{
        type            yPlus;
        libs            ("libfieldFunctionObjects.so");
        executeControl  writeTime;
        writeControl    writeTime;
    }}
    surfaceSample
    {{
        type            surfaces;
        libs            ("libsampling.so");
        writeControl    writeTime;
        surfaceFormat   vtk;
        interpolate     false;
        interpolationScheme cellPoint;
        fields          (p wallShearStress yPlus);
        surfaces
        (
            body
            {{
                type        patch;
                patches     (body);
                triangulate false;
            }}
        );
    }}
}}
"""
    if transient:
        write_control = "adjustableRunTime"
        time_control = f"""deltaT          {initial_delta_t:.3g};
adjustTimeStep  yes;
maxCo           {max_courant:.3g};
maxDeltaT       1;"""
    else:
        write_control = "timeStep"
        time_control = "deltaT          1;"

    app_block = (
        f"application     foamRun;\nsolver          {foundation_solver_module(application)};"
        if is_foundation
        else f"application     {application};"
    )
    return f"""{_header("dictionary", "controlDict")}
{app_block}
startFrom       startTime;
startTime       0;
stopAt          endTime;
endTime         {end_time:.9g};
{time_control}
writeControl    {write_control};
writeInterval   {write_interval:.9g};
purgeWrite      2;
writeFormat     ascii;
writePrecision  7;
writeCompression off;
timeFormat      general;
timePrecision   6;
runTimeModifiable true;
{functions}"""


def fv_schemes_incompressible() -> str:
    return f"""{_header("dictionary", "fvSchemes")}
ddtSchemes
{{
    default steadyState;
}}

gradSchemes
{{
    default cellLimited Gauss linear 1;
    grad(U) cellLimited Gauss linear 1;
}}

divSchemes
{{
    default                        none;
    div(phi,U)                     bounded Gauss linearUpwindV grad(U);
    div(phi,k)                     bounded Gauss upwind;
    div(phi,omega)                 bounded Gauss upwind;
    div(phi,nuTilda)               bounded Gauss upwind;
    div((nuEff*dev2(T(grad(U)))))  Gauss linear;
}}

laplacianSchemes
{{
    default Gauss linear limited 0.5;
}}

interpolationSchemes
{{
    default linear;
}}

snGradSchemes
{{
    default limited 0.5;
}}

wallDist
{{
    method meshWave;
}}
"""


def fv_schemes_compressible(steady: bool) -> str:
    ddt = "steadyState" if steady else "Euler"
    div_prefix = "bounded " if steady else ""
    return f"""{_header("dictionary", "fvSchemes")}
ddtSchemes
{{
    default {ddt};
}}

gradSchemes
{{
    default cellLimited Gauss linear 1;
    grad(U) cellLimited Gauss linear 1;
}}

divSchemes
{{
    default                          none;
    div(phi,U)                       {div_prefix}Gauss upwind;
    div(phi,e)                       {div_prefix}Gauss upwind;
    div(phi,K)                       {div_prefix}Gauss upwind;
    div(phi,Ekp)                     {div_prefix}Gauss upwind;
    div(phi,(p|rho))                 Gauss upwind;
    div(phid,p)                      Gauss upwind;
    div(phiv,p)                      Gauss upwind;
    div(phi,k)                       {div_prefix}Gauss upwind;
    div(phi,omega)                   {div_prefix}Gauss upwind;
    div(phi,nuTilda)                 {div_prefix}Gauss upwind;
    div(((rho*nuEff)*dev2(T(grad(U))))) Gauss linear;
}}

laplacianSchemes
{{
    default Gauss linear limited 0.5;
}}

interpolationSchemes
{{
    default linear;
}}

snGradSchemes
{{
    default limited 0.5;
}}

wallDist
{{
    method meshWave;
}}
"""


def fv_schemes_rho_central() -> str:
    """Return fvSchemes dictionary for rhoCentralFoam supersonic compressible solves."""
    return f"""{_header("dictionary", "fvSchemes")}
fluxScheme      Kurganov;

ddtSchemes
{{
    default Euler;
}}

gradSchemes
{{
    default cellLimited Gauss linear 1;
}}

divSchemes
{{
    default             none;
    div(tauMC)          Gauss linear;
    div(phi,k)          Gauss upwind;
    div(phi,omega)      Gauss upwind;
    div(phi,nuTilda)    Gauss upwind;
}}

laplacianSchemes
{{
    default Gauss linear limited 0.5;
}}

interpolationSchemes
{{
    default             linear;
    reconstruct(rho)    vanLeer;
    reconstruct(U)      vanLeerV;
    reconstruct(T)      vanLeer;
}}

snGradSchemes
{{
    default limited 0.5;
}}

wallDist
{{
    method meshWave;
}}
"""


def fv_solution_incompressible(convergence_residual: float) -> str:
    return f"""{_header("dictionary", "fvSolution")}
solvers
{{
    p
    {{
        solver          GAMG;
        smoother        symGaussSeidel;
        agglomerator    faceAreaPair;
        mergeLevels     1;
        nCellsInCoarsestLevel 100;
        cacheAgglomeration true;
        scaleCorrection no;
        directSolveCoarsest true;
        tolerance       1e-6;
        relTol          0.05;
    }}

    "(U|k|omega|nuTilda)"
    {{
        solver          smoothSolver;
        smoother        symGaussSeidel;
        tolerance       1e-7;
        relTol          0.1;
    }}
}}

SIMPLE
{{
    nNonOrthogonalCorrectors 1;
    pRefCell        0;
    pRefValue       0;

    residualControl
    {{
        p               {convergence_residual:.3g};
        U               {convergence_residual:.3g};
        "(k|omega|nuTilda)" {convergence_residual:.3g};
    }}
}}

relaxationFactors
{{
    fields
    {{
        p               0.2;
    }}
    equations
    {{
        U               0.5;
        k               0.5;
        omega           0.5;
        nuTilda         0.5;
    }}
}}
"""


def fv_solution_compressible(convergence_residual: float, steady: bool) -> str:
    algorithm = "SIMPLE" if steady else "PIMPLE"
    if steady:
        residual_entries = (
            f"        p               {convergence_residual:.3g};\n"
            f"        U               {convergence_residual:.3g};\n"
            f"        e               {convergence_residual:.3g};\n"
            f'        "(k|omega|nuTilda)" {convergence_residual:.3g};'
        )
    else:
        sub = f"            tolerance       {convergence_residual:.3g};\n            relTol          0;"
        residual_entries = "\n".join(
            f"        {field}\n        {{\n{sub}\n        }}" for field in ("p", "U", "e", '"(k|omega|nuTilda)"')
        )
    residual_block = f"""
    pRefCell        0;
    pRefValue       0;

    residualControl
    {{
{residual_entries}
    }}"""
    pimple_extra = "" if steady else "\n    nOuterCorrectors 2;\n    nCorrectors      2;\n    nNonOrthogonalCorrectors 1;"
    final_entries = ""
    if not steady:
        final_entries = """

    "(p|rho)Final"
    {
        solver          GAMG;
        smoother        symGaussSeidel;
        agglomerator    faceAreaPair;
        mergeLevels     1;
        nCellsInCoarsestLevel 100;
        cacheAgglomeration true;
        scaleCorrection no;
        directSolveCoarsest true;
        tolerance       1e-7;
        relTol          0;
    }

    "(U|e|k|omega|nuTilda)Final"
    {
        solver          smoothSolver;
        smoother        symGaussSeidel;
        tolerance       1e-8;
        relTol          0;
    }"""
    relax_block = (
        """relaxationFactors
{
    fields
    {
        p               0.2;
        rho             0.2;
    }
    equations
    {
        U               0.5;
        e               0.5;
        k               0.5;
        omega           0.5;
        nuTilda         0.5;
    }
}"""
        if steady
        else """relaxationFactors
{
    fields
    {
        "(p|rho)"       0.3;
        "(p|rho)Final"  1;
    }
    equations
    {
        "(U|e|k|omega|nuTilda)" 0.7;
        "(U|e|k|omega|nuTilda)Final" 1;
    }
}"""
    )
    return f"""{_header("dictionary", "fvSolution")}
solvers
{{
    "(p|rho)"
    {{
        solver          GAMG;
        smoother        symGaussSeidel;
        agglomerator    faceAreaPair;
        mergeLevels     1;
        nCellsInCoarsestLevel 100;
        cacheAgglomeration true;
        scaleCorrection no;
        directSolveCoarsest true;
        tolerance       1e-6;
        relTol          0.05;
    }}

    "(U|e|k|omega|nuTilda)"
    {{
        solver          smoothSolver;
        smoother        symGaussSeidel;
        tolerance       1e-7;
        relTol          0.1;
    }}{final_entries}
}}

{algorithm}
{{
    nNonOrthogonalCorrectors 1;
{pimple_extra}{residual_block}
}}

{relax_block}
"""


def fv_solution_rho_central(dialect: str = DIALECT_ESI) -> str:
    """Return fvSolution dictionary for rhoCentralFoam / shockFluid supersonic solves."""
    is_foundation = normalize_dialect(dialect) == DIALECT_FOUNDATION
    rho_key = '"(rho|rhoU|rhoE).*"' if is_foundation else '"(rho|rhoU|rhoE)"'
    u_key = '"U.*"' if is_foundation else "U"
    e_key = '"e.*"' if is_foundation else "e"
    turb_key = '"(k|omega|nuTilda).*"' if is_foundation else '"(k|omega|nuTilda)"'
    pimple_block = "\nPIMPLE\n{}\n" if is_foundation else ""
    return f"""{_header("dictionary", "fvSolution")}
solvers
{{
    {rho_key}
    {{
        solver          diagonal;
    }}

    {u_key}
    {{
        solver          smoothSolver;
        smoother        GaussSeidel;
        nSweeps         2;
        tolerance       1e-09;
        relTol          0.01;
    }}

    {e_key}
    {{
        solver          smoothSolver;
        smoother        GaussSeidel;
        nSweeps         2;
        tolerance       1e-09;
        relTol          0.1;
    }}

    {turb_key}
    {{
        solver          smoothSolver;
        smoother        GaussSeidel;
        tolerance       1e-8;
        relTol          0.1;
    }}
}}
{pimple_block}"""


def decompose_par_dict(n_processors: int) -> str:
    return f"""{_header("dictionary", "decomposeParDict")}
numberOfSubdomains {n_processors};
method          scotch;
"""


def transport_properties(kinematic_viscosity: float, dialect: str = DIALECT_ESI) -> str:
    """Build ESI transportProperties or Foundation incompressible physicalProperties."""
    if normalize_dialect(dialect) == DIALECT_FOUNDATION:
        return f"""{_header("dictionary", "physicalProperties")}
viscosityModel  constant;
nu              [0 2 -1 0 0 0 0] {kinematic_viscosity:.6e};
"""
    return f"""{_header("dictionary", "transportProperties")}
transportModel  Newtonian;
nu              [0 2 -1 0 0 0 0] {kinematic_viscosity:.6e};
"""


def thermophysical_properties(dialect: str = DIALECT_ESI) -> str:
    """Calorically-perfect air: hConst thermo + Sutherland transport."""
    is_foundation = normalize_dialect(dialect) == DIALECT_FOUNDATION
    obj_name = "physicalProperties" if is_foundation else "thermophysicalProperties"
    hf_key = "hf" if is_foundation else "Hf"
    return f"""{_header("dictionary", obj_name)}
thermoType
{{
    type            hePsiThermo;
    mixture         pureMixture;
    transport       sutherland;
    thermo          hConst;
    equationOfState perfectGas;
    specie          specie;
    energy          sensibleInternalEnergy;
}}

mixture
{{
    specie
    {{
        molWeight   28.9;
    }}
    thermodynamics
    {{
        Cp          1005;
        {hf_key}          0;
    }}
    transport
    {{
        As          {SUTHERLAND_MU_REF * (SUTHERLAND_T_REF + SUTHERLAND_S) / SUTHERLAND_T_REF**1.5:.6e};
        Ts          {SUTHERLAND_S:.6g};
    }}
}}
"""


def turbulence_properties(turbulence_model: str, dialect: str = DIALECT_ESI) -> str:
    """Build ESI turbulenceProperties or Foundation momentumTransport dictionary."""
    ras_model = "kOmegaSST" if turbulence_model == "kOmegaSST" else "SpalartAllmaras"
    if normalize_dialect(dialect) == DIALECT_FOUNDATION:
        return f"""{_header("dictionary", "momentumTransport")}
simulationType RAS;

RAS
{{
    model           {ras_model};
    turbulence      on;
    printCoeffs     on;
}}
"""
    return f"""{_header("dictionary", "turbulenceProperties")}
simulationType RAS;

RAS
{{
    RASModel        {ras_model};
    turbulence      on;
    printCoeffs     on;
}}
"""


def _wall_patches_block(wall_patches: list[str], type_line: str, value_line: str) -> str:
    lines = f"        {type_line}" + (f"\n        {value_line}" if value_line else "")
    return "\n".join(f"    {patch}\n    {{\n{lines}\n    }}" for patch in wall_patches)


def _symmetry_patch_name(axis: str) -> str:
    return f"symmetry_{axis}"


def _symmetry_block(symmetry_planes: tuple[SymmetryPlane, ...]) -> str:
    return "".join(
        f"    {_symmetry_patch_name(plane.axis)}\n    {{\n        type symmetryPlane;\n    }}\n" for plane in symmetry_planes
    )


def u_field(velocity: np.ndarray, wall_patches: list[str], symmetry_planes: tuple[SymmetryPlane, ...] = ()) -> str:
    walls = _wall_patches_block(wall_patches, "type noSlip;", "")
    return f"""{_header("volVectorField", "U")}
dimensions [0 1 -1 0 0 0 0];
internalField uniform {_vec(velocity)};

boundaryField
{{
{walls}
{_symmetry_block(symmetry_planes)}    farField
    {{
        type freestreamVelocity;
        freestreamValue uniform {_vec(velocity)};
    }}
}}
"""


def p_field(wall_patches: list[str], symmetry_planes: tuple[SymmetryPlane, ...] = ()) -> str:
    """Incompressible simpleFoam solves for kinematic pressure (p/rho), referenced to 0."""
    walls = _wall_patches_block(wall_patches, "type zeroGradient;", "")
    return f"""{_header("volScalarField", "p")}
dimensions [0 2 -2 0 0 0 0];
internalField uniform 0;

boundaryField
{{
{walls}
{_symmetry_block(symmetry_planes)}    farField
    {{
        type            outletInlet;
        outletValue     uniform 0;
        value           uniform 0;
    }}
}}
"""


def p_field_compressible(
    static_pressure: float,
    wall_patches: list[str],
    symmetry_planes: tuple[SymmetryPlane, ...] = (),
    supersonic: bool = False,
) -> str:
    walls = _wall_patches_block(wall_patches, "type zeroGradient;", "")
    if supersonic:
        far_field = (
            "    farField\n"
            "    {\n"
            "        type        inletOutlet;\n"
            f"        inletValue  uniform {static_pressure:.6g};\n"
            f"        value       uniform {static_pressure:.6g};\n"
            "    }"
        )
    else:
        far_field = (
            "    farField\n"
            "    {\n"
            "        type        outletInlet;\n"
            f"        outletValue uniform {static_pressure:.6g};\n"
            f"        value       uniform {static_pressure:.6g};\n"
            "    }"
        )
    return f"""{_header("volScalarField", "p")}
dimensions [1 -1 -2 0 0 0 0];
internalField uniform {static_pressure:.6g};

boundaryField
{{
{walls}
{_symmetry_block(symmetry_planes)}{far_field}
}}
"""


def alphat_field(wall_patches: list[str], symmetry_planes: tuple[SymmetryPlane, ...] = ()) -> str:
    walls = _wall_patches_block(
        wall_patches, "type compressible::alphatJayatillekeWallFunction;", "Prt 0.85;\n        value uniform 0;"
    )
    return f"""{_header("volScalarField", "alphat")}
dimensions [1 -1 -1 0 0 0 0];
internalField uniform 0;

boundaryField
{{
{walls}
{_symmetry_block(symmetry_planes)}    farField
    {{
        type calculated;
        value uniform 0;
    }}
}}
"""


def t_field(
    temperature: float,
    wall_patches: list[str],
    adiabatic_wall: bool,
    wall_temperature: float,
    symmetry_planes: tuple[SymmetryPlane, ...] = (),
) -> str:
    if adiabatic_wall:
        walls = _wall_patches_block(wall_patches, "type zeroGradient;", "")
    else:
        walls = _wall_patches_block(wall_patches, "type fixedValue;", f"value uniform {wall_temperature:.6g};")
    return f"""{_header("volScalarField", "T")}
dimensions [0 0 0 1 0 0 0];
internalField uniform {temperature:.6g};

boundaryField
{{
{walls}
{_symmetry_block(symmetry_planes)}    farField
    {{
        type freestream;
        freestreamValue uniform {temperature:.6g};
    }}
}}
"""


def k_field(k0: float, wall_patches: list[str], symmetry_planes: tuple[SymmetryPlane, ...] = ()) -> str:
    walls = _wall_patches_block(wall_patches, "type kqRWallFunction;", f"value uniform {k0:.6g};")
    return f"""{_header("volScalarField", "k")}
dimensions [0 2 -2 0 0 0 0];
internalField uniform {k0:.6g};

boundaryField
{{
{walls}
{_symmetry_block(symmetry_planes)}    farField
    {{
        type freestream;
        freestreamValue uniform {k0:.6g};
    }}
}}
"""


def omega_field(omega0: float, wall_patches: list[str], symmetry_planes: tuple[SymmetryPlane, ...] = ()) -> str:
    walls = _wall_patches_block(wall_patches, "type omegaWallFunction;", f"value uniform {omega0:.6g};")
    return f"""{_header("volScalarField", "omega")}
dimensions [0 0 -1 0 0 0 0];
internalField uniform {omega0:.6g};

boundaryField
{{
{walls}
{_symmetry_block(symmetry_planes)}    farField
    {{
        type freestream;
        freestreamValue uniform {omega0:.6g};
    }}
}}
"""


def nut_field_komega(wall_patches: list[str], symmetry_planes: tuple[SymmetryPlane, ...] = ()) -> str:
    walls = _wall_patches_block(wall_patches, "type nutkWallFunction;", "value uniform 0;")
    return f"""{_header("volScalarField", "nut")}
dimensions [0 2 -1 0 0 0 0];
internalField uniform 0;

boundaryField
{{
{walls}
{_symmetry_block(symmetry_planes)}    farField
    {{
        type freestream;
        freestreamValue uniform 0;
    }}
}}
"""


def nu_tilda_field(nu_tilda0: float, wall_patches: list[str], symmetry_planes: tuple[SymmetryPlane, ...] = ()) -> str:
    walls = _wall_patches_block(wall_patches, "type fixedValue;", "value uniform 0;")
    return f"""{_header("volScalarField", "nuTilda")}
dimensions [0 2 -1 0 0 0 0];
internalField uniform {nu_tilda0:.6g};

boundaryField
{{
{walls}
{_symmetry_block(symmetry_planes)}    farField
    {{
        type freestream;
        freestreamValue uniform {nu_tilda0:.6g};
    }}
}}
"""


def nut_field_sa(wall_patches: list[str], symmetry_planes: tuple[SymmetryPlane, ...] = ()) -> str:
    walls = _wall_patches_block(wall_patches, "type nutUSpaldingWallFunction;", "value uniform 0;")
    return f"""{_header("volScalarField", "nut")}
dimensions [0 2 -1 0 0 0 0];
internalField uniform 0;

boundaryField
{{
{walls}
{_symmetry_block(symmetry_planes)}    farField
    {{
        type freestream;
        freestreamValue uniform 0;
    }}
}}
"""
