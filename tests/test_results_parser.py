"""Parsing OpenFOAM forces/moment.dat files and solver logs into numpy arrays, covering
both split (force.dat + moment.dat) and combined (single forces.dat) file layouts."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from rocketcfd.openfoam.results_parser import (
    CONTINUITY_FIELD,
    find_forces_file,
    find_surface_sample_file,
    parse_force_components,
    parse_forces_dat,
    parse_forces_series,
    parse_residual_history,
    parse_u_field,
)

SPLIT_FORCE_ROW = "0.1 (1 2 3) (0.1 0.2 0.3)\n0.2 (1.5 2.5 3.5) (0.15 0.25 0.35)\n"
SPLIT_MOMENT_ROW = "0.1 (0.01 0.02 0.03) (0.001 0.002 0.003)\n0.2 (0.02 0.03 0.04) (0.002 0.003 0.004)\n"
COMBINED_ROW = "0.1 (1 2 3) (0.1 0.2 0.3) (0.01 0.02 0.03) (0.001 0.002 0.003)\n"


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def test_parse_forces_dat_sums_split_force_and_moment_files(tmp_path: Path) -> None:
    force_path = _write(tmp_path / "force.dat", SPLIT_FORCE_ROW)
    _write(tmp_path / "moment.dat", SPLIT_MOMENT_ROW)
    force, moment = parse_forces_dat(force_path)
    assert force == pytest.approx([1.5 + 0.15, 2.5 + 0.25, 3.5 + 0.35])
    assert moment == pytest.approx([0.02 + 0.002, 0.03 + 0.003, 0.04 + 0.004])


def test_parse_forces_dat_combined_file_splits_force_and_moment_halves(tmp_path: Path) -> None:
    path = _write(tmp_path / "forces.dat", COMBINED_ROW)
    force, moment = parse_forces_dat(path)
    assert force == pytest.approx([1.0 + 0.1, 2.0 + 0.2, 3.0 + 0.3])
    assert moment == pytest.approx([0.01 + 0.001, 0.02 + 0.002, 0.03 + 0.003])


def test_parse_forces_dat_raises_when_no_data_rows(tmp_path: Path) -> None:
    path = _write(tmp_path / "forces.dat", "# just a header\n")
    with pytest.raises(ValueError, match="no force data rows"):
        parse_forces_dat(path)


def test_parse_forces_dat_raises_when_split_files_have_no_rows(tmp_path: Path) -> None:
    force_path = _write(tmp_path / "force.dat", "# header only\n")
    _write(tmp_path / "moment.dat", "# header only\n")
    with pytest.raises(ValueError, match="no force/moment data rows"):
        parse_forces_dat(force_path)


def test_parse_forces_series_returns_every_row_split_format(tmp_path: Path) -> None:
    force_path = _write(tmp_path / "force.dat", SPLIT_FORCE_ROW)
    _write(tmp_path / "moment.dat", SPLIT_MOMENT_ROW)
    time, force, moment = parse_forces_series(force_path)
    assert time.tolist() == [0.1, 0.2]
    assert force.shape == (2, 3)
    assert moment.shape == (2, 3)


def test_parse_forces_series_combined_format(tmp_path: Path) -> None:
    path = _write(tmp_path / "forces.dat", COMBINED_ROW)
    time, force, moment = parse_forces_series(path)
    assert time.tolist() == [0.1]
    assert force.shape == (1, 3)
    assert moment.shape == (1, 3)


def test_find_forces_file_prefers_latest_time_directory(tmp_path: Path) -> None:
    forces_dir = tmp_path / "postProcessing" / "forces1"
    _write(forces_dir / "0.1" / "force.dat", SPLIT_FORCE_ROW)
    latest = _write(forces_dir / "0.2" / "force.dat", SPLIT_FORCE_ROW)
    found = find_forces_file(tmp_path)
    assert found == latest


def test_find_forces_file_raises_when_missing(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        find_forces_file(tmp_path)


def test_find_surface_sample_file_returns_none_when_absent(tmp_path: Path) -> None:
    assert find_surface_sample_file(tmp_path) is None


def test_find_surface_sample_file_returns_latest_by_time(tmp_path: Path) -> None:
    samples_dir = tmp_path / "postProcessing" / "surfaceSample"
    _write(samples_dir / "50" / "body.vtk", "")
    latest = _write(samples_dir / "100" / "body.vtk", "")
    assert find_surface_sample_file(tmp_path) == latest


def test_parse_u_field_reads_internal_field_vector(tmp_path: Path) -> None:
    _write(tmp_path / "0" / "U", "internalField   uniform (10 0.5 0);\n")
    assert parse_u_field(tmp_path).tolist() == pytest.approx([10.0, 0.5, 0.0])


def test_parse_u_field_raises_when_not_found(tmp_path: Path) -> None:
    _write(tmp_path / "0" / "U", "no vector here\n")
    with pytest.raises(ValueError, match="no internalField"):
        parse_u_field(tmp_path)


def test_parse_residual_history_tracks_fields_and_continuity(tmp_path: Path) -> None:
    log = _write(
        tmp_path / "log.simpleFoam",
        "Time = 1\n"
        "Solving for Ux, Initial residual = 0.5, Final residual = 0.1, No Iterations 3\n"
        "Solving for p, Initial residual = 0.3, Final residual = 0.05, No Iterations 5\n"
        "time step continuity errors : sum local = 1e-05, global = -2e-06, cumulative = 3e-06\n"
        "Time = 2\n"
        "Solving for Ux, Initial residual = 0.1, Final residual = 0.01, No Iterations 2\n",
    )
    history = parse_residual_history(log)
    assert set(history.keys()) == {"Ux", "p", CONTINUITY_FIELD}
    ux_time, ux_values = history["Ux"]
    assert ux_time.tolist() == [1.0, 2.0]
    assert ux_values.tolist() == pytest.approx([0.5, 0.1])
    _continuity_time, continuity_values = history[CONTINUITY_FIELD]
    assert continuity_values.tolist() == pytest.approx([3e-06])


def test_parse_residual_history_empty_log_returns_empty_dict(tmp_path: Path) -> None:
    log = _write(tmp_path / "log.simpleFoam", "nothing useful here\n")
    assert parse_residual_history(log) == {}


def test_parse_esi_v2412_named_header_force_dat(tmp_path: Path) -> None:
    """Read named total_x/total_y/total_z columns without double-counting pressure and viscous."""
    fixture = Path(__file__).resolve().parent / "fixtures" / "esi_v2412_force.dat"
    force, _moment = parse_forces_dat(fixture)
    expected = [-17.581247, 5.2605832, -3.7021609]
    assert force.tolist() == pytest.approx(expected)

    total_vec, press_vec, visc_vec = parse_force_components(fixture)
    assert total_vec.tolist() == pytest.approx(expected)
    assert (press_vec + visc_vec).tolist() == pytest.approx(total_vec.tolist(), rel=1e-6, abs=1e-6)

    times, force_series, _moment_series = parse_forces_series(fixture)
    assert len(times) == 8
    assert force_series.shape == (8, 3)

    short_path = _write(
        tmp_path / "short_force.dat",
        "# Time\ttotal_x\ttotal_y\ttotal_z\tpressure_x\tpressure_y\tpressure_z\tviscous_x\tviscous_y\tviscous_z\n"
        "1\t1.2\t0.0\n",
    )
    with pytest.raises(ValueError):
        parse_forces_dat(short_path)

    empty_path = _write(
        tmp_path / "empty_force.dat",
        "# Time\ttotal_x\ttotal_y\ttotal_z\n",
    )
    with pytest.raises(ValueError):
        parse_forces_dat(empty_path)
    with pytest.raises(ValueError):
        parse_force_components(empty_path)


def test_parse_esi_v2412_with_named_and_legacy_moment_files(tmp_path: Path) -> None:
    """Cover named-column and legacy moment.dat branches plus missing-column errors."""
    named_case = tmp_path / "named_moment"
    f_path = _write(
        named_case / "force.dat",
        "# Time\ttotal_x\ttotal_y\ttotal_z\tpressure_x\tpressure_y\tpressure_z\tviscous_x\tviscous_y\tviscous_z\n"
        "1\t10.0\t0.0\t1.0\t8.0\t0.0\t0.9\t2.0\t0.0\t0.1\n"
        "2\t12.0\t0.0\t2.0\t9.0\t0.0\t1.8\t3.0\t0.0\t0.2\n",
    )
    _write(
        named_case / "moment.dat",
        "# Time\ttotal_x\ttotal_y\ttotal_z\n"
        "1\t0.1\t0.2\t0.3\n"
        "2\t0.4\t0.5\t0.6\n",
    )
    force, moment = parse_forces_dat(f_path)
    assert force.tolist() == pytest.approx([12.0, 0.0, 2.0])
    assert moment.tolist() == pytest.approx([0.4, 0.5, 0.6])
    times, force_s, moment_s = parse_forces_series(f_path)
    assert times.tolist() == [1.0, 2.0]
    assert force_s.shape == (2, 3)
    assert moment_s[-1].tolist() == pytest.approx([0.4, 0.5, 0.6])

    legacy_moment_case = tmp_path / "legacy_moment"
    f_leg = _write(
        legacy_moment_case / "force.dat",
        "# Time\ttotal_x\ttotal_y\ttotal_z\n1\t5.0\t0.0\t0.0\n",
    )
    _write(legacy_moment_case / "moment.dat", "1 (0.1 0.2 0.3) (0.01 0.02 0.03)\n")
    force_l, moment_l = parse_forces_dat(f_leg)
    assert force_l.tolist() == pytest.approx([5.0, 0.0, 0.0])
    assert moment_l.tolist() == pytest.approx([0.11, 0.22, 0.33])
    _t_l, _f_sl, m_sl = parse_forces_series(f_leg)
    assert m_sl[0].tolist() == pytest.approx([0.11, 0.22, 0.33])

    split_leg = _write(tmp_path / "split_leg.dat", SPLIT_FORCE_ROW)
    total_leg, press_leg, visc_leg = parse_force_components(split_leg)
    assert (press_leg + visc_leg).tolist() == pytest.approx(total_leg.tolist())

    bad_hdr = _write(tmp_path / "missing_col.dat", "# Time\ttotal_x\ttotal_y\n1\t1.0\t2.0\n")
    with pytest.raises(ValueError, match="missing column"):
        parse_forces_dat(bad_hdr)
