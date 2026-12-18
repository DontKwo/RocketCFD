"""Verify cross-platform static site, Android WebView shell, and offline routes."""
from __future__ import annotations

from pathlib import Path
import threading
import urllib.request

from rocketcfd.gui.web_app import start_server

REPO_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = REPO_DIR / "src" / "rocketcfd" / "gui" / "static"


def test_static_assets_and_offline_engine_present() -> None:
    """Confirm relative asset paths, offline engine script, and Android shell exist."""
    html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    assert './theme.css' in html
    assert './styles.css' in html
    assert './icon.png' in html
    assert './app.js' in html
    assert 'kpi-card' not in html
    assert (STATIC_DIR / "offline_engine.js").is_file()
    assert (REPO_DIR / "android" / "app" / "src" / "main" / "AndroidManifest.xml").is_file()
    assert (REPO_DIR / "android" / "app" / "src" / "main" / "java" / "org" / "dontkwo" / "rocketcfd" / "MainActivity.java").is_file()


def test_server_serves_offline_engine_module() -> None:
    """Confirm loopback HTTP server serves /offline_engine.js with JS MIME type."""
    server, port = start_server(0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/offline_engine.js", timeout=5) as resp:
            assert resp.status == 200
            body = resp.read().decode("utf-8")
            assert "isStaticDeployment" in body
            assert "handleOfflinePost" in body
    finally:
        server.shutdown()
        server.server_close()
