"""Parametric rocket-part geometry generators (body tube, nosecone, fin, boattail) for
quick comparative studies, without needing an external CAD tool for a first pass.

Parts are assembled by concatenation, not a boolean union, so seams between parts are
open surfaces before running through geometry.ensure_watertight before meshing.
"""
from __future__ import annotations

import numpy as np
import trimesh

DEFAULT_SEGMENTS = 48

NOSECONE_CONIC = "conic"
NOSECONE_OGIVE = "ogive"
NOSECONE_VON_KARMAN = "von_karman"
NOSECONE_LV_HAACK = "lv_haack"
NOSECONE_SHAPES = (NOSECONE_CONIC, NOSECONE_OGIVE, NOSECONE_VON_KARMAN, NOSECONE_LV_HAACK)


def _surface_of_revolution(axial: np.ndarray, radius: np.ndarray, segments: int = DEFAULT_SEGMENTS) -> trimesh.Trimesh:
    """Revolves a radius(axial) profile about the +X axis into a triangulated shell."""
    theta = np.linspace(0.0, 2.0 * np.pi, segments, endpoint=False)
    cos_t, sin_t = np.cos(theta), np.sin(theta)

    n_rings = len(axial)
    grid = np.empty((n_rings, segments, 3), dtype=np.float64)
    grid[:, :, 0] = axial[:, None]
    grid[:, :, 1] = radius[:, None] * cos_t[None, :]
    grid[:, :, 2] = radius[:, None] * sin_t[None, :]
    vertices = grid.reshape(-1, 3)

    ring_idx = np.arange(n_rings - 1, dtype=np.int64)[:, None] * segments
    seg_idx = np.arange(segments, dtype=np.int64)[None, :]
    seg_next = (seg_idx + 1) % segments
    a = ring_idx + seg_idx
    b = ring_idx + seg_next
    c = ring_idx + segments + seg_next
    d = ring_idx + segments + seg_idx

    face_chunks: list[np.ndarray] = []
    upper_mask = radius[:-1] > 1e-9
    lower_mask = radius[1:] > 1e-9
    if np.any(upper_mask):
        face_chunks.append(np.stack([a[upper_mask], b[upper_mask], c[upper_mask]], axis=-1).reshape(-1, 3))
    if np.any(lower_mask):
        face_chunks.append(np.stack([a[lower_mask], c[lower_mask], d[lower_mask]], axis=-1).reshape(-1, 3))
    faces = np.vstack(face_chunks) if face_chunks else np.empty((0, 3), dtype=np.int64)
    return trimesh.Trimesh(vertices=vertices, faces=faces, process=True)


def body_tube(length: float, diameter: float, segments: int = DEFAULT_SEGMENTS) -> trimesh.Trimesh:
    radius = diameter / 2.0
    axial = np.array([0.0, length])
    return _surface_of_revolution(axial, np.array([radius, radius]), segments)


def boattail(length: float, forward_diameter: float, aft_diameter: float, segments: int = DEFAULT_SEGMENTS) -> trimesh.Trimesh:
    axial = np.array([0.0, length])
    radius = np.array([forward_diameter / 2.0, aft_diameter / 2.0])
    return _surface_of_revolution(axial, radius, segments)


def _nosecone_profile(length: float, base_radius: float, shape: str, n_points: int) -> tuple[np.ndarray, np.ndarray]:
    x = np.linspace(0.0, length, n_points)
    if shape == NOSECONE_CONIC:
        r = base_radius * (x / length)
    elif shape == NOSECONE_OGIVE:
        # Tangent-ogive profile: R = rho*sin(theta_at_x); rho is the ogive radius solved
        # from base_radius/length so the profile meets the base radius at x=length.
        rho = (base_radius**2 + length**2) / (2.0 * base_radius)
        r = np.sqrt(np.maximum(rho**2 - (length - x) ** 2, 0.0)) + base_radius - rho
    elif shape == NOSECONE_VON_KARMAN:
        theta = np.arccos(1.0 - 2.0 * x / length)
        r = base_radius * np.sqrt((theta - np.sin(2.0 * theta) / 2.0) / np.pi)
    elif shape == NOSECONE_LV_HAACK:
        theta = np.arccos(1.0 - 2.0 * x / length)
        haack_term = theta - np.sin(2.0 * theta) / 2.0 + (1.0 / 3.0) * (np.sin(theta) ** 3)
        r = base_radius * np.sqrt(np.maximum(haack_term, 0.0) / np.pi)
    else:
        raise ValueError(f"Unknown nosecone shape '{shape}'; choose one of {NOSECONE_SHAPES}")
    r = np.clip(r, 0.0, base_radius)
    r[0] = 0.0
    return x, r


def nosecone(length: float, base_diameter: float, shape: str = NOSECONE_OGIVE, segments: int = DEFAULT_SEGMENTS, n_points: int = 40) -> trimesh.Trimesh:
    axial, radius = _nosecone_profile(length, base_diameter / 2.0, shape, n_points)
    return _surface_of_revolution(axial, radius, segments)


_FIN_FACES = np.array(
    [
        [0, 2, 1],
        [0, 3, 2],
        [4, 5, 6],
        [4, 6, 7],
        [0, 1, 5],
        [0, 5, 4],
        [1, 2, 6],
        [1, 6, 5],
        [2, 3, 7],
        [2, 7, 6],
        [3, 0, 4],
        [3, 4, 7],
    ],
    dtype=np.int64,
)


def trapezoidal_fin(root_chord: float, tip_chord: float, span: float, sweep_distance: float, thickness: float) -> trimesh.Trimesh:
    """Build closed extruded trapezoidal fin prism directly without Shapely/earcut overhead."""
    hz = thickness / 2.0
    x_tip_aft = sweep_distance + tip_chord
    vertices = np.array(
        [
            [0.0, 0.0, -hz],
            [root_chord, 0.0, -hz],
            [x_tip_aft, span, -hz],
            [sweep_distance, span, -hz],
            [0.0, 0.0, hz],
            [root_chord, 0.0, hz],
            [x_tip_aft, span, hz],
            [sweep_distance, span, hz],
        ],
        dtype=np.float64,
    )
    return trimesh.Trimesh(vertices=vertices, faces=_FIN_FACES, process=False)


REGION_NOSECONE = "nosecone"
REGION_BODY_TUBE = "body_tube"
REGION_FIN = "fin"
REGION_BOATTAIL = "boattail"


def _append_aft_cap(mesh: trimesh.Trimesh) -> trimesh.Trimesh:
    """Close the open +X aft ring of a revolved shell with an outward (+X) planar disk."""
    verts = np.asarray(mesh.vertices, dtype=np.float64)
    faces = np.asarray(mesh.faces, dtype=np.int64)
    max_x = float(verts[:, 0].max())
    ring_indices = np.where(np.isclose(verts[:, 0], max_x, atol=1e-9))[0]
    radii = np.hypot(verts[ring_indices, 1], verts[ring_indices, 2])
    ring_indices = ring_indices[radii > 1e-9]
    if len(ring_indices) < 3:
        return mesh
    angles = np.arctan2(verts[ring_indices, 2], verts[ring_indices, 1])
    ordered = ring_indices[np.argsort(angles)]
    center_idx = len(verts)
    new_verts = np.vstack([verts, np.array([[max_x, 0.0, 0.0]], dtype=np.float64)])
    cap_faces = np.array(
        [[center_idx, int(ordered[i]), int(ordered[(i + 1) % len(ordered)])] for i in range(len(ordered))],
        dtype=np.int64,
    )
    new_faces = np.vstack([faces, cap_faces])
    return trimesh.Trimesh(vertices=new_verts, faces=new_faces, process=False)


def _assemble_parts(
    nosecone_mesh: trimesh.Trimesh,
    body_tube_mesh: trimesh.Trimesh,
    fins: list[trimesh.Trimesh] | None,
    boattail_mesh: trimesh.Trimesh | None,
) -> list[tuple[trimesh.Trimesh, str]]:
    """Places nosecone at x=0, body tube immediately aft of it, fins at the aft end of the
    body tube (evenly spaced about the axis), and an optional boattail aft of the body
    tube. Returns each placed part paired with its region name, in concatenation order."""
    nose_length = float(nosecone_mesh.bounds[1][0])
    parts: list[tuple[trimesh.Trimesh, str]] = [(nosecone_mesh, REGION_NOSECONE)]

    body = body_tube_mesh.copy()
    body.apply_translation([nose_length, 0.0, 0.0])
    body_length = float(body_tube_mesh.bounds[1][0])
    if boattail_mesh is None:
        body = _append_aft_cap(body)
    parts.append((body, REGION_BODY_TUBE))

    if fins:
        fin_x = nose_length + body_length - float(fins[0].bounds[1][0])
        n_fins = len(fins)
        for i, fin in enumerate(fins):
            angle = 2.0 * np.pi * i / n_fins
            rotated = fin.copy()
            rotated.apply_transform(trimesh.transformations.rotation_matrix(angle, [1.0, 0.0, 0.0]))
            rotated.apply_translation([fin_x, 0.0, 0.0])
            parts.append((rotated, REGION_FIN))

    if boattail_mesh is not None:
        tail = boattail_mesh.copy()
        tail.apply_translation([nose_length + body_length, 0.0, 0.0])
        tail = _append_aft_cap(tail)
        parts.append((tail, REGION_BOATTAIL))

    return parts


def assemble_rocket(
    nosecone_mesh: trimesh.Trimesh,
    body_tube_mesh: trimesh.Trimesh,
    fins: list[trimesh.Trimesh] | None = None,
    boattail_mesh: trimesh.Trimesh | None = None,
) -> trimesh.Trimesh:
    """Returns the concatenated (non-boolean-unioned) rocket assembly, with no per-part
    region labels; see assemble_rocket_labeled for the labeled variant used by
    feature-specific mesh refinement."""
    parts = [mesh for mesh, _region in _assemble_parts(nosecone_mesh, body_tube_mesh, fins, boattail_mesh)]
    combined = trimesh.util.concatenate(parts)
    combined.merge_vertices()
    return combined


def assemble_rocket_labeled(
    nosecone_mesh: trimesh.Trimesh,
    body_tube_mesh: trimesh.Trimesh,
    fins: list[trimesh.Trimesh] | None = None,
    boattail_mesh: trimesh.Trimesh | None = None,
) -> tuple[trimesh.Trimesh, np.ndarray]:
    """Same placement as assemble_rocket, but also returns a per-face region-name array
    (REGION_NOSECONE/REGION_BODY_TUBE/REGION_FIN/REGION_BOATTAIL) so snappyHexMesh can
    apply a different refinement level to each part (see
    openfoam.templates.snappy_hex_mesh_dict's feature_refinement argument)."""
    parts = _assemble_parts(nosecone_mesh, body_tube_mesh, fins, boattail_mesh)
    face_regions = np.concatenate([np.full(len(mesh.faces), region, dtype=object) for mesh, region in parts])
    combined = trimesh.util.concatenate([mesh for mesh, _region in parts])
    combined.merge_vertices()
    return combined, face_regions
