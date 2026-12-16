# Validation Status

This page states what has been checked and what has not. It is updated only with numbers from real runs.

## First real run

Recorded from ESI OpenFOAM v2412 (`microfluidica/openfoam:2412`) continuous integration run on 2026-12-16 across the default three-fin rocket (`Allrun` bundle included):

| Solver | Mach | Cells | CFD Cd | Analytical Cd | Key final residuals | Status |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| simpleFoam | 0.2939 | 117,600 | 0.24327 | 0.25008 | `p` `2.08e-6`, `Ux` `8.97e-6`, `continuity` `4.70e-6` | Runs in continuous integration |
| rhoSimpleFoam | 0.5877 | 117,600 | 0.28882 | 0.245 | `p` `2.43e-6`, `Ux` `1.96e-5`, `e` `4.83e-4` | Runs in continuous integration |
| rhoPimpleFoam | 0.9404 | 117,600 | 0.45241 | 0.32117 | `p` `9.59e-8`, `Ux` `1.90e-4`, `e` `4.94e-5` | Runs in continuous integration |
| rhoCentralFoam | 1.9983 | 134,848 | 0.24271 | 0.27181 | `Ux` `1.29e-6`, `e` `3.24e-7`, `rho` `0.0` | Runs in continuous integration |

## What is tested automatically

- Unit and integration tests cover geometry generation, atmosphere and gas properties, solver selection by Mach number, OpenFOAM dictionary generation, result parsing and the local web interface. The count is printed by the test run described in the [Developer Guide](DEVELOPMENT.md).
- A continuous integration job generates cases across all four flow regimes (`simpleFoam`, `rhoSimpleFoam`, `rhoPimpleFoam`, `rhoCentralFoam`), meshes them, solves them in an OpenFOAM v2412 container, and runs each exported `Allrun` bundle on every change.

## Solver regime status

| Regime | Solver | Status |
| :--- | :--- | :--- |
| Mach below 0.3 | simpleFoam | Runs in continuous integration |
| Mach 0.3 to 0.8 | rhoSimpleFoam | Runs in continuous integration |
| Mach 0.8 to 1.2 | rhoPimpleFoam | Runs in continuous integration |
| Mach above 1.2 | rhoCentralFoam | Runs in continuous integration |

Any solver not listed in `VERIFIED_SOLVERS` is marked Experimental in the app until it completes a run in continuous integration.

## Analytical estimates

The Barrowman and DATCOM style estimates give a quick drag and centre of pressure figure for slender finned rockets at low angle of attack. The bands shown in the app are the expected agreement for that class of shape. They are not measured error bars. No band has been validated against wind tunnel data in this project.

## Reference curves

Sphere and cylinder drag use digitized textbook curves. The thin-airfoil lift slope and the blunt-capsule drag model are closed-form approximations, not tabulated measurements.

## Demo dataset

The demo dataset in the Results tab is synthetic: the analytical estimate multiplied by a fixed factor. It exists to show the interface. It is not solver output.

## Related Documentation

- [Project Overview](../README.md)
- [Theory](THEORY.md)
- [User Guide](USER_GUIDE.md)
- [OpenFOAM Installation](OPENFOAM_INSTALLATION.md)
