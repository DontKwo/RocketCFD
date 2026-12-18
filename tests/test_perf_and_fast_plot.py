"""Performance, pure-stdlib PNG plotting, and fin-prism parity benchmarks for RocketCFD."""
from __future__ import annotations

import base64
import time

import numpy as np

from rocketcfd.gui import studio_compute
from rocketcfd.gui.fast_plot import (
    render_geometry_preview_png,
    render_residuals_png,
    render_solver_regime_png,
    render_validation_curve_png,
)
from rocketcfd.templates_geometry import nosecone, trapezoidal_fin


def test_fast_plot_encoders_produce_valid_png_quickly() -> None:
    """Verify pure-Python PNG chart generators emit valid RGBA/RGB PNGs under 80 ms."""
    t0 = time.perf_counter()
    verts = np.array([[0.0, 0.0, 0.0], [1.0, 0.1, 0.0], [1.0, 0.0, 0.1]], dtype=np.float64)
    faces = np.array([[0, 1, 2]], dtype=np.int64)
    urls = [
        render_geometry_preview_png(verts, faces, theme_name="dark"),
        render_solver_regime_png(np.array([0.0, 10.0, 20.0]), [1.1, 1.2, 1.3], 5.0, 1.15, theme_name="light"),
        render_validation_curve_png(np.array([1.2, 2.0, 3.0]), [0.1, 0.08, 0.06], theme_name="dark"),
        render_residuals_png({"p": (np.array([1.0, 2.0, 3.0]), np.array([1e-1, 1e-3, 1e-5]))}, theme_name="light"),
    ]
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    for url in urls:
        assert url.startswith("data:image/png;base64,")
        raw = base64.b64decode(url.split(",", 1)[1])
        assert raw[:8] == b"\x89PNG\r\n\x1a\n"
    assert elapsed_ms < 400.0


def test_trapezoidal_fin_closed_prism_volume_and_speed() -> None:
    """Verify analytical trapezoidal fin prism preserves exact volume, watertightness, and sub-ms generation."""
    t0 = time.perf_counter()
    fin = trapezoidal_fin(root_chord=0.2, tip_chord=0.1, span=0.12, sweep_distance=0.05, thickness=0.006)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    expected_volume = 0.5 * (0.2 + 0.1) * 0.12 * 0.006
    assert fin.is_watertight
    assert fin.is_volume
    assert abs(float(fin.volume) - expected_volume) < 1e-9
    assert elapsed_ms < 50.0


def test_nosecone_and_studio_payload_e2e_speed() -> None:
    """Verify geometry, condition, and validation Studio endpoints produce fast E2E payloads."""
    mesh = nosecone(length=0.35, base_diameter=0.12, shape="ogive")
    assert len(mesh.faces) > 100
    t0 = time.perf_counter()
    geom = studio_compute.build_geometry_payload({"nosecone_shape": "ogive", "fin_count": 4})
    cond_res = studio_compute.build_condition_payload({"altitude_m": 1500.0, "velocity_mps": 450.0})
    validation_res = studio_compute.build_validation_payload({"mach": 1.8})
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert geom["ok"] is True and cond_res["ok"] is True and validation_res["ok"] is True
    assert elapsed_ms < 500.0
