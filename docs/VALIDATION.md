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

## Wind tunnel comparison (NASA TN D-4013 Arcas-Robin Short Model)

Measured subsonic wind tunnel data for the four-fin Arcas-Robin Short Model (`d = 0.0572 m`, `L = 1.04104 m`, `4.71d` tangent ogive nose, `12.49d` cylinder, `1.00d` boattail to `0.65d`) from Ferris (Langley, 1967) at Mach 0.60 (`Re = 9.8e6 / m`) is compared below with the RocketCFD analytical estimate and a coarse workstation `rhoSimpleFoam` check (`alpha = 2 deg`, Spalart-Allmaras, `227,575` cells):

| Source | Cd | Xcp (calibers / m) | Notes |
| :--- | :--- | :--- | :--- |
| NASA TN D-4013 wind tunnel | 0.305 (base-corr) / 0.260 (uncorr) | 13.65 cal / 0.781 m | Sting-mounted subsonic wind tunnel data |
| Analytical (Barrowman + DATCOM) | 0.33585 | 13.05 cal / 0.746 m | Evaluates instantaneously; within +10.1% Cd and -0.60 cal Xcp |
| Coarse `rhoSimpleFoam` (40 iters) | 0.4237 | Not converged | Terminated at 40 iters (`p` `1.08e-3`, `Ux` `1.06e-3`, `e` `4.94e-2`); 2 mm fin lift not yet converged |

## Analytical estimates

The Barrowman and DATCOM style estimates give a quick drag and centre of pressure figure for slender finned rockets at low angle of attack. The bands shown in the app are the expected agreement for that class of shape.

## Reference curves

Sphere and cylinder drag use digitized textbook curves. The thin-airfoil lift slope and the blunt-capsule drag model are closed-form approximations, while the Arcas-Robin entry uses published NASA TN D-4013 wind tunnel measurements.

## Bundled sample fixtures (Results tab)

The three sample cases in the Results tab (`subsonic_simplefoam`, `transonic_rhopimple`, `supersonic_rhocentral`) contain real OpenFOAM solver outputs generated with ESI OpenFOAM v2606 (`synthetic = false`):

| Sample ID | Solver | Mach | Cells | Logged steps | CFD Cd | Key final residual |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `subsonic_simplefoam` | `simpleFoam` | 0.25 | 86,164 | 80 | 0.31391 | `p` `1.8e-5` |
| `transonic_rhopimple` | `rhoPimpleFoam` | 0.85 | 133,877 | 135 steps | 0.89954 | `p` converged in fixture log |
| `supersonic_rhocentral` | `rhoCentralFoam` | 2.00 | 133,877 | 23 | 0.41562 | `rhoCentralFoam` transient log |

## Related Documentation

- [Project Overview](../README.md)
- [Theory](THEORY.md)
- [User Guide](USER_GUIDE.md)
- [OpenFOAM Installation](OPENFOAM_INSTALLATION.md)
