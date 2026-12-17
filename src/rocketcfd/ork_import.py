"""OpenRocket (.ork) design importer mapping airframe components into RocketCFD parameters."""
from __future__ import annotations

import io
from typing import Any
import xml.etree.ElementTree as ET
import xml.parsers.expat as expat
import zipfile

from rocketcfd.templates_geometry import (
    NOSECONE_CONIC,
    NOSECONE_LV_HAACK,
    NOSECONE_OGIVE,
    NOSECONE_VON_KARMAN,
)

MAX_ORK_BYTES = 16 * 1024 * 1024

_ORK_NOSE_MAP: dict[str, str] = {
    "conical": NOSECONE_CONIC,
    "conic": NOSECONE_CONIC,
    "ogive": NOSECONE_OGIVE,
    "lv_haack": NOSECONE_LV_HAACK,
    "lv-haack": NOSECONE_LV_HAACK,
    "vonkarman": NOSECONE_VON_KARMAN,
    "von_karman": NOSECONE_VON_KARMAN,
    "haack": NOSECONE_VON_KARMAN,
    "ellipsoid": NOSECONE_OGIVE,
    "power": NOSECONE_OGIVE,
    "parabolic": NOSECONE_OGIVE,
}


def _parse_positive_float(elem: ET.Element | None, default: float = 0.0) -> float:
    """Extract a positive float value from an OpenRocket XML child element."""
    if elem is None or elem.text is None:
        return default
    raw = elem.text.strip().lower()
    if not raw or raw.startswith("auto"):
        return default
    parsed_val = float(raw)
    return parsed_val if parsed_val > 0.0 else default


def _parse_radius_m(elem: ET.Element | None, fallback_radius: float = 0.0) -> float:
    """Read OpenRocket radius element text, supporting optional 'auto <val>' values."""
    if elem is None or elem.text is None:
        return fallback_radius
    raw = elem.text.strip().lower()
    if not raw:
        return fallback_radius
    if raw.startswith("auto"):
        parts = raw.split()
        if len(parts) > 1:
            try:
                parsed_val = float(parts[1])
                return parsed_val if parsed_val > 0.0 else fallback_radius
            except ValueError:
                return fallback_radius
        return fallback_radius
    parsed_val = float(raw)
    return parsed_val if parsed_val > 0.0 else fallback_radius


def extract_ork_xml(raw_bytes: bytes) -> str:
    """Extract XML text from raw XML or zipped OpenRocket (.ork) file bytes."""
    if len(raw_bytes) > MAX_ORK_BYTES:
        raise ValueError("OpenRocket file exceeds 16 MB size limit.")
    stripped = raw_bytes.lstrip()
    if stripped.startswith(b"<"):
        xml_bytes = raw_bytes
    elif zipfile.is_zipfile(io.BytesIO(raw_bytes)):
        with zipfile.ZipFile(io.BytesIO(raw_bytes), "r") as archive:
            candidates = [name for name in archive.namelist() if name.lower().endswith((".ork", ".xml"))]
            if not candidates:
                raise ValueError("OpenRocket archive contains no .ork or .xml rocket definition.")
            info = archive.getinfo(candidates[0])
            if info.file_size > MAX_ORK_BYTES:
                raise ValueError("OpenRocket inner XML exceeds 16 MB size limit.")
            xml_bytes = archive.read(candidates[0])
    else:
        raise ValueError("Unrecognized OpenRocket (.ork) file: expected XML or zipped archive.")

    decoded = xml_bytes.decode("utf-8", errors="replace")
    upper_head = decoded[:2048].upper()
    if "<!DOCTYPE" in upper_head or "<!ENTITY" in upper_head:
        raise ValueError("Unsafe DOCTYPE/ENTITY declaration in OpenRocket XML.")
    return decoded


def _reject_xml_declaration(*_args: Any, **_kwargs: Any) -> None:
    """Abort XML parsing if any DTD or entity declaration is encountered."""
    raise ValueError("Unsafe DTD or entity declaration in OpenRocket XML.")


def _parse_safe_xml_tree(xml_text: str) -> ET.Element:
    """Parse XML text using expat with DTD/entity declarations forbidden."""
    stack: list[ET.Element] = []
    root_elem: list[ET.Element] = []

    def _start_elem(name: str, attrs: dict[str, str]) -> None:
        elem = ET.Element(name, attrs)
        if stack:
            stack[-1].append(elem)
        else:
            root_elem.append(elem)
        stack.append(elem)

    def _end_elem(_name: str) -> None:
        if stack:
            stack.pop()

    def _char_data(data: str) -> None:
        if not stack:
            return
        parent = stack[-1]
        if len(parent) > 0:
            last_child = parent[-1]
            last_child.tail = (last_child.tail or "") + data
        else:
            parent.text = (parent.text or "") + data

    parser = expat.ParserCreate()
    parser.StartElementHandler = _start_elem
    parser.EndElementHandler = _end_elem
    parser.CharacterDataHandler = _char_data
    parser.StartDoctypeDeclHandler = _reject_xml_declaration
    parser.EntityDeclHandler = _reject_xml_declaration
    parser.UnparsedEntityDeclHandler = _reject_xml_declaration
    parser.ExternalEntityRefHandler = _reject_xml_declaration
    try:
        parser.Parse(xml_text, True)
    except expat.ExpatError as exc:
        raise ValueError(f"Malformed OpenRocket XML: {exc}") from exc
    if not root_elem:
        raise ValueError("Malformed OpenRocket XML: empty document.")
    return root_elem[0]


def parse_ork_xml(xml_text: str) -> dict[str, Any]:
    """Parse OpenRocket XML into normalized RocketCFD geometry builder parameters."""
    root = _parse_safe_xml_tree(xml_text)

    rocket_elem = root.find(".//rocket")
    name_elem = rocket_elem.find("name") if rocket_elem is not None else None
    design_name = name_elem.text.strip() if name_elem is not None and name_elem.text else "OpenRocket Design"

    nose_shape = NOSECONE_OGIVE
    nose_length = 0.0
    nose_aft_radius = 0.0
    body_length = 0.0
    body_radius = 0.0

    fin_count = 4
    fin_span = 0.0
    fin_root = 0.0
    fin_tip = 0.0
    fin_sweep = 0.0
    fin_thickness = 0.0

    boattail_enabled = False
    boattail_length = 0.0
    boattail_aft_radius = 0.0

    nose_elem = root.find(".//nosecone")
    if nose_elem is not None:
        raw_shape = (nose_elem.findtext("shape") or "ogive").strip().lower()
        if raw_shape in {"haack", "haack_series"}:
            shape_param = float(nose_elem.findtext("shapeparameter") or 0.0)
            nose_shape = NOSECONE_LV_HAACK if abs(shape_param - (1.0 / 3.0)) < 0.1 else NOSECONE_VON_KARMAN
        else:
            nose_shape = _ORK_NOSE_MAP.get(raw_shape, NOSECONE_OGIVE)
        nose_length = _parse_positive_float(nose_elem.find("length"), 0.0)
        nose_aft_radius = _parse_radius_m(nose_elem.find("aftradius"), 0.0)

    for tube in root.findall(".//bodytube"):
        body_length += _parse_positive_float(tube.find("length"), 0.0)
        body_radius = max(body_radius, _parse_radius_m(tube.find("radius"), 0.0))

    max_radius = max(body_radius, nose_aft_radius)
    if max_radius <= 0.0:
        raise ValueError("OpenRocket file must contain at least one nosecone or body tube with non-zero dimensions.")

    finset = root.find(".//trapezoidfinset")
    if finset is not None:
        raw_count = finset.findtext("fincount")
        if raw_count is not None:
            fin_count = max(3, min(8, int(float(raw_count.strip()))))
        fin_span = _parse_positive_float(finset.find("height"), 0.0)
        fin_root = _parse_positive_float(finset.find("rootchord"), 0.0)
        fin_tip = _parse_positive_float(finset.find("tipchord"), 0.0)
        fin_sweep = _parse_positive_float(finset.find("sweeplength"), 0.0)
        fin_thickness = _parse_positive_float(finset.find("thickness"), 0.0)
    else:
        elliptical = root.find(".//ellipticalfinset")
        if elliptical is not None:
            raw_count = elliptical.findtext("fincount")
            if raw_count is not None:
                fin_count = max(3, min(8, int(float(raw_count.strip()))))
            fin_span = _parse_positive_float(elliptical.find("height"), 0.0)
            fin_root = _parse_positive_float(elliptical.find("rootchord"), 0.0)
            fin_tip = max(0.01, fin_root * 0.5) if fin_root > 0.0 else 0.0
            fin_sweep = fin_root * 0.35 if fin_root > 0.0 else 0.0
            fin_thickness = _parse_positive_float(elliptical.find("thickness"), 0.0)

    transitions = root.findall(".//transition")
    if transitions:
        last_trans = transitions[-1]
        trans_len = _parse_positive_float(last_trans.find("length"), 0.0)
        fore_r = _parse_radius_m(last_trans.find("foreradius"), max_radius)
        aft_r = _parse_radius_m(last_trans.find("aftradius"), fore_r)
        if trans_len > 0.0 and aft_r < fore_r * 0.99:
            boattail_enabled = True
            boattail_length = trans_len
            boattail_aft_radius = max(0.005, aft_r)

    diameter = round(max_radius * 2.0, 5)
    params: dict[str, Any] = {
        "name": design_name,
        "nosecone_shape": nose_shape,
        "nosecone_length": round(nose_length if nose_length > 0.0 else diameter * 3.0, 5),
        "body_length": round(body_length if body_length > 0.0 else diameter * 6.0, 5),
        "diameter": diameter,
        "fin_count": fin_count,
        "fin_span": round(fin_span if fin_span > 0.0 else diameter * 0.9, 5),
        "fin_root_chord": round(fin_root if fin_root > 0.0 else diameter * 1.5, 5),
        "fin_tip_chord": round(fin_tip if fin_tip > 0.0 else diameter * 0.7, 5),
        "fin_sweep": round(fin_sweep if fin_sweep > 0.0 else diameter * 0.5, 5),
        "fin_thickness": round(fin_thickness if fin_thickness > 0.0 else 0.006, 5),
        "boattail_enabled": boattail_enabled,
        "boattail_length": round(boattail_length if boattail_enabled else 0.0, 5),
        "boattail_aft_diameter": round((boattail_aft_radius * 2.0) if boattail_enabled else diameter, 5),
    }
    return params


def import_ork_bytes(raw_bytes: bytes) -> dict[str, Any]:
    """Parse OpenRocket (.ork) raw or zipped bytes into RocketCFD parameters."""
    return parse_ork_xml(extract_ork_xml(raw_bytes))
