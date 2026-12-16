# Validation Status

This page states what has been checked and what has not. It is updated only with numbers from real runs.

## What is tested automatically

- Unit and integration tests cover geometry generation, atmosphere and gas properties, solver selection by Mach number, OpenFOAM dictionary generation, result parsing and the local web interface. The count is printed by the test run described in the [Developer Guide](DEVELOPMENT.md).
- A continuous integration job generates a subsonic case, meshes it and runs it in an OpenFOAM v2412 container on every change.

## Solver regime status

| Regime | Solver | Status |
| :--- | :--- | :--- |
| Mach below 0.3 | simpleFoam | See the table in the [Project Overview](../README.md) |
| Mach 0.3 to 0.8 | rhoSimpleFoam | Experimental |
| Mach 0.8 to 1.2 | rhoPimpleFoam | Experimental |
| Mach above 1.2 | rhoCentralFoam | Experimental |

Experimental means the generated case has not yet completed a run in continuous integration.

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
