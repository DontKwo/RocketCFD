"""Pure-Python stdlib PNG chart rasterizer for RocketCFD Studio views and solver curves."""
from __future__ import annotations

import base64
import struct
import zlib

import numpy as np

from rocketcfd.gui import theme


def _hex_rgb(hex_color: str) -> tuple[int, int, int]:
    cleaned = hex_color.strip().lstrip("#")
    return (int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16))


def _blend_rgb(base: tuple[int, int, int], overlay: tuple[int, int, int], alpha: float) -> tuple[int, int, int]:
    inv = 1.0 - alpha
    red = int(round(inv * base[0] + alpha * overlay[0]))
    green = int(round(inv * base[1] + alpha * overlay[1]))
    blue = int(round(inv * base[2] + alpha * overlay[2]))
    return (red, green, blue)


def _new_canvas(width: int, height: int, rgb: tuple[int, int, int]) -> bytearray:
    return bytearray(bytes(rgb) * (width * height))


def _fill_rect(
    buf: bytearray,
    width: int,
    height: int,
    x0: int,
    y0: int,
    x1: int,
    y1: int,
    rgb: tuple[int, int, int],
) -> None:
    cx0 = max(0, min(x0, x1))
    cx1 = min(width, max(x0, x1))
    cy0 = max(0, min(y0, y1))
    cy1 = min(height, max(y0, y1))
    if cx1 <= cx0 or cy1 <= cy0:
        return
    span = cx1 - cx0
    row_bytes = bytes(rgb) * span
    for row_y in range(cy0, cy1):
        off = (row_y * width + cx0) * 3
        buf[off : off + span * 3] = row_bytes


def _draw_segment(
    buf: bytearray,
    width: int,
    height: int,
    x0: int,
    y0: int,
    x1: int,
    y1: int,
    rgb: tuple[int, int, int],
    thick: int = 1,
) -> None:
    dx = abs(x1 - x0)
    dy = abs(y1 - y0)
    sx = 1 if x0 < x1 else -1
    sy = 1 if y0 < y1 else -1
    err = dx - dy
    red_c, green_c, blue_c = rgb
    offsets = (0,) if thick <= 1 else (-1, 0, 1)
    while True:
        for oy in offsets:
            py = y0 + oy
            if 0 <= py < height:
                for ox in offsets:
                    px = x0 + ox
                    if 0 <= px < width:
                        idx = (py * width + px) * 3
                        buf[idx] = red_c
                        buf[idx + 1] = green_c
                        buf[idx + 2] = blue_c
        if x0 == x1 and y0 == y1:
            break
        e2 = 2 * err
        if e2 > -dy:
            err -= dy
            x0 += sx
        if e2 < dx:
            err += dx
            y0 += sy


def _draw_disc(
    buf: bytearray,
    width: int,
    height: int,
    cx: int,
    cy: int,
    radius: int,
    rgb: tuple[int, int, int],
) -> None:
    r2 = radius * radius
    red_c, green_c, blue_c = rgb
    for oy in range(-radius, radius + 1):
        py = cy + oy
        if not (0 <= py < height):
            continue
        for ox in range(-radius, radius + 1):
            if ox * ox + oy * oy > r2:
                continue
            px = cx + ox
            if 0 <= px < width:
                idx = (py * width + px) * 3
                buf[idx] = red_c
                buf[idx + 1] = green_c
                buf[idx + 2] = blue_c


def _draw_grid(
    buf: bytearray,
    width: int,
    height: int,
    box: tuple[int, int, int, int],
    grid_rgb: tuple[int, int, int],
    spine_rgb: tuple[int, int, int],
) -> None:
    x0, y0, x1, y1 = box
    pw = max(1, x1 - x0)
    ph = max(1, y1 - y0)
    for frac in (0.2, 0.4, 0.6, 0.8):
        gy = y0 + int(ph * frac)
        _fill_rect(buf, width, height, x0, gy, x1, gy + 1, grid_rgb)
        gx = x0 + int(pw * frac)
        _fill_rect(buf, width, height, gx, y0, gx + 1, y1, grid_rgb)
    _fill_rect(buf, width, height, x0, y0, x1, y0 + 1, spine_rgb)
    _fill_rect(buf, width, height, x0, y1 - 1, x1, y1, spine_rgb)
    _fill_rect(buf, width, height, x0, y0, x0 + 1, y1, spine_rgb)
    _fill_rect(buf, width, height, x1 - 1, y0, x1, y1, spine_rgb)


def _encode_png_data_url(buf: bytearray, width: int, height: int) -> str:
    stride = width * 3
    mv = memoryview(buf)
    sep = b"\x00"
    raw_rows = sep + sep.join(mv[row_idx * stride : (row_idx + 1) * stride] for row_idx in range(height))
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)

    def _chunk(tag: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", crc)

    head_and_data = b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", zlib.compress(raw_rows, 1))
    png_bytes = head_and_data + _chunk(b"IEND", b"")
    return "data:image/png;base64," + base64.b64encode(png_bytes).decode("ascii")


def _draw_wireframe_panel(
    buf: bytearray,
    width: int,
    height: int,
    box: tuple[int, int, int, int],
    u_coords: np.ndarray,
    v_coords: np.ndarray,
    faces: np.ndarray,
    line_rgb: tuple[int, int, int],
) -> None:
    x0, y0, x1, y1 = box
    u_min, u_max = float(u_coords.min()), float(u_coords.max())
    v_min, v_max = float(v_coords.min()), float(v_coords.max())
    scale_u = max(u_max - u_min, 1e-6)
    scale_v = max(v_max - v_min, 1e-6)
    pad = 16
    avail_w = max(1, (x1 - x0) - 2 * pad)
    avail_h = max(1, (y1 - y0) - 2 * pad)
    scale = min(avail_w / scale_u, avail_h / scale_v)
    mid_x = 0.5 * (x0 + x1)
    mid_y = 0.5 * (y0 + y1)
    u_mid = 0.5 * (u_min + u_max)
    v_mid = 0.5 * (v_min + v_max)
    px = np.rint(mid_x + (u_coords - u_mid) * scale).astype(np.int32)
    py = np.rint(mid_y - (v_coords - v_mid) * scale).astype(np.int32)
    for tri in faces:
        i0, i1, i2 = int(tri[0]), int(tri[1]), int(tri[2])
        _draw_segment(buf, width, height, int(px[i0]), int(py[i0]), int(px[i1]), int(py[i1]), line_rgb, 1)
        _draw_segment(buf, width, height, int(px[i1]), int(py[i1]), int(px[i2]), int(py[i2]), line_rgb, 1)


def render_geometry_preview_png(
    vertices: np.ndarray, faces: np.ndarray, theme_name: str = "dark"
) -> str:
    """Render side X-Z and front Y-Z wireframe views matching the Studio theme."""
    palette = theme.get_chart_palette(theme_name)
    width, height = 960, 400
    fig_rgb = _hex_rgb(palette["figure"])
    axes_rgb = _hex_rgb(palette["axes"])
    grid_rgb = _hex_rgb(palette["grid"])
    spine_rgb = _hex_rgb(palette["spine"])
    buf = _new_canvas(width, height, fig_rgb)

    side_box = (24, 24, 620, height - 24)
    front_box = (644, 24, width - 24, height - 24)
    _fill_rect(buf, width, height, *side_box, axes_rgb)
    _fill_rect(buf, width, height, *front_box, axes_rgb)
    _draw_grid(buf, width, height, side_box, grid_rgb, spine_rgb)
    _draw_grid(buf, width, height, front_box, grid_rgb, spine_rgb)

    if len(faces) > 0 and len(vertices) > 0:
        stride = max(1, len(faces) // 900)
        sampled = faces[::stride]
        _draw_wireframe_panel(buf, width, height, side_box, vertices[:, 0], vertices[:, 2], sampled, _hex_rgb(palette["line"]))
        _draw_wireframe_panel(buf, width, height, front_box, vertices[:, 1], vertices[:, 2], sampled, _hex_rgb(palette["line_alt"]))
    return _encode_png_data_url(buf, width, height)


def render_solver_regime_png(
    alts_km: np.ndarray,
    mach_curve: list[float],
    current_alt_km: float,
    current_mach: float,
    theme_name: str = "dark",
) -> str:
    """Render OpenFOAM solver Mach regime bands vs altitude with current operating marker."""
    palette = theme.get_chart_palette(theme_name)
    width, height = 960, 400
    fig_rgb = _hex_rgb(palette["figure"])
    axes_rgb = _hex_rgb(palette["axes"])
    grid_rgb = _hex_rgb(palette["grid"])
    spine_rgb = _hex_rgb(palette["spine"])
    buf = _new_canvas(width, height, fig_rgb)

    box = (48, 24, width - 24, height - 32)
    bx0, by0, bx1, by1 = box
    _fill_rect(buf, width, height, bx0, by0, bx1, by1, axes_rgb)

    y_hi = max(2.2, max(mach_curve) * 1.15) if mach_curve else 2.2
    ph = max(1, by1 - by0)
    pw = max(1, bx1 - bx0)

    def _y_px(mach_val: float) -> int:
        clamped = max(0.0, min(y_hi, mach_val))
        frac_y = clamped / y_hi
        offset_y = int(frac_y * (ph - 1))
        return by1 - 1 - offset_y

    bands = [
        (0.0, 0.3, palette["band_incompressible"], 0.25),
        (0.3, 0.8, palette["band_subsonic"], 0.25),
        (0.8, 1.2, palette["band_transonic"], 0.25),
        (1.2, min(3.0, y_hi), palette["band_supersonic"], 0.20),
    ]
    for lo_m, hi_m, hex_col, alpha in bands:
        if lo_m < y_hi:
            _fill_rect(buf, width, height, bx0, _y_px(min(hi_m, y_hi)), bx1, _y_px(lo_m), _blend_rgb(axes_rgb, _hex_rgb(hex_col), alpha))

    _draw_grid(buf, width, height, box, grid_rgb, spine_rgb)

    x_hi = max(float(alts_km[-1]), 1.0) if len(alts_km) > 0 else 50.0
    line_rgb = _hex_rgb(palette["line"])
    coords = [
        (bx0 + int((float(alt_km) / x_hi) * (pw - 1)), _y_px(float(m_val)))
        for alt_km, m_val in zip(alts_km, mach_curve, strict=True)
    ]
    for idx in range(len(coords) - 1):
        _draw_segment(buf, width, height, coords[idx][0], coords[idx][1], coords[idx + 1][0], coords[idx + 1][1], line_rgb, 2)

    cx = bx0 + int((max(0.0, min(x_hi, current_alt_km)) / x_hi) * (pw - 1))
    cy = _y_px(current_mach)
    _draw_disc(buf, width, height, cx, cy, 7, _hex_rgb(palette["line_alt"]))
    return _encode_png_data_url(buf, width, height)


def render_validation_curve_png(
    x_vals: np.ndarray, y_vals: list[float], theme_name: str = "dark"
) -> str:
    """Render linearized slender-cone wave drag benchmark curve PNG."""
    palette = theme.get_chart_palette(theme_name)
    width, height = 960, 380
    fig_rgb = _hex_rgb(palette["figure"])
    axes_rgb = _hex_rgb(palette["axes"])
    grid_rgb = _hex_rgb(palette["grid"])
    spine_rgb = _hex_rgb(palette["spine"])
    buf = _new_canvas(width, height, fig_rgb)

    box = (48, 24, width - 24, height - 32)
    bx0, by0, bx1, by1 = box
    _fill_rect(buf, width, height, bx0, by0, bx1, by1, axes_rgb)
    _draw_grid(buf, width, height, box, grid_rgb, spine_rgb)

    if len(x_vals) > 1 and len(y_vals) == len(x_vals):
        x_lo, x_hi = float(x_vals[0]), float(x_vals[-1])
        x_span = max(x_hi - x_lo, 1e-6)
        y_lo, y_hi = min(y_vals), max(y_vals)
        y_span = max(y_hi - y_lo, 1e-6)
        pw = max(1, bx1 - bx0)
        ph = max(1, by1 - by0)
        line_rgb = _hex_rgb(palette["line"])
        coords = [
            (
                bx0 + int(((float(xv) - x_lo) / x_span) * (pw - 1)),
                by1 - 1 - int(((float(yv) - y_lo) / y_span) * (ph - 1)),
            )
            for xv, yv in zip(x_vals, y_vals, strict=True)
        ]
        for idx in range(len(coords) - 1):
            _draw_segment(buf, width, height, coords[idx][0], coords[idx][1], coords[idx + 1][0], coords[idx + 1][1], line_rgb, 2)
    return _encode_png_data_url(buf, width, height)


def render_residuals_png(
    residuals: dict[str, tuple[np.ndarray, np.ndarray]],
    theme_name: str = "dark",
) -> str:
    """Render semilog residual convergence curve PNG."""
    if not residuals:
        return ""
    palette = theme.get_chart_palette(theme_name)
    width, height = 960, 380
    fig_rgb = _hex_rgb(palette["figure"])
    axes_rgb = _hex_rgb(palette["axes"])
    grid_rgb = _hex_rgb(palette["grid"])
    spine_rgb = _hex_rgb(palette["spine"])
    buf = _new_canvas(width, height, fig_rgb)

    box = (48, 24, width - 24, height - 32)
    bx0, by0, bx1, by1 = box
    _fill_rect(buf, width, height, bx0, by0, bx1, by1, axes_rgb)
    _draw_grid(buf, width, height, box, grid_rgb, spine_rgb)

    series: list[tuple[np.ndarray, np.ndarray]] = []
    all_t: list[float] = []
    all_log: list[float] = []
    for _field, (times, vals) in sorted(residuals.items()):
        mask = vals > 0.0
        if not np.any(mask):
            continue
        t_pos = np.asarray(times[mask], dtype=np.float64)
        log_pos = np.log10(np.asarray(vals[mask], dtype=np.float64))
        series.append((t_pos, log_pos))
        all_t.extend([float(t_pos.min()), float(t_pos.max())])
        all_log.extend([float(log_pos.min()), float(log_pos.max())])

    if series and all_t and all_log:
        t_lo, t_hi = min(all_t), max(all_t)
        t_span = max(t_hi - t_lo, 1e-6)
        l_lo, l_hi = min(all_log), max(all_log)
        l_span = max(l_hi - l_lo, 1e-6)
        pw = max(1, bx1 - bx0)
        ph = max(1, by1 - by0)
        stroke_colors = [
            _hex_rgb(palette["line"]),
            _hex_rgb(palette["line_alt"]),
            _hex_rgb(palette["dot_blue"]),
            _hex_rgb(palette["dot_green"]),
            _hex_rgb(palette["text"]),
            _hex_rgb(palette["muted"]),
        ]
        for s_idx, (t_pos, log_pos) in enumerate(series):
            rgb = stroke_colors[s_idx % len(stroke_colors)]
            step = max(1, len(t_pos) // 320)
            coords = [
                (
                    bx0 + int(((float(tv) - t_lo) / t_span) * (pw - 1)),
                    by1 - 1 - int(((float(lv) - l_lo) / l_span) * (ph - 1)),
                )
                for tv, lv in zip(t_pos[::step], log_pos[::step], strict=True)
            ]
            for idx in range(len(coords) - 1):
                _draw_segment(buf, width, height, coords[idx][0], coords[idx][1], coords[idx + 1][0], coords[idx + 1][1], rgb, 2)
    return _encode_png_data_url(buf, width, height)
