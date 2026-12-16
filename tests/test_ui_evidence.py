"""Verify every data-testid control in index.html has recorded interaction evidence."""
from __future__ import annotations

import json
from pathlib import Path
import re

REPO_DIR = Path(__file__).resolve().parent.parent


def test_every_html_control_has_evidence() -> None:
    """Ensure every static data-testid element in index.html appears once in ui_evidence.json."""
    html_text = (REPO_DIR / "src" / "rocketcfd" / "gui" / "static" / "index.html").read_text(encoding="utf-8")
    html_ids = re.findall(r'data-testid="([^"]+)"', html_text)
    assert len(html_ids) == len(set(html_ids)), "Duplicate data-testid found in index.html"

    evidence = json.loads((REPO_DIR / "tests" / "ui_evidence.json").read_text(encoding="utf-8"))
    recorded_ids = [entry["control_id"] for entry in evidence.get("interactions", [])]
    missing = set(html_ids) - set(recorded_ids)
    assert not missing, f"Controls missing from tests/ui_evidence.json: {sorted(missing)}"
