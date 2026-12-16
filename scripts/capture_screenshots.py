"""Capture up-to-date dark and light screenshots for RocketCFD Studio."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from typing import Any

from playwright.sync_api import sync_playwright

REPO_DIR = Path(__file__).resolve().parent.parent


def _launch_browser(pw: Any, extra_args: list[str] | None = None) -> Any:
    """Launch SwiftShader-enabled headless Chromium first, falling back to Edge channel."""
    launch_args = (
        list(extra_args)
        if extra_args is not None
        else ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"]
    )
    try:
        return pw.chromium.launch(headless=True, args=launch_args)
    except Exception:  # noqa: 10
        return pw.chromium.launch(channel="msedge", headless=True, args=launch_args)


def capture_screenshots(out_dir: Path, python_exe: str | None = None, include_extra_widths: bool = False) -> None:
    """Boot loopback WebView server and capture required Studio PNGs."""
    out_resolved = out_dir.expanduser().resolve()
    out_resolved.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmp_data:
        env = dict(os.environ)
        env["ROCKETCFD_DATA_DIR"] = tmp_data
        proc = subprocess.Popen(
            [python_exe or sys.executable, "-m", "rocketcfd.gui.web_app", "--headless-server", "0"],
            cwd=str(REPO_DIR),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            url = ""
            deadline = time.monotonic() + 25.0
            while time.monotonic() < deadline and proc.stdout is not None:
                line = proc.stdout.readline().strip()
                if line.startswith("READY "):
                    url = line.split(" ", 1)[1].strip()
                    break
            if not url:
                raise RuntimeError("RocketCFD headless server failed to start.")

            with sync_playwright() as pw:
                browser = _launch_browser(pw)
                context = browser.new_context(viewport={"width": 1440, "height": 900}, color_scheme="dark")
                page = context.new_page()
                page.goto(url, wait_until="networkidle")
                page.wait_for_selector('[id="kpi.panels"]:not(:has-text("--"))', timeout=20000)
                page.wait_for_timeout(900)
                page.screenshot(path=str(out_resolved / "01_main.png"), full_page=False)

                page.click('[data-testid="runner.settings_summary"]')
                page.click('[data-testid="flow.export_btn"]')
                page.wait_for_selector('[id="export.summary"]', timeout=15000)
                page.wait_for_timeout(300)
                page.screenshot(path=str(out_resolved / "03_export_dark.png"), full_page=False)

                page.fill('[data-testid="flow.altitude_input"]', "2000")
                page.fill('[data-testid="flow.velocity_input"]', "520")
                page.fill('[data-testid="flow.alpha_input"]', "3.0")
                page.click('[data-testid="flow.compute_btn"]')
                page.wait_for_selector('[data-testid="flow.compute_btn"]:not([disabled])', timeout=15000)
                page.click('[data-testid="tabs.solver_btn"]')
                page.wait_for_timeout(400)
                page.screenshot(path=str(out_resolved / "02_solver.png"), full_page=False)

                page.click('[data-testid="tabs.results_btn"]')
                page.click('[data-testid="results.load_sample_btn"]')
                page.wait_for_selector('[data-testid="results.load_sample_btn"]:not([disabled])', timeout=15000)
                page.wait_for_selector('[id="residuals.image"]:not([hidden])', timeout=15000)
                page.wait_for_timeout(400)
                page.screenshot(path=str(out_resolved / "04_results_dark.png"), full_page=False)

                page.click('[data-testid="tabs.viewport3d_btn"]')
                page.click('[data-testid="header.theme_toggle"]')
                page.wait_for_selector('[id="status.banner"]:not(:has-text("Evaluating"))', timeout=15000)
                page.wait_for_timeout(500)
                page.screenshot(path=str(out_resolved / "05_main_light.png"), full_page=False)

                if include_extra_widths:
                    for width, height, tag in ((768, 1024, "tablet"), (360, 800, "mobile")):
                        wctx = browser.new_context(viewport={"width": width, "height": height}, color_scheme="dark")
                        wpage = wctx.new_page()
                        wpage.goto(url, wait_until="networkidle")
                        wpage.wait_for_selector('[id="kpi.panels"]:not(:has-text("--"))', timeout=20000)
                        wpage.wait_for_timeout(700)
                        wpage.screenshot(path=str(out_resolved / f"extra_{tag}_dark.png"), full_page=False)
                        wctx.close()

                    nowebgl_browser = _launch_browser(pw, extra_args=["--disable-gpu", "--disable-3d-apis"])
                    nwctx = nowebgl_browser.new_context(viewport={"width": 1440, "height": 900}, color_scheme="dark")
                    nwpage = nwctx.new_page()
                    nwpage.goto(url, wait_until="networkidle")
                    nwpage.wait_for_selector('[id="viewport.fallback_note"]:not([hidden])', timeout=20000)
                    nwpage.wait_for_timeout(400)
                    nwpage.screenshot(path=str(out_resolved / "extra_webgl_off.png"), full_page=False)
                    nwctx.close()
                    nowebgl_browser.close()

                browser.close()
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()


def main() -> int:
    parser = argparse.ArgumentParser(description="Capture RocketCFD Studio desktop screenshots.")
    parser.add_argument("--out-dir", type=Path, default=REPO_DIR / "assets" / "screenshots")
    parser.add_argument("--py", default=None, help="Optional Python interpreter to launch GUI backend")
    parser.add_argument("--extra", action="store_true", help="Also capture tablet, mobile, and WebGL-off checks.")
    args = parser.parse_args()
    capture_screenshots(args.out_dir, python_exe=args.py, include_extra_widths=args.extra)
    sys.stdout.write(f"Saved RocketCFD screenshots into {args.out_dir}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
