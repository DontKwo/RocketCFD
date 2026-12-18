<p align="center">
  <img src="assets/logo.png" alt="RocketCFD Logo" width="240" />
</p>

# RocketCFD

**Turn a rocket shape into a ready-to-run OpenFOAM case.**

[![Release](https://img.shields.io/github/v/release/DontKwo/RocketCFD?style=flat-square)](https://github.com/DontKwo/RocketCFD/releases/latest) [![CI](https://img.shields.io/github/actions/workflow/status/DontKwo/RocketCFD/ci.yml?branch=main&style=flat-square)](https://github.com/DontKwo/RocketCFD/actions/workflows/ci.yml) [![License: MIT](https://img.shields.io/github/license/DontKwo/RocketCFD?style=flat-square)](LICENSE) ![Platforms](https://img.shields.io/badge/platforms-Windows%20%7C%20macOS%20%7C%20Linux%20%7C%20Android%20%7C%20Web-informational?style=flat-square)

A first CFD run on a rocket usually stalls on setup: which solver fits the Mach number, how fine the mesh must be at the wall, and a dozen OpenFOAM files to write by hand. RocketCFD builds all of that from a few dimensions, an STL/STEP file, or an OpenRocket `.ork` design, on your own computer, and shows a quick analytical drag and stability estimate beside it. Geometry, solver choice, charts and case export work with nothing else installed. Running the solver needs [ESI OpenFOAM v2412+ or Foundation v12](docs/OPENFOAM_INSTALLATION.md).

---

## Download

| Platform | Download | How to Install |
| :--- | :--- | :--- |
| **Windows** | [RocketCFD-Windows.zip](https://github.com/DontKwo/RocketCFD/releases/latest/download/RocketCFD-Windows.zip) | [Windows Install Steps](docs/INSTALLATION.md#windows) |
| **macOS** | [RocketCFD-macOS.zip](https://github.com/DontKwo/RocketCFD/releases/latest/download/RocketCFD-macOS.zip) | [macOS Install Steps](docs/INSTALLATION.md#macos) |
| **Linux** | [RocketCFD-Linux.tar.gz](https://github.com/DontKwo/RocketCFD/releases/latest/download/RocketCFD-Linux.tar.gz) | [Linux Install Steps](docs/INSTALLATION.md#linux) |
| **Android** | [RocketCFD-Android.apk](https://github.com/DontKwo/RocketCFD/releases/latest/download/RocketCFD-Android.apk) | [Android APK Guide](docs/APK_INSTALLATION.md) |
| **Web** | [Live Web App](https://dontkwo.github.io/RocketCFD/) | Runs directly in browser |

Browse release notes on [All Releases](https://github.com/DontKwo/RocketCFD/releases/latest).

---

## Screenshots

<p align="center">
  <img src="assets/screenshots/01_main.png" alt="RocketCFD main window with a 3D rocket coloured by pressure coefficient" width="760" />
</p>
<p align="center">
  <img src="assets/screenshots/02_solver.png" alt="Solver regime chart showing which OpenFOAM solver is chosen at each Mach number" width="760" />
</p>

---

## How to Use

1. Enter nose, body and fin dimensions, or import an STL, OBJ or PLY file.
2. Set altitude, speed and angle of attack. The app picks the solver and sizes the mesh.
3. Click **Export Case** to get a folder and zip with every OpenFOAM file and a run script.
4. Run it on your own OpenFOAM install or cluster, or start a sweep from the app through WSL2, Linux or Docker.

---

## Key Features

- Rocket builder (`conic`, `ogive`, `von_karman`, `lv_haack`) with a live 3D view, plus CAD and OpenRocket `.ork` import.
- Solver chosen by Mach number, with the first mesh layer sized for the wall resolution you pick.
- One-click export of a complete ESI OpenFOAM v2412 or Foundation v12 case with run and clean scripts.
- One-click Mach 0.3-2.0 drag-curve sweep and JSON project save/reload.
- Quick drag and centre of pressure estimate (Barrowman and DATCOM style) next to every result.
- Honest status: each solver setup is marked as proven by an automated real run or Experimental, with published wind-tunnel validation. See [Validation Status](docs/VALIDATION.md).

---

## How It Compares

| | RocketCFD | OpenRocket | RASAero II | SimScale |
| :--- | :--- | :--- | :--- | :--- |
| Method | Analytical estimate plus OpenFOAM CFD cases | Analytical plus flight simulation | Analytical plus flight simulation | Cloud CFD |
| Runs on | Your computer | Your computer | Your computer | Vendor cloud, account needed |
| Source code | Open (MIT) | Open | Closed, free download | Closed |
| Flight simulation | No | Yes | Yes | No |
| Writes OpenFOAM cases | Yes | No | No | No |

Checked against each project's own documentation on 2026-12-15.

---

## Documentation

### User Documentation
- [User Guide](docs/USER_GUIDE.md)
- [Desktop Installation Guide](docs/INSTALLATION.md)
- [OpenFOAM Installation](docs/OPENFOAM_INSTALLATION.md)
- [Frequently Asked Questions](docs/FAQ.md)

### Developer Documentation
- [Developer Guide](docs/DEVELOPMENT.md)
- [Developer uv Installation](docs/UV_INSTALLATION.md)
- [Contributing](CONTRIBUTING.md)
- [Changelog](CHANGELOG.md)

### AI & Technical Documentation
- [AI Agent Rules](AGENTS.md)
- [Theory](docs/THEORY.md)
- [Validation Status](docs/VALIDATION.md)

### Legal & Security Policies
- [Security Policy](SECURITY.md)
- [Third-Party Notices](THIRD_PARTY_NOTICES.md)
- [MIT License](LICENSE)

### Related Project
- [RocketSizer](https://github.com/DontKwo/RocketSizer): size a launch vehicle before you shape it.

---

## Acknowledgement

Free and open source. If you use this code in a project, or build on a modified version, a credit to [DontKwo on GitHub](https://github.com/DontKwo) is much appreciated.

---

## Safety & Disclaimers

- **Official `main` Releases Only**: Download executables strictly from `DontKwo/RocketCFD` (`main` / official [Releases](https://github.com/DontKwo/RocketCFD/releases/latest)). Do **not** download forked releases unless you have verified the source code yourself; only official `main` releases are maintained by the author.
- **OS Security Prompt Discretion**: Independent builds may trigger Windows SmartScreen or macOS Gatekeeper warnings. Review the [Desktop Installation Guide](docs/INSTALLATION.md) and bypass security prompts strictly at your own discretion.
- **AS-IS & Engineering Notice**: Provided "AS IS" under the [MIT License](LICENSE), without warranty of any kind. CFD outputs and OpenFOAM configurations are engineering estimates, not certified flight-safety approvals.
