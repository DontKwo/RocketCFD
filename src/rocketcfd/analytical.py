"""Analytical Barrowman stability and DATCOM/Hoerner drag buildup with accuracy envelopes."""
from __future__ import annotations

import math
import re
from typing import Any

from rocketcfd.flow import SEA_LEVEL_DENSITY, SEA_LEVEL_TEMPERATURE, FlowCondition
from rocketcfd.gas import speed_of_sound, sutherland_viscosity
from rocketcfd.openfoam.case_result import OpenFoamCaseResult
from rocketcfd.openfoam.coefficients import calculate_center_of_pressure

_ALPHA_CASE_RE = re.compile(r"(?:_a|alpha\s*=?\s*)(-?\d+(?:\.\d+)?)", re.IGNORECASE)

_SUBSONIC_CEILING = 0.3
_COMPRESSIBLE_SUBSONIC_CEILING = 0.8
_TRANSONIC_CEILING = 1.2

_NOSE_XCP_FACTORS: dict[str, float] = {
    "conic": 2.0 / 3.0,
    "ogive": 0.466,
    "von_karman": 0.50,
    "lv_haack": 0.45,
    "parabolic": 0.50,
}

_NOSE_WAVE_FACTORS: dict[str, float] = {
    "conic": 1.0,
    "ogive": 0.68,
    "von_karman": 0.52,
    "lv_haack": 0.56,
    "parabolic": 0.60,
}


def normalize_geometry_params(geometry_params: dict[str, Any] | None) -> dict[str, Any]:
    """Normalize Studio or dict rocket geometry inputs into standard meter dimensions."""
    raw = geometry_params or {}
    diameter_m = float(raw.get("diameter", 0.15))
    nose_shape = str(raw.get("nosecone_shape") or raw.get("noseconeShape") or "ogive").strip().lower()
    use_boattail = bool(raw.get("boattail_enabled", True))
    tail_len_m = float(raw.get("boattail_length", raw.get("boattailLength", 0.14))) if use_boattail else 0.0
    aft_default_m = diameter_m * 0.72
    aft_dia_m = float(raw.get("boattail_aft_diameter", aft_default_m)) if use_boattail else diameter_m
    return {
        "nosecone_shape": nose_shape if nose_shape in _NOSE_XCP_FACTORS else "ogive",
        "nosecone_length": max(0.01, float(raw.get("nosecone_length", raw.get("noseconeLength", 0.45)))),
        "body_length": max(0.01, float(raw.get("body_length", raw.get("bodyLength", 1.55)))),
        "diameter": max(0.01, diameter_m),
        "fin_count": max(3, min(8, int(raw.get("fin_count", raw.get("finCount", 4))))),
        "fin_span": max(0.01, float(raw.get("fin_span", raw.get("finSpan", 0.14)))),
        "fin_root_chord": max(0.01, float(raw.get("fin_root_chord", 0.24))),
        "fin_tip_chord": max(0.01, float(raw.get("fin_tip_chord", 0.11))),
        "fin_sweep": max(0.0, float(raw.get("fin_sweep", 0.09))),
        "fin_thickness": max(0.001, float(raw.get("fin_thickness", 0.008))),
        "boattail_enabled": use_boattail,
        "boattail_length": max(0.0, tail_len_m),
        "boattail_aft_diameter": min(diameter_m, max(0.01, aft_dia_m)),
    }


def accuracy_envelope_for_mach(mach_num: float) -> dict[str, Any]:
    """Return analytical accuracy envelope tolerances and physical cautions for Mach number."""
    if mach_num < _SUBSONIC_CEILING:
        return {
            "regimeLabel": "Subsonic",
            "cdTolerancePct": 10.0,
            "xcpToleranceCalibers": 0.5,
            "caution": "Incompressible subsonic flow (+/-10% Cd, +/-0.5 cal Xcp).",
        }
    if mach_num < _COMPRESSIBLE_SUBSONIC_CEILING:
        return {
            "regimeLabel": "Compressible Subsonic",
            "cdTolerancePct": 15.0,
            "xcpToleranceCalibers": 0.5,
            "caution": "Prandtl-Glauert compressibility scaling (+/-15% Cd, +/-0.5 cal Xcp).",
        }
    if mach_num < _TRANSONIC_CEILING:
        return {
            "regimeLabel": "Transonic",
            "cdTolerancePct": 30.0,
            "xcpToleranceCalibers": 0.75,
            "caution": "Transonic drag-divergence and unsteady shock caution (+/-30% Cd, +/-0.75 cal Xcp).",
        }
    return {
        "regimeLabel": "Supersonic",
        "cdTolerancePct": 15.0,
        "xcpToleranceCalibers": 0.75,
        "caution": "Supersonic Ackeret wave-drag regime (+/-15% Cd, +/-0.75 cal Xcp).",
    }


def _fin_cn_alpha_subsonic(
    fin_count: int,
    span_over_dia: float,
    mid_chord_len_m: float,
    chord_sum_m: float,
    mach_sub: float,
) -> float:
    """Compute compressible subsonic Barrowman fin normal-force slope per radian."""
    beta_sub = math.sqrt(max(1.0 - mach_sub**2, 0.2))
    aspect_term = (2.0 * mid_chord_len_m * beta_sub) / chord_sum_m
    denom = 1.0 + math.sqrt(1.0 + aspect_term**2)
    numerator = 4.0 * fin_count * span_over_dia**2
    return numerator / denom


def _fin_cn_alpha_supersonic(
    fin_count: int,
    exposed_span_m: float,
    chord_sum_m: float,
    ref_area_m2: float,
    mach_sup: float,
) -> float:
    """Compute supersonic Ackeret fin normal-force slope per radian with tip correction."""
    beta_sup = math.sqrt(max(mach_sup**2 - 1.0, 0.44))
    fin_area_pair_m2 = exposed_span_m * chord_sum_m
    fin_aspect = (4.0 * exposed_span_m**2) / max(fin_area_pair_m2, 1e-6)
    tip_factor = max(0.5, 1.0 - 1.0 / max(2.0 * fin_aspect * beta_sup, 1.1))
    panel_slope = (4.0 / beta_sup) * tip_factor
    area_ratio = fin_area_pair_m2 / (2.0 * ref_area_m2)
    return 0.5 * fin_count * panel_slope * area_ratio


def _resolve_condition(condition: FlowCondition | dict[str, Any]) -> tuple[float, float, float, float]:
    """Extract velocity_mps, alpha_deg, density_kgm3, and temperature_k from condition."""
    if isinstance(condition, FlowCondition):
        return condition.velocity, condition.alpha_deg, condition.density, condition.temperature
    temp_k = float(condition.get("temperature", SEA_LEVEL_TEMPERATURE))
    density_kgm3 = float(condition.get("density", SEA_LEVEL_DENSITY))
    alpha_deg = float(condition.get("alpha_deg", condition.get("alphaDeg", 0.0)))
    if "velocity" in condition and condition["velocity"] is not None:
        velocity_mps = float(condition["velocity"])
    else:
        mach_req = float(condition.get("mach", 0.5))
        velocity_mps = mach_req * speed_of_sound(temp_k)
    return max(0.1, velocity_mps), alpha_deg, max(1e-4, density_kgm3), max(50.0, temp_k)


def _compute_wave_drag(
    mach_num: float,
    radius_m: float,
    nose_len_m: float,
    nose_shape: str,
    fin_count: int,
    fin_t_over_c: float,
    exposed_span_m: float,
    mean_chord_m: float,
    ref_area_m2: float,
) -> float:
    """Compute supersonic nosecone and fin wave drag with smooth transonic divergence ramp."""
    if mach_num < _COMPRESSIBLE_SUBSONIC_CEILING:
        return 0.0
    half_angle_rad = math.atan2(radius_m, nose_len_m)
    shape_factor = _NOSE_WAVE_FACTORS.get(nose_shape, 0.68)
    mach_eval = max(mach_num, _TRANSONIC_CEILING)
    beta_sup = math.sqrt(max(mach_eval**2 - 1.0, 0.44))
    nose_wave = shape_factor * (4.0 * half_angle_rad**2) / beta_sup
    fin_area_ratio = (exposed_span_m * mean_chord_m) / ref_area_m2
    fin_wave = fin_count * ((4.0 * fin_t_over_c**2) / beta_sup) * fin_area_ratio
    supersonic_wave = nose_wave + fin_wave
    if mach_num >= _TRANSONIC_CEILING:
        return supersonic_wave
    transonic_frac = (mach_num - _COMPRESSIBLE_SUBSONIC_CEILING) / (_TRANSONIC_CEILING - _COMPRESSIBLE_SUBSONIC_CEILING)
    divergence_bump = 0.06 * (math.sin(math.pi * transonic_frac) ** 2)
    return supersonic_wave * (transonic_frac**2) + divergence_bump


def evaluate_analytical_envelope(
    geometry_params: dict[str, Any] | None,
    condition: FlowCondition | dict[str, Any],
) -> dict[str, Any]:
    """Evaluate Barrowman normal force/Xcp and DATCOM/Hoerner drag with accuracy envelope."""
    geom = normalize_geometry_params(geometry_params)
    velocity_mps, alpha_deg, density_kgm3, temp_k = _resolve_condition(condition)
    mach_num = velocity_mps / speed_of_sound(temp_k)
    viscosity_pa_s = sutherland_viscosity(temp_k)
    envelope = accuracy_envelope_for_mach(mach_num)

    diameter_m = float(geom["diameter"])
    radius_m = 0.5 * diameter_m
    ref_area_m2 = math.pi * radius_m**2
    nose_len_m = float(geom["nosecone_length"])
    body_len_m = float(geom["body_length"])
    tail_len_m = float(geom["boattail_length"])
    aft_dia_m = float(geom["boattail_aft_diameter"])
    total_len_m = nose_len_m + body_len_m + tail_len_m

    # Barrowman nosecone, boattail, and body-fin interference lift slopes.
    cn_alpha_nose = 2.0
    xcp_nose_m = _NOSE_XCP_FACTORS.get(str(geom["nosecone_shape"]), 0.466) * nose_len_m

    cn_alpha_tail = 0.0
    xcp_tail_m = nose_len_m + body_len_m
    if tail_len_m > 0.0 and abs(aft_dia_m - diameter_m) > 1e-6:
        cn_alpha_tail = 2.0 * ((aft_dia_m / diameter_m) ** 2 - 1.0)
        dia_ratio = diameter_m / aft_dia_m
        xcp_tail_m = nose_len_m + body_len_m + (tail_len_m / 3.0) * (1.0 + 1.0 / (1.0 + dia_ratio))

    fin_count = int(geom["fin_count"])
    fin_root_m = float(geom["fin_root_chord"])
    fin_tip_m = float(geom["fin_tip_chord"])
    fin_sweep_m = float(geom["fin_sweep"])
    fin_thickness_m = float(geom["fin_thickness"])
    exposed_span_m = max(float(geom["fin_span"]) - radius_m, 0.01)
    chord_sum_m = fin_root_m + fin_tip_m
    mid_chord_dx_m = fin_sweep_m + 0.5 * (fin_tip_m - fin_root_m)
    mid_chord_len_m = math.sqrt(exposed_span_m**2 + mid_chord_dx_m**2)
    span_over_dia = exposed_span_m / diameter_m

    if mach_num < _COMPRESSIBLE_SUBSONIC_CEILING:
        cn_alpha_fins_base = _fin_cn_alpha_subsonic(fin_count, span_over_dia, mid_chord_len_m, chord_sum_m, mach_num)
    elif mach_num >= _TRANSONIC_CEILING:
        cn_alpha_fins_base = _fin_cn_alpha_supersonic(fin_count, exposed_span_m, chord_sum_m, ref_area_m2, mach_num)
    else:
        low_slope = _fin_cn_alpha_subsonic(fin_count, span_over_dia, mid_chord_len_m, chord_sum_m, _COMPRESSIBLE_SUBSONIC_CEILING)
        high_slope = _fin_cn_alpha_supersonic(fin_count, exposed_span_m, chord_sum_m, ref_area_m2, _TRANSONIC_CEILING)
        blend = (mach_num - _COMPRESSIBLE_SUBSONIC_CEILING) / (_TRANSONIC_CEILING - _COMPRESSIBLE_SUBSONIC_CEILING)
        cn_alpha_fins_base = low_slope + blend * (high_slope - low_slope)

    k_fb = 1.0 + radius_m / (exposed_span_m + radius_m)
    cn_alpha_fins = k_fb * cn_alpha_fins_base
    fin_x_start_m = nose_len_m + body_len_m - fin_root_m
    sweep_term_m = (fin_sweep_m / 3.0) * (fin_root_m + 2.0 * fin_tip_m) / chord_sum_m
    chord_term_m = (1.0 / 6.0) * (chord_sum_m - (fin_root_m * fin_tip_m) / chord_sum_m)
    xcp_fins_m = fin_x_start_m + sweep_term_m + chord_term_m

    cn_alpha_total = max(cn_alpha_nose + cn_alpha_tail + cn_alpha_fins, 1e-4)
    moment_sum_m = cn_alpha_nose * xcp_nose_m + cn_alpha_tail * xcp_tail_m + cn_alpha_fins * xcp_fins_m
    xcp_m = moment_sum_m / cn_alpha_total

    # DATCOM/Hoerner zero-lift drag buildup (skin friction, base pressure, wave drag).
    mean_chord_m = 0.5 * chord_sum_m
    re_body = max(density_kgm3 * velocity_mps * total_len_m / max(viscosity_pa_s, 1e-12), 1.0e4)
    re_fin = max(density_kgm3 * velocity_mps * mean_chord_m / max(viscosity_pa_s, 1e-12), 1.0e4)
    comp_factor = (1.0 + 0.144 * mach_num**2) ** 0.65
    cf_body = 0.455 / ((math.log10(re_body) ** 2.58) * comp_factor)
    cf_fin = 0.455 / ((math.log10(re_fin) ** 2.58) * comp_factor)

    nose_wet_m2 = 0.72 * math.pi * diameter_m * math.sqrt(nose_len_m**2 + radius_m**2)
    body_wet_m2 = math.pi * diameter_m * body_len_m
    tail_wet_m2 = math.pi * 0.5 * (diameter_m + aft_dia_m) * tail_len_m if tail_len_m > 0.0 else 0.0
    fineness = total_len_m / diameter_m
    body_form = 1.0 + 60.0 / (fineness**3) + 0.0025 * fineness
    cd_fric_body = cf_body * body_form * ((nose_wet_m2 + body_wet_m2 + tail_wet_m2) / ref_area_m2)

    fin_wet_m2 = 2.0 * fin_count * exposed_span_m * mean_chord_m
    fin_t_over_c = fin_thickness_m / max(mean_chord_m, 1e-4)
    fin_form = 1.0 + 2.0 * fin_t_over_c + 100.0 * (fin_t_over_c**4)
    cd_fric_fins = cf_fin * fin_form * (fin_wet_m2 / ref_area_m2)

    aft_ratio = (aft_dia_m / diameter_m) ** 2
    if mach_num < _COMPRESSIBLE_SUBSONIC_CEILING:
        base_coeff = 0.12 + 0.13 * (mach_num**2)
    elif mach_num < _TRANSONIC_CEILING:
        base_coeff = 0.203 + 0.047 * ((mach_num - _COMPRESSIBLE_SUBSONIC_CEILING) / (_TRANSONIC_CEILING - _COMPRESSIBLE_SUBSONIC_CEILING))
    else:
        base_coeff = 0.25 / (1.0 + 0.18 * (mach_num - _TRANSONIC_CEILING) ** 1.3)
    cd_base = base_coeff * aft_ratio

    cd_wave = _compute_wave_drag(
        mach_num, radius_m, nose_len_m, str(geom["nosecone_shape"]), fin_count, fin_t_over_c, exposed_span_m, mean_chord_m, ref_area_m2
    )
    cd0 = cd_fric_body + cd_fric_fins + cd_base + cd_wave

    alpha_rad = math.radians(alpha_deg)
    crossflow_term = 1.1 * (math.sin(alpha_rad) ** 2) * ((diameter_m * total_len_m) / ref_area_m2)
    cn_val = cn_alpha_total * alpha_rad + math.copysign(crossflow_term, alpha_rad) if abs(alpha_rad) > 1e-9 else 0.0
    cl_val = cn_val * math.cos(alpha_rad) - cd0 * math.sin(alpha_rad)
    cdi_val = abs(cn_val * math.sin(alpha_rad))
    cd_total = cd0 + cdi_val

    return {
        "mach": round(mach_num, 4),
        "alphaDeg": round(alpha_deg, 3),
        "regime": envelope["regimeLabel"],
        "cd": round(cd_total, 5),
        "cd0": round(cd0, 5),
        "cdi": round(cdi_val, 5),
        "cl": round(cl_val, 5),
        "cn": round(cn_val, 5),
        "cnAlphaPerRad": round(cn_alpha_total, 4),
        "xcpMeters": round(xcp_m, 4),
        "xcpCalibers": round(xcp_m / diameter_m, 3),
        "referenceAreaM2": round(ref_area_m2, 6),
        "diameterM": round(diameter_m, 4),
        "totalLengthM": round(total_len_m, 4),
        "envelope": envelope,
        "components": {
            "noseCnAlpha": round(cn_alpha_nose, 4),
            "noseXcpM": round(xcp_nose_m, 4),
            "boattailCnAlpha": round(cn_alpha_tail, 4),
            "boattailXcpM": round(xcp_tail_m, 4),
            "finsCnAlpha": round(cn_alpha_fins, 4),
            "finsXcpM": round(xcp_fins_m, 4),
            "bodyFinInterferenceKfb": round(k_fb, 4),
        },
    }


def _extract_row_metrics(row_item: Any) -> dict[str, Any]:
    """Normalize either an OpenFoamCaseResult or serialized RESULT_HEADERS dict for comparison."""
    if isinstance(row_item, OpenFoamCaseResult):
        return {
            "caseName": row_item.condition.name,
            "solver": row_item.application,
            "mach": row_item.condition.mach(),
            "alphaDeg": row_item.condition.alpha_deg,
            "cd": float(row_item.coefficients.cd),
            "cl": float(row_item.coefficients.cl),
            "cn": float(row_item.coefficients.normal_force_coeff or row_item.coefficients.cl),
            "xcpMeters": row_item.coefficients.center_of_pressure_x,
            "temperature": row_item.condition.temperature,
            "density": row_item.condition.density,
        }

    case_name = str(row_item.get("Case", row_item.get("caseName", "case")))
    alpha_raw = row_item.get("alphaDeg", row_item.get("Alpha (deg)"))
    if alpha_raw is None:
        match = _ALPHA_CASE_RE.search(case_name)
        alpha_deg = float(match.group(1)) if match else 0.0
    else:
        alpha_deg = float(alpha_raw)

    cd_val = float(row_item.get("Cd", row_item.get("cd", 0.0)))
    cl_val = float(row_item.get("Cl", row_item.get("cl", 0.0)))
    cmy_val = float(row_item.get("Cmy", row_item.get("cmy", 0.0)))
    ref_len_m = float(row_item.get("Reference length (m)", row_item.get("referenceLength", 2.0)))
    xcp_raw = row_item.get("xcpMeters")
    if xcp_raw is not None:
        xcp_m: float | None = float(xcp_raw)
    elif abs(cl_val) >= 1e-4:
        xcp_m = calculate_center_of_pressure(cmy_val, cl_val, ref_len_m, moment_ref_x=0.0)
    else:
        xcp_m = None

    return {
        "caseName": case_name,
        "solver": str(row_item.get("Solver", row_item.get("solver", ""))),
        "mach": float(row_item.get("Mach", row_item.get("mach", 0.5))),
        "alphaDeg": alpha_deg,
        "cd": cd_val,
        "cl": cl_val,
        "cn": float(row_item.get("cn", cl_val)),
        "xcpMeters": xcp_m,
        "temperature": float(row_item.get("temperature", SEA_LEVEL_TEMPERATURE)),
        "density": float(row_item.get("density", SEA_LEVEL_DENSITY)),
    }


def compare_cfd_to_analytical(
    rows: list[Any],
    geometry_params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compare solved CFD rows against Barrowman/DATCOM predictions and accuracy bands."""
    norm_geom = normalize_geometry_params(geometry_params)
    diameter_m = float(norm_geom["diameter"])
    comparison_rows: list[dict[str, Any]] = []
    pass_count = 0

    for row_item in rows:
        cfd = _extract_row_metrics(row_item)
        analytical = evaluate_analytical_envelope(
            norm_geom,
            {
                "mach": cfd["mach"],
                "alpha_deg": cfd["alphaDeg"],
                "density": cfd["density"],
                "temperature": cfd["temperature"],
            },
        )
        env = analytical["envelope"]
        cd_tol_pct = float(env["cdTolerancePct"])
        xcp_tol_cal = float(env["xcpToleranceCalibers"])
        ana_cd = float(analytical["cd"])
        cd_delta_pct = ((cfd["cd"] - ana_cd) / max(abs(ana_cd), 1e-6)) * 100.0
        within_cd = abs(cd_delta_pct) <= cd_tol_pct

        cfd_xcp = cfd["xcpMeters"]
        ana_xcp = float(analytical["xcpMeters"])
        if cfd_xcp is not None and abs(cfd["alphaDeg"]) > 1e-4:
            xcp_delta_cal: float | None = round((float(cfd_xcp) - ana_xcp) / diameter_m, 3)
            within_xcp = abs(xcp_delta_cal) <= xcp_tol_cal
            cfd_xcp_disp: float | None = round(float(cfd_xcp), 4)
        else:
            xcp_delta_cal = None
            within_xcp = True
            cfd_xcp_disp = None

        within_envelope = within_cd and within_xcp
        if within_envelope and analytical["regime"] != "Transonic":
            badge = "PASS"
            pass_count += 1
        elif within_envelope:
            badge = "CAUTION"
        else:
            badge = "CAUTION"

        envelope_band = f"+/-{cd_tol_pct:.0f}% Cd / +/-{xcp_tol_cal:.2f} cal Xcp"
        comparison_rows.append({
            "caseName": cfd["caseName"],
            "solver": cfd["solver"],
            "mach": round(float(cfd["mach"]), 3),
            "alphaDeg": round(float(cfd["alphaDeg"]), 2),
            "regime": analytical["regime"],
            "cfdCd": round(float(cfd["cd"]), 4),
            "analyticalCd": round(ana_cd, 4),
            "cdDeltaPct": round(cd_delta_pct, 2),
            "cfdCl": round(float(cfd["cl"]), 4),
            "analyticalCl": round(float(analytical["cl"]), 4),
            "cfdXcpMeters": cfd_xcp_disp,
            "analyticalXcpMeters": round(ana_xcp, 4),
            "xcpDeltaCalibers": xcp_delta_cal,
            "envelopeBand": envelope_band,
            "withinEnvelope": within_envelope,
            "badge": badge,
            "caution": env["caution"],
        })

    return {
        "rows": comparison_rows,
        "summary": {
            "totalCases": len(comparison_rows),
            "passCount": pass_count,
            "cautionCount": len(comparison_rows) - pass_count,
        },
    }
