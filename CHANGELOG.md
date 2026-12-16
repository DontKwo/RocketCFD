# Changelog

## [0.2.0] - 2026-12-15

### Added
- Export of a self-contained OpenFOAM v2412 case folder and zip with run and clean scripts.
- Drag curve CSV export (Mach, Cd).
- Runner settings for the OpenFOAM path, WSL distro, Docker image, case folder, turbulence model and iterations.
- A continuous integration job that meshes and runs a generated case in an OpenFOAM v2412 container.
- Release checksums and a software bill of materials.

### Changed
- Labelled the demo dataset synthetic across the interface and docs.
- Moved mesh repair with PyMeshFix into the optional repair extra and excluded it from release downloads.
- Added Experimental labels to solver setups that await a real container pass.
- Generalized SLURM script generation across clusters (`srun` and `ibrun`).

### Fixed
- Feature extraction uses the ESI utility and dictionary names (`surfaceFeatureExtract`).
- Named-column force parsing reads `total_x`/`total_y`/`total_z` separately from pressure and viscous columns.
- Transient cases compute end time from flow-through time.
- Theme choice persists across reloads and updates charts and 3D viewport colors.

### Security
- Local server enforces loopback Host/Origin checks, Content-Type validation, and a 64 MiB body limit.
- Runner settings validate paths and image/distro names and quote values at shell sinks.

## [0.1.2] - 2026-11-28

Earlier releases. See the release page for assets.

## Related Documentation

- [Project Overview](README.md)
