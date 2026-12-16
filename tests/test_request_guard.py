"""Tests for HTTP loopback guard and /favicon.ico route."""
from __future__ import annotations

import http.client
from http import HTTPStatus
import json
import threading
import urllib.request

import pytest

from rocketcfd.gui.web_app import MAX_BODY_BYTES, request_rejection, start_server


@pytest.mark.parametrize(
    ("method", "headers", "expected_status"),
    [
        ("GET", {"Host": "127.0.0.1:5000"}, None),
        ("GET", {"Host": "localhost:5000"}, None),
        ("GET", {"Host": "evil.example"}, HTTPStatus.FORBIDDEN),
        ("GET", {"Host": "127.0.0.1:5001"}, HTTPStatus.FORBIDDEN),
        ("GET", {"Host": ""}, HTTPStatus.FORBIDDEN),
        (
            "POST",
            {
                "Host": "127.0.0.1:5000",
                "Origin": "http://127.0.0.1:5000",
                "Content-Type": "application/json; charset=utf-8",
                "Content-Length": "10",
            },
            None,
        ),
        (
            "POST",
            {
                "Host": "127.0.0.1:5000",
                "Origin": "http://evil.example",
                "Content-Type": "application/json",
                "Content-Length": "10",
            },
            HTTPStatus.FORBIDDEN,
        ),
        (
            "POST",
            {
                "Host": "127.0.0.1:5000",
                "Origin": "null",
                "Content-Type": "application/json",
                "Content-Length": "10",
            },
            HTTPStatus.FORBIDDEN,
        ),
        (
            "POST",
            {
                "Host": "127.0.0.1:5000",
                "Content-Type": "text/plain",
                "Content-Length": "10",
            },
            HTTPStatus.UNSUPPORTED_MEDIA_TYPE,
        ),
        (
            "POST",
            {
                "Host": "127.0.0.1:5000",
                "Content-Type": "application/json",
                "Content-Length": "abc",
            },
            HTTPStatus.BAD_REQUEST,
        ),
        (
            "POST",
            {
                "Host": "127.0.0.1:5000",
                "Content-Type": "application/json",
                "Content-Length": str(MAX_BODY_BYTES + 1),
            },
            HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
        ),
    ],
)
def test_request_rejection_matrix(
    method: str, headers: dict[str, str], expected_status: HTTPStatus | None
) -> None:
    """Reject foreign hosts, foreign origins, non-JSON POSTs, and invalid body sizes."""
    result = request_rejection(method, headers, 5000)
    if expected_status is None:
        assert result is None
    else:
        assert result is not None
        assert result[0] == expected_status


def test_live_server_guard_and_favicon() -> None:
    """Confirm live server blocks cross-origin POST while serving /favicon.ico and /api/defaults."""
    server, port = start_server(0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            conn.request(
                "POST",
                "/api/sweep/start",
                body=b"{}",
                headers={
                    "Host": "evil.example",
                    "Origin": "http://evil.example",
                    "Content-Type": "text/plain",
                    "Content-Length": "2",
                },
            )
            resp = conn.getresponse()
            body = json.loads(resp.read().decode("utf-8"))
            assert resp.status == HTTPStatus.FORBIDDEN
            assert body["ok"] is False
        finally:
            conn.close()

        with urllib.request.urlopen(f"http://127.0.0.1:{port}/favicon.ico", timeout=5) as fav_resp:
            assert fav_resp.status == 200
            assert len(fav_resp.read()) > 0

        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/defaults", timeout=5) as def_resp:
            assert def_resp.status == 200
            payload = json.loads(def_resp.read().decode("utf-8"))
            assert payload["ok"] is True
    finally:
        server.shutdown()
        server.server_close()
