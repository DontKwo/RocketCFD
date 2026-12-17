"""Centralized dark and light matplotlib chart palettes for RocketCFD Studio."""
from __future__ import annotations

PLOT_BG = "#0f172a"
PLOT_GRID = "#1e293b"
PLOT_SPINE = "#334155"
PLOT_LABEL = "#94a3b8"
PLOT_TICK = "#cbd5e1"
PLOT_TITLE = "#f8fafc"
PLOT_BAND_INCOMPRESSIBLE = "#14532d"
PLOT_BAND_SUBSONIC = "#1e3a8a"
PLOT_BAND_TRANSONIC = "#78350f"
PLOT_BAND_SUPERSONIC = "#7f1d1d"
PLOT_POINT_GREEN = "#22c55e"
PLOT_LINE_BLUE = "#38bdf8"
PLOT_DOT_BLUE = "#7dd3fc"
PLOT_DOT_GREEN = "#86efac"

CHART_PALETTES: dict[str, dict[str, str]] = {
    "dark": {
        "figure": PLOT_BG,
        "axes": PLOT_BG,
        "text": PLOT_TITLE,
        "muted": PLOT_LABEL,
        "tick": PLOT_TICK,
        "grid": PLOT_GRID,
        "spine": PLOT_SPINE,
        "line": PLOT_LINE_BLUE,
        "line_alt": PLOT_POINT_GREEN,
        "dot_blue": PLOT_DOT_BLUE,
        "dot_green": PLOT_DOT_GREEN,
        "band_incompressible": PLOT_BAND_INCOMPRESSIBLE,
        "band_subsonic": PLOT_BAND_SUBSONIC,
        "band_transonic": PLOT_BAND_TRANSONIC,
        "band_supersonic": PLOT_BAND_SUPERSONIC,
    },
    "light": {
        "figure": "#ffffff",
        "axes": "#f8fafc",
        "text": "#0f172a",
        "muted": "#334155",
        "tick": "#0f172a",
        "grid": "#cbd5e1",
        "spine": "#94a3b8",
        "line": "#0284c7",
        "line_alt": "#16a34a",
        "dot_blue": "#0369a1",
        "dot_green": "#15803d",
        "band_incompressible": "#bbf7d0",
        "band_subsonic": "#bfdbfe",
        "band_transonic": "#fde68a",
        "band_supersonic": "#fecaca",
    },
}


def get_chart_palette(theme_name: str = "dark") -> dict[str, str]:
    """Return dark or light matplotlib chart palette matching the UI theme."""
    return CHART_PALETTES["light" if str(theme_name).strip().lower() == "light" else "dark"]
