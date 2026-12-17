"""Unit tests for the OpenRocket (.ork) geometry importer and Studio endpoint."""
from __future__ import annotations

import base64
import io
import zipfile

import pytest

from rocketcfd.gui.studio_compute import import_ork_payload
from rocketcfd.ork_import import import_ork_bytes, parse_ork_xml

_SAMPLE_ORK_XML = """<?xml version='1.0' encoding='utf-8'?>
<openrocket version="1.9">
  <rocket>
    <name>Test Sounding Rocket</name>
    <subcomponents>
      <stage>
        <subcomponents>
          <nosecone>
            <shape>haack</shape>
            <shapeparameter>0.3333</shapeparameter>
            <length>0.48</length>
            <aftradius>auto 0.06</aftradius>
          </nosecone>
          <bodytube>
            <length>1.20</length>
            <radius>0.06</radius>
            <subcomponents>
              <trapezoidfinset>
                <fincount>4</fincount>
                <rootchord>0.22</rootchord>
                <tipchord>0.10</tipchord>
                <height>0.11</height>
                <sweeplength>0.08</sweeplength>
                <thickness>0.005</thickness>
              </trapezoidfinset>
            </subcomponents>
          </bodytube>
          <transition>
            <length>0.12</length>
            <foreradius>0.06</foreradius>
            <aftradius>0.042</aftradius>
          </transition>
        </subcomponents>
      </stage>
    </subcomponents>
  </rocket>
</openrocket>
"""


def test_parse_ork_xml_extracts_rocket_components() -> None:
    """Read nosecone, body tube, transition boattail, and trapezoidal fins from XML."""
    params = parse_ork_xml(_SAMPLE_ORK_XML)
    assert params["name"] == "Test Sounding Rocket"
    assert params["nosecone_shape"] == "lv_haack"
    assert params["nosecone_length"] == pytest.approx(0.48)
    assert params["body_length"] == pytest.approx(1.20)
    assert params["diameter"] == pytest.approx(0.12)
    assert params["fin_count"] == 4
    assert params["fin_span"] == pytest.approx(0.11)
    assert params["fin_root_chord"] == pytest.approx(0.22)
    assert params["fin_tip_chord"] == pytest.approx(0.10)
    assert params["fin_sweep"] == pytest.approx(0.08)
    assert params["boattail_enabled"] is True
    assert params["boattail_length"] == pytest.approx(0.12)
    assert params["boattail_aft_diameter"] == pytest.approx(0.084)


def test_import_ork_bytes_handles_zipped_archive_and_payload() -> None:
    """Support zipped .ork archives and assemble a 3D PanelMesh in Studio payload."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("rocket.ork", _SAMPLE_ORK_XML)
    params = import_ork_bytes(buf.getvalue())
    assert params["nosecone_shape"] == "lv_haack"

    payload = {
        "fileName": "sounding.ork",
        "fileBase64": base64.b64encode(buf.getvalue()).decode("ascii"),
    }
    resp, panel = import_ork_payload(payload)
    assert resp["ok"] is True
    assert panel is not None
    assert panel.panel_count > 100
    assert resp["orkParams"]["diameter"] == pytest.approx(0.12)


def test_import_ork_rejects_doctype_and_corrupt_bytes() -> None:
    """Reject DOCTYPE declarations and invalid non-ORK payloads cleanly."""
    with pytest.raises(ValueError, match="Unsafe DOCTYPE"):
        import_ork_bytes(b"<!DOCTYPE foo><openrocket/>")
    with pytest.raises(ValueError, match="Unrecognized OpenRocket"):
        import_ork_bytes(b"not valid xml or zip")
