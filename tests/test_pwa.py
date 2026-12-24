"""PWA shell: manifest, icons, service worker and offline page."""

import json
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parent.parent / "issues" / "static" / "issues"


def test_manifest_is_installable():
    manifest = json.loads((STATIC / "manifest.webmanifest").read_text())
    assert manifest["name"] == "CivicConnect"
    assert manifest["start_url"] == "/"
    assert manifest["scope"] == "/"
    assert manifest["display"] == "standalone"
    sizes = {icon["sizes"] for icon in manifest["icons"]}
    assert {"192x192", "512x512"} <= sizes
    assert any(icon.get("purpose") == "maskable" for icon in manifest["icons"])
    for icon in manifest["icons"]:
        assert icon["src"].startswith("/icons/")


def test_icons_are_real_pngs_with_declared_sizes():
    from io import BytesIO

    from PIL import Image

    from issues.icons import icon_png

    for size, maskable in [(192, False), (512, False), (512, True)]:
        with Image.open(BytesIO(icon_png(size, maskable))) as image:
            assert image.format == "PNG"
            assert image.size == (size, size)


def test_service_worker_never_caches_private_data():
    worker = (STATIC / "sw.js").read_text()
    # Only the shell list may be pre-cached; no API/account/report paths.
    shell = worker.split("const SHELL = [", 1)[1].split("];", 1)[0]
    assert "/offline/" in shell
    for private in ("/api/", "/account", "/reports", "/queue", "/notifications"):
        assert private not in shell
    assert 'request.method !== "GET"' in worker
    assert 'caches.match("/offline/")' in worker


@pytest.mark.django_db
def test_offline_and_service_worker_routes(client):
    offline = client.get("/offline/")
    assert offline.status_code == 200
    assert b"You are offline" in offline.content

    worker = client.get("/sw.js")
    assert worker.status_code == 200
    assert worker["Service-Worker-Allowed"] == "/"
    assert "javascript" in worker["Content-Type"]

    icon = client.get("/icons/icon-192.png")
    assert icon.status_code == 200
    assert icon["Content-Type"] == "image/png"
    assert client.get("/icons/nope.png").status_code == 404

    home = client.get("/")
    assert b"manifest.webmanifest" in home.content
    assert b"pwa.js" in home.content
    assert b"data-install-app" in home.content
