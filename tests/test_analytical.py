"""Unit tests for Barrowman stability, DATCOM drag buildup, and accuracy envelopes."""
from __future__ import annotations

from pathlib import Path
import numpy as np
import pytest

from rocketcfd.analytical import (
    accuracy_envelope_for_mach,
    compare_cfd_to_analytical,
    evaluate_analytical_envelope,
)
from rocketcfd.flow import FlowCondition
from rocketcfd.openfoam.case_result import OpenFoamCaseResult
from rocketcfd.openfoam.coefficients import Coefficients


def test_accuracy_envelopes_cover_all_mach_regimes() -> None:
    """Verify accuracy tolerances across Subsonic, Compressible Subsonic, Transonic, and Supersonic."""
    sub = accuracy_envelope_for_mach(0.25)
    comp = accuracy_envelope_for_mach(0.55)
    trans = accuracy_envelope_for_mach(0.90)
    sup = accuracy_envelope_for_mach(2.00)

    assert sub["regimeLabel"] == "Subsonic" and sub["cdTolerancePct"] == 10.0 and sub["xcpToleranceCalibers"] == 0.5
    assert comp["regimeLabel"] == "Compressible Subsonic" and comp["cdTolerancePct"] == 15.0
    assert trans["regimeLabel"] == "Transonic" and trans["cdTolerancePct"] == 30.0
    assert sup["regimeLabel"] == "Supersonic" and sup["cdTolerancePct"] == 15.0 and sup["xcpToleranceCalibers"] == 0.75


def test_barrowman_nosecone_fin_interference_and_boattail_physics() -> None:
    """Verify nosecone Xcp ordering, K_fb interference > 1, and boattail drag reduction."""
    cond = {"mach": 0.25, "alpha_deg": 4.0}
    ogive = evaluate_analytical_envelope({"nosecone_shape": "ogive"}, cond)
    vk = evaluate_analytical_envelope({"nosecone_shape": "von_karman"}, cond)
    conic = evaluate_analytical_envelope({"nosecone_shape": "conic"}, cond)

    assert ogive["components"]["noseXcpM"] < vk["components"]["noseXcpM"] < conic["components"]["noseXcpM"]
    assert ogive["components"]["bodyFinInterferenceKfb"] > 1.0
    assert ogive["components"]["boattailCnAlpha"] < 0.0

    no_boattail = evaluate_analytical_envelope({"boattail_enabled": False}, {"mach": 0.25, "alpha_deg": 0.0})
    with_boattail = evaluate_analytical_envelope({"boattail_enabled": True}, {"mach": 0.25, "alpha_deg": 0.0})
    assert with_boattail["cd0"] < no_boattail["cd0"]


def test_compressibility_and_induced_drag_trends() -> None:
    """Verify Prandtl-Glauert lift growth, supersonic wave decay, and AoA induced drag."""
    low_sub = evaluate_analytical_envelope({}, {"mach": 0.20, "alpha_deg": 4.0})
    high_sub = evaluate_analytical_envelope({}, {"mach": 0.72, "alpha_deg": 4.0})
    assert high_sub["cnAlphaPerRad"] > low_sub["cnAlphaPerRad"]

    sup_low = evaluate_analytical_envelope({}, {"mach": 1.4, "alpha_deg": 0.0})
    sup_high = evaluate_analytical_envelope({}, {"mach": 2.8, "alpha_deg": 0.0})
    assert sup_low["cd0"] > sup_high["cd0"]

    zero_alpha = evaluate_analytical_envelope({}, {"mach": 0.5, "alpha_deg": 0.0})
    six_alpha = evaluate_analytical_envelope({}, {"mach": 0.5, "alpha_deg": 6.0})
    assert six_alpha["cd"] > zero_alpha["cd"]
    assert six_alpha["cl"] > zero_alpha["cl"]


def test_compare_cfd_to_analytical_badges_and_cautions(tmp_path: Path) -> None:
    """Verify PASS/CAUTION status badges for OpenFoamCaseResult and dict rows."""
    ana = evaluate_analytical_envelope({}, {"mach": 0.25, "alpha_deg": 4.0})
    cond = FlowCondition(name="sub_a4", velocity=85.0, alpha_deg=4.0)
    passing_case = OpenFoamCaseResult(
        condition=cond,
        coefficients=Coefficients(
            cd=float(ana["cd"]) * 1.03,
            cl=float(ana["cl"]),
            cs=0.0,
            cm=np.array([0.0, 0.0, 0.0]),
            normal_force_coeff=float(ana["cn"]),
            center_of_pressure_x=float(ana["xcpMeters"]) + 0.01,
        ),
        reference_area=0.01767,
        reference_length=2.14,
        force=np.zeros(3),
        moment=np.zeros(3),
        case_dir=tmp_path,
        application="simpleFoam",
    )
    res_pass = compare_cfd_to_analytical([passing_case], {})
    assert res_pass["summary"]["passCount"] == 1
    assert res_pass["rows"][0]["badge"] == "PASS"

    outlier_dict = [
        {"Case": "outlier_a4.0", "Solver": "simpleFoam", "Cd": float(ana["cd"]) * 1.45, "Cl": 0.2, "Cmy": 0.1, "Mach": 0.25, "Reference length (m)": 2.14}
    ]
    res_fail = compare_cfd_to_analytical(outlier_dict, {})
    assert res_fail["rows"][0]["withinEnvelope"] is False
    assert res_fail["rows"][0]["badge"] == "CAUTION"
    assert res_fail["rows"][0]["cdDeltaPct"] == pytest.approx(45.0, abs=3.0)
