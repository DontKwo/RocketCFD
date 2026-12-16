# Third-Party Notices

RocketCFD is licensed under the [MIT License](LICENSE) (`Copyright (c) 2026 DontKwo`).

## Open-Source Dependencies

| Component | License | Notes |
| :--- | :--- | :--- |
| **NumPy** | `BSD-3-Clause` | Array numerics and vector geometry math. |
| **SciPy** | `BSD-3-Clause` | Scientific interpolation and numerical routines. |
| **Matplotlib** | `PSF-based` | Engineering profile and regime charts rendered cleanly for the Studio UI. |
| **Trimesh** | `MIT` | Triangular mesh loading, repair, and parametric assembly. |
| **mapbox-earcut** | `ISC` | Triangulated polygon ear-clipping (`2.1.0`). |
| **Pillow** | `MIT-CMU` | Image loading and PNG generation (`12.3.0`). |
| **PyMeshFix** | `GPL-3.0 (wheel LICENSE file; PyPI classifier says AGPL v3)` | Optional extra `repair`. Not installed by default. Not included in release binaries. |
| **PyVista** | `MIT` | Optional extra `repair`. Not installed by default. Not included in release binaries. |
| **VTK** | `BSD` | Transitive dependency of PyVista in optional extra `repair`. Not installed by default. Not included in release binaries. |
| **Shapely** | `BSD-3-Clause` | Planar fin extrusion polygons. |
| **NetworkX** | `BSD-3-Clause` | Dependency ordering utilities. |
| **Pint** | `BSD-3-Clause` | Physical unit conversions. |
| **Three.js** | `MIT` | Embedded interactive WebGL 3D mesh, Cp surface, and orbit viewport (`OrbitControls`). |
| **Requests** | `Apache-2.0` | Optional remote deployment HTTP client. |
| **OpenFOAM (Optional Runtime Solver)** | `GPL-3.0` | External CFD solver suite installed separately by users; see the [OpenFOAM Installation Guide](docs/OPENFOAM_INSTALLATION.md). |

## Related Documentation

- [Project Overview](README.md)
- [License](LICENSE)
- [Security Policy](SECURITY.md)
- [OpenFOAM Installation Guide](docs/OPENFOAM_INSTALLATION.md)
