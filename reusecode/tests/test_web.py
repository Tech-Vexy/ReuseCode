"""Offline tests for the built-in web interface.

These drive the real request handler over an ephemeral loopback server, so they
need no Sprite, no GitHub credentials and no network access. Requests that would
reach the Sprite pipeline are stopped at validation, which is exactly the
behaviour the browser relies on.
"""

from __future__ import annotations

import threading
from http.server import ThreadingHTTPServer

import httpx
import pytest

from reusecode.main import _CHAT_PAGE, _make_handler


@pytest.fixture()
def web_url():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _make_handler(_CHAT_PAGE))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address
    try:
        yield f"http://{host}:{port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_root_serves_the_chat_page(web_url: str) -> None:
    resp = httpx.get(f"{web_url}/", timeout=5)
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/html")
    body = resp.text
    assert "<!doctype html>" in body
    assert 'id="messages"' in body
    assert 'data-mode="research"' in body
    assert 'id="sessionList"' in body
    assert 'id="lab"' in body
    assert 'id="findings"' in body
    assert 'id="intake"' in body
    assert "Discover before you generate" in body
    assert 'id="cmdPalette"' in body
    assert "/research" in body
    assert "composer shortcuts" in body.lower() or "Repositories from findings" in body
    assert "mode-seg" not in body
    assert "researches before coding" in body.lower() or "researches GitHub" in body


def test_index_html_is_served_like_root(web_url: str) -> None:
    assert httpx.get(f"{web_url}/index.html", timeout=5).status_code == 200


def test_healthz(web_url: str) -> None:
    resp = httpx.get(f"{web_url}/healthz", timeout=5)
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_unknown_get_is_404(web_url: str) -> None:
    assert httpx.get(f"{web_url}/nope", timeout=5).status_code == 404


def test_root_with_query_string_serves_page(web_url: str) -> None:
    """/?  must serve the page, not a 404 (guards against Fly redirect loops)."""
    resp = httpx.get(f"{web_url}/?", timeout=5)
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/html")


def test_chat_rejects_non_same_origin_requests(web_url: str) -> None:
    # No Origin header → rejected.
    resp = httpx.post(f"{web_url}/api/chat", json={"message": "hi"}, timeout=5)
    assert resp.status_code == 401
    assert "same-origin" in resp.json()["error"]


def test_chat_rejects_cross_origin_requests(web_url: str) -> None:
    # Mismatched Origin → rejected.
    resp = httpx.post(
        f"{web_url}/api/chat",
        json={"message": "hi"},
        headers={"Origin": "https://evil.example.com"},
        timeout=5,
    )
    assert resp.status_code == 401


def test_chat_rejects_empty_message_from_the_browser(web_url: str) -> None:
    # Sec-Fetch-Site is no longer required; Origin matching is enough.
    resp = httpx.post(
        f"{web_url}/api/chat",
        json={"message": "   "},
        headers={"Origin": web_url},
        timeout=5,
    )
    assert resp.status_code == 400
    assert resp.json()["error"] == "message is required"


def test_chat_rejects_non_object_body(web_url: str) -> None:
    resp = httpx.post(
        f"{web_url}/api/chat",
        content="[1,2,3]",
        headers={"Origin": web_url, "Content-Type": "application/json"},
        timeout=5,
    )
    assert resp.status_code == 400
    assert resp.json()["error"] == "request body must be a JSON object"


def test_run_validates_the_implement_flag(web_url: str) -> None:
    resp = httpx.post(f"{web_url}/api/run", json={"idea": "a small tool", "implement": "yes"}, timeout=5)
    assert resp.status_code == 400
    assert resp.json()["error"] == "implement must be a boolean"


def test_run_requires_an_idea(web_url: str) -> None:
    resp = httpx.post(f"{web_url}/api/run", json={"idea": ""}, timeout=5)
    assert resp.status_code == 400
    assert resp.json()["error"] == "message is required"


def test_unknown_post_is_404(web_url: str) -> None:
    assert httpx.post(f"{web_url}/api/nope", json={}, timeout=5).status_code == 404


def test_page_keeps_javascript_escapes_raw() -> None:
    # The page must be a raw string, otherwise ``\n`` collapses into a real
    # newline and the embedded JavaScript fails to parse.
    assert "indexOf('\\n\\n')" in _CHAT_PAGE
    assert ".split('\\n')" in _CHAT_PAGE


def test_built_static_index_and_assets_are_served(web_url: str) -> None:
    from pathlib import Path

    static_dir = Path(__file__).resolve().parents[1] / "static"
    index_file = static_dir / "index.html"
    assert index_file.is_file()
    html = index_file.read_text(encoding="utf-8")
    assert '<div id="root"></div>' in html

    js_assets = list(static_dir.glob("index-*.js"))
    css_assets = list(static_dir.glob("index-*.css"))
    assert js_assets and css_assets

    asset_resp = httpx.get(f"{web_url}/assets/{css_assets[0].name}", timeout=5)
    assert asset_resp.status_code == 200
    assert "text/css" in asset_resp.headers["content-type"]

    traversal = httpx.get(f"{web_url}/assets/../main.py", timeout=5)
    assert traversal.status_code == 404
