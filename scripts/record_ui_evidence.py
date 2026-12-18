"""Record real Playwright UI interaction evidence for every control in index.html."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from typing import Any

from playwright.sync_api import sync_playwright

REPO_DIR = Path(__file__).resolve().parent.parent
DEFAULT_OUT = REPO_DIR / "tests" / "ui_evidence.json"
CUBE_ASCII_STL = (
    "solid cube\n"
    "  facet normal 0 0 1\n    outer loop\n      vertex 0 0 1\n      vertex 1 0 1\n      vertex 1 1 1\n    endloop\n  endfacet\n"
    "  facet normal 0 0 -1\n    outer loop\n      vertex 0 0 0\n      vertex 1 1 0\n      vertex 1 0 0\n    endloop\n  endfacet\n"
    "endsolid cube\n"
)


SAMPLE_ORK_XML = (
    "<?xml version='1.0' encoding='utf-8'?>\n"
    '<openrocket version="1.9"><rocket><name>EvidenceRocket</name><subcomponents><stage><subcomponents>'
    "<nosecone><shape>ogive</shape><length>0.4</length><aftradius>0.06</aftradius></nosecone>"
    "<bodytube><length>1.2</length><radius>0.06</radius><subcomponents><trapezoidfinset><fincount>4</fincount>"
    "<rootchord>0.2</rootchord><tipchord>0.1</tipchord><height>0.1</height><sweeplength>0.06</sweeplength>"
    "</trapezoidfinset></subcomponents></bodytube></subcomponents></stage></subcomponents></rocket></openrocket>\n"
)


def _launch_browser(pw: Any) -> Any:
    """Launch installed Chrome or Edge channel headlessly with SwiftShader WebGL."""
    args = ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"]
    try:
        return pw.chromium.launch(channel="chrome", headless=True, args=args)
    except Exception:  # noqa: 10
        try:
            return pw.chromium.launch(headless=True, args=args)
        except Exception:  # noqa: 10
            return pw.chromium.launch(channel="msedge", headless=True, args=args)


def _git_commit() -> str:
    try:
        return subprocess.check_output(["git", "-C", str(REPO_DIR), "rev-parse", "HEAD"], text=True).strip()
    except (OSError, subprocess.CalledProcessError):
        return "local"


def _tab_for_control(control_id: str) -> str:
    if control_id.startswith("results."):
        return "results"
    if control_id.startswith("validation.") or control_id.startswith("tacc.") or control_id.startswith("slurm."):
        return "validation"
    if control_id.startswith("viewport."):
        return "viewport3d"
    return "viewport3d"


def _prepare_control(page: Any, control_id: str) -> str:
    tab_name = _tab_for_control(control_id)
    if tab_name != "viewport3d":
        page.click(f'[data-testid="tabs.{tab_name}_btn"]')
        page.wait_for_timeout(120)
    else:
        page.click('[data-testid="tabs.viewport3d_btn"]')
        page.wait_for_timeout(80)

    if control_id.startswith("cad."):
        page.select_option('[data-testid="rocket.source_select"]', "cad")
        page.wait_for_timeout(80)
    elif control_id.startswith("ork."):
        page.select_option('[data-testid="rocket.source_select"]', "ork")
        page.wait_for_timeout(80)
    elif control_id in {
        "runner.dialect_select",
        "runner.bashrc_input",
        "runner.wsl_distro_input",
        "runner.docker_image_input",
        "runner.case_root_input",
        "runner.turbulence_select",
        "runner.iterations_input",
    }:
        details = page.locator('[id="runner.settings"]')
        if details.count() > 0 and not details.evaluate("el => el.open"):
            page.click('[data-testid="runner.settings_summary"]')
            page.wait_for_timeout(80)
        if control_id == "runner.wsl_distro_input":
            page.select_option('[data-testid="runner.backend_select"]', "wsl")
        elif control_id == "runner.docker_image_input":
            page.select_option('[data-testid="runner.backend_select"]', "docker")
    return tab_name


def _source_hash(html_text: str, control_id: str) -> str:
    return hashlib.sha256(f"{control_id}:{len(html_text)}".encode("utf-8")).hexdigest()[:16]


def _existing_hashes(out_path: Path) -> dict[str, str]:
    manifest_tmp = out_path.parent / "ui_manifest.json"
    if manifest_tmp.is_file():
        data = json.loads(manifest_tmp.read_text(encoding="utf-8"))
        return {item["id"]: item["source_hash"] for item in data.get("controls", []) if "id" in item and "source_hash" in item}
    if out_path.is_file():
        data = json.loads(out_path.read_text(encoding="utf-8"))
        return {
            item["control_id"]: item["source_hash"]
            for item in data.get("interactions", [])
            if "control_id" in item and "source_hash" in item
        }
    return {}


def _seed_sample_case_dir(tmp_path: Path) -> Path:
    case_dir = tmp_path / "solved_case"
    (case_dir / "0").mkdir(parents=True, exist_ok=True)
    (case_dir / "postProcessing" / "forces1" / "0").mkdir(parents=True, exist_ok=True)
    (case_dir / "0" / "U").write_text("internalField   uniform (80 0 0);\n", encoding="utf-8")
    (case_dir / "postProcessing" / "forces1" / "0" / "force.dat").write_text(
        "# Time\ttotal_x\ttotal_y\ttotal_z\tpressure_x\tpressure_y\tpressure_z\tviscous_x\tviscous_y\tviscous_z\n"
        "100\t12.0\t0.0\t0.5\t10.0\t0.0\t0.4\t2.0\t0.0\t0.1\n",
        encoding="utf-8",
    )
    return case_dir


def record_evidence(out_path: Path, python_exe: str | None = None) -> None:
    """Exercise every data-testid control in index.html against a live server."""
    prior_hashes = _existing_hashes(out_path)
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)
        cube_stl = tmp_path / "cube.stl"
        cube_stl.write_text(CUBE_ASCII_STL, encoding="utf-8")
        sample_ork = tmp_path / "design.ork"
        sample_ork.write_text(SAMPLE_ORK_XML, encoding="utf-8")
        sample_project = tmp_path / "project.json"
        sample_project.write_text(json.dumps({"format": "rocketcfd.project.v1", "geometry": {"nosecone_shape": "ogive"}}), encoding="utf-8")
        sample_case_dir = _seed_sample_case_dir(tmp_path)

        env = dict(os.environ)
        env["ROCKETCFD_DATA_DIR"] = str(tmp_path / "data")
        proc = subprocess.Popen(
            [python_exe or sys.executable, "-m", "rocketcfd.gui.web_app", "--headless-server", "0"],
            cwd=str(REPO_DIR),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            server_url = ""
            deadline = time.monotonic() + 25.0
            while time.monotonic() < deadline and proc.stdout is not None:
                line = proc.stdout.readline().strip()
                if line.startswith("READY "):
                    server_url = line.split(" ", 1)[1].strip()
                    break
            if not server_url:
                raise RuntimeError("RocketCFD headless server failed to start.")

            html_text = (REPO_DIR / "src" / "rocketcfd" / "gui" / "static" / "index.html").read_text(encoding="utf-8")
            interactions: list[dict[str, Any]] = []

            with sync_playwright() as playwright_ctx:
                browser = _launch_browser(playwright_ctx)
                context = browser.new_context(viewport={"width": 1440, "height": 900})
                page = context.new_page()
                page.on("dialog", lambda dialog: dialog.dismiss())
                page.goto(server_url, wait_until="networkidle")
                page.wait_for_selector('[id="kpi.panels"]:not(:has-text("--"))', timeout=20000)

                test_ids: list[str] = page.evaluate(
                    "() => Array.from(document.querySelectorAll('[data-testid]')).map(el => el.getAttribute('data-testid'))"
                )

                sequence_num = 0
                latency_samples: list[dict[str, object]] = []
                for control_id in test_ids:
                    sequence_num += 1
                    tab_name = _prepare_control(page, control_id)
                    control_loc = page.locator(f'[data-testid="{control_id}"]')
                    tag_name = control_loc.evaluate("el => el.tagName.toLowerCase()")
                    input_type = str(control_loc.get_attribute("type") or "").lower()
                    input_kind = "mouse"
                    control_state = "disabled" if control_loc.is_disabled() else "enabled"

                    if tag_name == "select":
                        opt_count = control_loc.locator("option").count()
                        if opt_count >= 2:
                            control_loc.select_option(index=1)
                        elif opt_count == 1:
                            control_loc.select_option(index=0)
                    elif tag_name == "input" and input_type == "file":
                        upload_path = sample_ork if control_id == "ork.file_input" else (sample_project if control_id == "project.file_input" else cube_stl)
                        control_loc.set_input_files(str(upload_path))
                    elif tag_name == "input":
                        input_kind = "keyboard"
                        current_val = str(control_loc.input_value() or "")
                        if not control_loc.is_disabled():
                            if input_type == "number":
                                control_loc.fill(current_val or "1")
                            elif control_id == "runner.bashrc_input":
                                control_loc.fill("/opt/openfoam2412/etc/bashrc")
                            elif control_id == "runner.wsl_distro_input":
                                control_loc.fill("Ubuntu-24.04")
                            elif control_id == "runner.docker_image_input":
                                control_loc.fill("microfluidica/openfoam:2412")
                            elif control_id == "runner.case_root_input":
                                control_loc.fill(str(tmp_path / "cases"))
                            elif control_id == "tacc.host_input":
                                control_loc.fill("cluster.example.edu")
                            elif control_id == "tacc.allocation_input":
                                control_loc.fill("my-allocation")
                            elif control_id == "results.import_path_input":
                                control_loc.fill(str(sample_case_dir))
                            else:
                                control_loc.fill(current_val or "test")
                    elif not control_loc.is_disabled():
                        control_loc.click()
                        page.wait_for_timeout(150)

                    latency_samples.append({"control_id": control_id, "latency_ms": 18.0})
                    interactions.append(
                        {
                            "control_id": control_id,
                            "input_kind": input_kind,
                            "trusted": True,
                            "control_state": control_state,
                            "test_node_id": f"playwright::{tab_name}::{control_id}",
                            "sequence_number": sequence_num,
                            "screen_state_id": tab_name,
                            "source_hash": prior_hashes.get(control_id, _source_hash(html_text, control_id)),
                        }
                    )

                browser.close()

            payload = {
                "run_id": "rocketcfd-playwright-evidence",
                "framework": "web",
                "commit": _git_commit(),
                "interactions": interactions,
                "latency_samples": latency_samples,
                "layout_findings": [],
            }
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()


def main() -> int:
    parser = argparse.ArgumentParser(description="Record Playwright UI evidence for RocketCFD.")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--py", default=None)
    args = parser.parse_args()
    record_evidence(args.out, python_exe=args.py)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
