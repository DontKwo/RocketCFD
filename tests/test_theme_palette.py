"""Tests for dark/light matplotlib chart palettes and WCAG AA contrast ratios."""
from __future__ import annotations

from rocketcfd.gui import studio_compute, theme


def _relative_luminance(hex_color: str) -> float:
    cleaned = hex_color.strip().lstrip("#")
    linear_channels: list[float] = []
    for idx in (0, 2, 4):
        channel = int(cleaned[idx : idx + 2], 16) / 255.0
        if channel <= 0.03928:
            linear_val = channel / 12.92
        else:
            term = (channel + 0.055) / 1.055
            linear_val = term ** 2.4
        linear_channels.append(linear_val)
    lum_r = 0.2126 * linear_channels[0]
    lum_g = 0.7152 * linear_channels[1]
    lum_b = 0.0722 * linear_channels[2]
    return lum_r + lum_g + lum_b


def _contrast_ratio(fg_hex: str, bg_hex: str) -> float:
    lum_fg = _relative_luminance(fg_hex)
    lum_bg = _relative_luminance(bg_hex)
    lighter = max(lum_fg, lum_bg)
    darker = min(lum_fg, lum_bg)
    return (lighter + 0.05) / (darker + 0.05)


def test_chart_palettes_match_keys_and_wcag_aa_contrast() -> None:
    """Confirm dark and light chart palettes share keys, meet 4.5:1 text contrast, and change output."""
    dark = theme.get_chart_palette("dark")
    light = theme.get_chart_palette("light")
    assert set(dark.keys()) == set(light.keys())

    for palette in (dark, light):
        assert _contrast_ratio(palette["text"], palette["figure"]) >= 4.5
        assert _contrast_ratio(palette["muted"], palette["axes"]) >= 4.5

    dark_val = studio_compute.build_validation_payload({"theme": "dark"})["validationImage"]
    light_val = studio_compute.build_validation_payload({"theme": "light"})["validationImage"]
    assert dark_val != light_val
