# RocketCFD User Guide

Welcome to RocketCFD Studio, an offline 3D rocket aerodynamics, OpenFOAM case generation, and sweep automation desktop application.

## 1. Launching the Application

Download the standalone desktop executable from [RocketCFD Latest Releases](https://github.com/DontKwo/RocketCFD/releases/latest) and follow the [Desktop Installation Guide](INSTALLATION.md) for Windows, macOS, or Linux.

*(Optional)* For running full live 3D OpenFOAM solves locally or via WSL2/Docker, follow the [OpenFOAM Installation Guide](OPENFOAM_INSTALLATION.md). Developers running from source can follow the [Developer Guide](DEVELOPMENT.md).

## 2. Geometry & CAD Import

Use the **Rocket Geometry** card in the left panel:
- **Parametric Rocket**: Configure nosecone shape (`conic`, `ogive`, `von_karman`, `lv_haack`), nose length, body length, diameter, fin count, and fin span, then click **Build Geometry**.
- **Import STL / OBJ / STEP**: Switch **Geometry Source** to **Import STL / OBJ / STEP**, select your mesh file, choose source **Units** (`m`, `mm`, `cm`, `in`, `ft`), set **Scale** and **Rot X / Y / Z (deg)**, and click **Import & Transform**.
- **Import OpenRocket (.ork)**: Switch **Geometry Source** to **Import OpenRocket (.ork)** and load a `.ork` XML/archive to populate nose, body tube, transition boattail, and trapezoidal fin dimensions automatically.
- **Save / Open Project**: Use **Save Project** and **Open Project** in the top bar to store and reload all three control cards as `rocketcfd.project.v1` JSON.
- Inspect the assembled triangle panel mesh interactively inside the **3D Viewport** tab using orbit (`drag` or `Arrow` keys), zoom (`scroll` or `+`/`-`), pan (`right-drag`), and surface shading modes (**Modified-Newtonian Cp**, **Solid Lit Aerospace**, **Triangular Mesh Wireframe**, and **Axial Station Gradient**).

## 3. Flight Setup & OpenFOAM Export

Use the **Flight & Solver Setup** card:
1. Enter **Altitude (m)**, **Velocity (m/s)**, **Alpha (deg)**, and **Mesh Preset** (`Coarse`, `Medium`, `Fine`).
2. Click **Evaluate Solver** to compute 1976 US Standard Atmosphere properties, Flight Mach, selected OpenFOAM solver (`simpleFoam` through `rhoCentralFoam`), dynamic pressure, and target $y^+$ boundary layer sizing.
3. Click **Export Case** to generate `0/`, `constant/triSurface/`, and `system/` dictionaries on disk and preview generated file paths.
4. Switch between **2D Engineering Views** and **Solver Regime Envelope** to inspect dimensioned drawings and altitude regime curves.

## 4. Live Sweeps, Residuals & TACC HPC

1. In **OpenFOAM Runner**, select your backend (**Windows WSL2**, **Native Linux**, or **Docker (OpenFOAM 2412)**), CPU core count, velocity list, and alpha list.
2. Click **Run Sweep** to execute asynchronous OpenFOAM jobs, monitor live log output and residual convergence curves, and inspect aerodynamic force tables under **Residuals & Results** (or import existing OpenFOAM folders and export CSV results).
3. Under **Validation & HPC**, run benchmark validation comparisons or enter your cluster host, allocation, and MPI launcher (`srun` or `ibrun`) to generate ready-to-submit SLURM batch scripts.

## Export a runnable case

Click **Export Case** to generate a standalone ESI OpenFOAM v2412 directory and `.zip` archive under your `RocketCFD/exports` folder. The interface displays the full folder path with a **Copy path** action and a **Download zip** link. Run the exported case by sourcing the OpenFOAM v2412 bashrc, changing into the folder, and running `./Allrun`. An empty `case.foam` marker is included so you can open results directly in ParaView.

## Drag curve export

The drag curve file has two columns, Mach number and drag coefficient, with no header. RocketPy reads this layout for power-off drag. The **Export Drag Curve CSV** button becomes active after a live sweep or imported OpenFOAM case.

## Runner settings

Expand **Runner settings** inside the **OpenFOAM Runner** card to configure six fields persisted locally across reloads:

- OpenFOAM bashrc path (`auto-detect` when blank)
- WSL distro (`default distro` when blank, shown when Backend is Windows WSL2)
- Docker image (`microfluidica/openfoam:2412`, shown when Backend is Docker)
- Case folder (`~/rocketcfd-openfoam-cases` when blank)
- OpenFOAM Dialect (`esi` for ESI v2412+ or `foundation` for OpenFOAM Foundation v12+)
- Turbulence model (`kOmegaSST` or `SpalartAllmaras`)
- Max iterations (`10` to `100000`, default `1000`)

Use **Mach 0.3-2.0 Drag Curve Sweep** in **OpenFOAM Runner** to auto-fill velocities from Mach `0.3` to `2.0` at the selected altitude (`alpha = 0 deg`), execute the sweep, and download `drag_curve_mach_cd.csv` automatically when finished.

## Worked Example: 4-Inch Rocket at Mach 0.8

1. **Rocket Geometry**: Set nosecone shape `ogive`, nose length `0.35 m`, body length `1.15 m`, diameter `0.1016 m` (`4 in`), `4` fins (`0.095 m` span, `0.18 m` root chord, `0.08 m` tip chord, `0.07 m` sweep), and boattail `0.10 m` tapering to `0.076 m` (total length `1.60 m`, frontal area `0.008107 m^2`). Click **Build Geometry**.
2. **Flight & Solver Setup**: Set altitude `0 m` (`T = 288.15 K`, `rho = 1.2250 kg/m^3`), velocity `272.2 m/s` (`Mach 0.80`), alpha `0.0 deg`, and mesh preset `Coarse`. Click **Evaluate Solver**: RocketCFD selects transient compressible `rhoPimpleFoam` and reports an analytical transonic drag estimate of `Cd = 0.28425`.
3. **Exported Case**: Click **Export Case** to write `0.orig/`, `constant/triSurface/body.stl`, `system/blockMeshDict`, `system/surfaceFeatureExtractDict`, `system/snappyHexMeshDict`, `system/controlDict`, `system/fvSchemes`, `system/fvSolution`, `rocketcfd_manifest.json`, `Allrun`, `Allclean`, and `case.foam`.
4. **Timed Solver Run & Result**: Run across 4 MPI cores in WSL2 ESI OpenFOAM v2606 on a `12th Gen Intel(R) Core(TM) i5-1235U` CPU (`152,772` cells, `Mesh OK`, `flow_through_times = 0.015`):
   - **Mesh generation** (`blockMesh`, `surfaceFeatureExtract`, 4-core `snappyHexMesh`, `reconstructParMesh`, `checkMesh`): `< 45 s` wall time.
   - **Solver execution** (`rhoPimpleFoam`, startup transient through `7.58e-5 s`, final residuals `p = 1.26e-8`, `Ux = 3.97e-9`, `continuity = 3.60e-9`): `~312 s` CPU execution time (`force.dat` axial force `557.2 N`, startup transient `Cd = 1.514`; run `>= 2` flow-through times for converged steady drag near analytical `Cd = 0.284`).

## Related Documentation

- [Project Overview](../README.md)
- [Desktop Installation Guide](INSTALLATION.md)
- [OpenFOAM Installation Guide](OPENFOAM_INSTALLATION.md)
- [Frequently Asked Questions](FAQ.md)
- [Theoretical Background](THEORY.md)
- [Validation Traceability](VALIDATION.md)
- [Developer Guide](DEVELOPMENT.md)
- [Security Policy](../SECURITY.md)
