"""Tests for the Liveticker v2 PWA shell: worker, manifest and icons."""

import json
import os
import re
import shutil
import struct
import subprocess
import tempfile

import league_manager
import pytest
from packaging.version import Version
from django.contrib.staticfiles import finders
from django.core.exceptions import ImproperlyConfigured
from django.test import RequestFactory
from django.urls import reverse
from django_webtest import WebTest

from liveticker import views
from liveticker.constants import LIVETICKER_V2_HOME, LIVETICKER_V2_SW

MANIFEST = "liveticker/v2/manifest.webmanifest"
# Build output: gitignored, produced by `npm --prefix liveticker run build:v2`.
BUILD_DIR = "liveticker/v2/js"
BUILD_ENTRY = "liveticker/v2/js/liveticker-v2.js"
APP_SHELL = "liveticker/v2/app-shell.html"


def _static_file(asset):
    path = finders.find(asset)
    assert path is not None, f"{asset} does not resolve through the static finders"
    with open(path, "rb") as handle:
        return handle.read()


def _png_size(data):
    assert data[:8] == b"\x89PNG\r\n\x1a\n", "not a PNG"
    width, height = struct.unpack(">II", data[16:24])
    return width, height


class TestManifest:
    def test_manifest_describes_the_v2_scope(self):
        manifest = json.loads(_static_file(MANIFEST))

        assert manifest["id"] == "/liveticker/v2/"
        assert manifest["name"] == "LeagueSphere Liveticker"
        assert manifest["short_name"] == "Liveticker"
        assert manifest["start_url"] == "/liveticker/v2/"
        assert manifest["scope"] == "/liveticker/v2/"
        assert manifest["display"] == "standalone"
        assert manifest["lang"] == "de"
        assert manifest["background_color"] == "#f3f5f7"
        assert manifest["theme_color"] == "#26313a"

    def test_icons_are_pngs_of_the_declared_size(self):
        manifest = json.loads(_static_file(MANIFEST))
        sizes = {}

        for icon in manifest["icons"]:
            assert icon["type"] == "image/png"
            data = _static_file(f"liveticker/v2/{icon['src']}")
            width, height = _png_size(data)
            sizes[icon["sizes"]] = (width, height)
            assert f"{width}x{height}" == icon["sizes"]

        assert sizes == {"192x192": (192, 192), "512x512": (512, 512)}

    def test_the_maskable_icon_is_a_dedicated_padded_512(self):
        manifest = json.loads(_static_file(MANIFEST))

        maskable = [icon for icon in manifest["icons"] if "maskable" in icon["purpose"]]

        assert [icon["sizes"] for icon in maskable] == ["512x512"]
        assert maskable[0]["src"] == "icons/icon-512-maskable.png"
        assert _png_size(_static_file(f"liveticker/v2/{maskable[0]['src']}")) == (
            512,
            512,
        )
        any_icons = [icon for icon in manifest["icons"] if "any" in icon["purpose"]]
        assert [icon["src"] for icon in any_icons] == [
            "icons/icon-192.png",
            "icons/icon-512.png",
        ]


class TestPageLinks(WebTest):
    def test_v2_page_links_the_manifest_and_the_app_identity(self):
        response = self.app.get(reverse(LIVETICKER_V2_HOME))

        assert 'rel="manifest"' in response.text
        assert "/static/liveticker/v2/manifest.webmanifest" in response.text
        assert 'name="color-scheme"' in response.text
        assert 'name="theme-color"' in response.text
        assert 'content="#f3f5f7"' in response.text
        assert 'content="#111820"' in response.text
        assert 'rel="apple-touch-icon"' in response.text
        assert "/static/liveticker/v2/icons/icon-192.png" in response.text
        assert f'content="{league_manager.__version__}" name="app-version"' in (
            response.text
        )


class TestServiceWorkerView(WebTest):
    def test_worker_is_served_anonymously_without_a_login_redirect(self):
        response = self.app.get(reverse(LIVETICKER_V2_SW), status=200)

        assert response.content_type == "application/javascript"
        assert response.headers["Cache-Control"] == "no-cache"
        assert "{{" not in response.text, "template placeholders left unrendered"

    def test_worker_is_javascript_with_an_explicit_charset(self):
        response = self.app.get(reverse(LIVETICKER_V2_SW))

        assert (
            response.headers["Content-Type"] == "application/javascript; charset=utf-8"
        )

    def test_worker_lives_on_the_app_scope(self):
        assert reverse(LIVETICKER_V2_SW) == "/liveticker/v2/sw.js"

    def test_worker_carries_the_cache_version(self):
        response = self.app.get(reverse(LIVETICKER_V2_SW))

        assert f'const CACHE_VERSION = "{views.cache_version()}";' in response.text
        # The release version is part of the stamp, so a deploy is visible.
        # Package metadata normalizes pre-releases (`6.37.1-rc.1` →
        # `6.37.1rc1`), so compare by PEP 440, not the raw string.
        app_version, _, _ = views.cache_version().partition("@")
        assert Version(app_version) == Version(league_manager.__version__)

    def test_worker_gives_the_precache_its_own_cache_name(self):
        source = self.app.get(reverse(LIVETICKER_V2_SW)).text

        assert 'const PRECACHE_PREFIX = CACHE_PREFIX + "precache-";' in source
        assert 'const RUNTIME_PREFIX = CACHE_PREFIX + "runtime-";' in source
        assert "const PRECACHE_NAME = PRECACHE_PREFIX + CACHE_VERSION;" in source

    def _rendered_precache(self):
        response = self.app.get(reverse(LIVETICKER_V2_SW))
        marker = "const PRECACHE_URLS = "
        start = response.text.index(marker) + len(marker)
        precache, _ = json.JSONDecoder().raw_decode(response.text[start:])
        return precache

    def test_worker_precaches_the_app_shell_and_committed_statics_only(self):
        precache = self._rendered_precache()

        assert "/static/liveticker/v2/app-shell.html" in precache
        for url in precache:
            assert url.startswith("/static/liveticker/v2/"), url
            assert "/api/" not in url, url
            assert not url.startswith(views.LIVETICKER_V2_SCOPE), url

    @pytest.mark.skipif(
        finders.find(BUILD_ENTRY) is None,
        reason="frontend build missing: run `npm --prefix liveticker run build:v2`",
    )
    def test_worker_precache_includes_the_build_output_when_it_exists(self):
        precache = self._rendered_precache()

        assert f"/static/{BUILD_ENTRY}" in precache
        build_directory = os.path.dirname(finders.find(BUILD_ENTRY))
        built = {
            f"/static/{BUILD_DIR}/{name}"
            for name in os.listdir(build_directory)
            if os.path.isfile(os.path.join(build_directory, name))
        }
        assert built <= set(precache), built - set(precache)

    def test_worker_never_caches_api_stream_card_pngs_or_non_get(self):
        source = self.app.get(reverse(LIVETICKER_V2_SW)).text

        # /api/ bails out before any respondWith(): live data is never cached.
        assert 'if (url.pathname.startsWith("/api/")) {\n    return;\n  }' in source
        # Result cards are per-game images behind one URL; a cached copy would
        # show yesterday's score.
        assert "RESULT_CARD_PREFIX" in source
        assert (
            "if (url.pathname.startsWith(RESULT_CARD_PREFIX)) {\n    return;\n  }"
            in (source)
        )
        assert 'if (request.method !== "GET")' in source
        # Navigations are the only HTML path, and they store nothing.
        navigation = source.split("async function networkFirstNavigation", 1)[1]
        navigation = navigation.split("async function networkFirstStatic", 1)[0]
        assert "cache.put" not in navigation
        assert "APP_SHELL_URL" in navigation
        # Only static assets are written, and only successful same-origin ones.
        static_handler = source.split("async function networkFirstStatic", 1)[1]
        assert "cache.put(request, response.clone())" in static_handler

    def test_navigation_falls_back_to_the_static_app_shell(self):
        source = self.app.get(reverse(LIVETICKER_V2_SW)).text
        navigation = source.split("async function networkFirstNavigation", 1)[1]
        navigation = navigation.split("async function networkFirstStatic", 1)[0]

        assert "matchPrecache(APP_SHELL_URL)" in navigation
        assert "OFFLINE_URL" in navigation
        assert "fetchWithTimeout(request, NAVIGATION_TIMEOUT_MS)" in navigation

    def test_navigation_timeout_is_about_four_seconds(self):
        source = self.app.get(reverse(LIVETICKER_V2_SW)).text

        assert "const NAVIGATION_TIMEOUT_MS = 4000;" in source
        assert "new AbortController()" in source

    def test_bare_app_scope_without_a_trailing_slash_is_a_navigation(self):
        source = self.app.get(reverse(LIVETICKER_V2_SW)).text

        assert 'APP_SCOPE.replace(/\\/+$/, "")' in source
        assert "pathname === APP_SCOPE_BARE" in source

    def test_old_caches_are_dropped_on_activate(self):
        source = self.app.get(reverse(LIVETICKER_V2_SW)).text
        activate = source.split('addEventListener("activate"', 1)[1]

        assert "key !== PRECACHE_NAME" in activate
        assert "key !== RUNTIME_NAME" in activate
        assert "clients.claim" in activate
        assert "skipWaiting" in source

    def test_rendered_worker_is_valid_javascript(self):
        node = shutil.which("node")
        if node is None:
            pytest.skip(
                "node is not installed here; src/v2/__tests__/swWorker.test.ts "
                "executes the worker"
            )

        body = self.app.get(reverse(LIVETICKER_V2_SW)).text
        with tempfile.NamedTemporaryFile(
            "w", suffix=".js", delete=False, encoding="utf-8"
        ) as handle:
            handle.write(body)
            path = handle.name
        try:
            result = subprocess.run(
                [node, "--check", path], capture_output=True, text=True
            )
        finally:
            os.unlink(path)

        assert result.returncode == 0, result.stderr


def test_missing_worker_source_is_a_loud_error(monkeypatch):
    """A deploy that lost the worker must raise, not serve a silent 404."""
    monkeypatch.setattr(views.finders, "find", lambda name: None)
    request = RequestFactory().get("/liveticker/v2/sw.js")

    with pytest.raises(ImproperlyConfigured):
        views.LivetickerV2ServiceWorkerView.as_view()(request)


class TestPrecacheAssets:
    def test_committed_precache_assets_resolve(self):
        missing = [
            asset for asset in views.PRECACHE_ASSETS if finders.find(asset) is None
        ]

        assert missing == []

    def test_app_shell_is_a_committed_precache_asset(self):
        assert APP_SHELL in views.PRECACHE_ASSETS

    def test_build_assets_are_discovered_from_the_directory(self, tmp_path):
        build = tmp_path / "js"
        build.mkdir()
        (build / "liveticker-v2.js").write_text("bundle")
        (build / "liveticker-v2-style.css").write_text("css")
        (build / "font.woff2").write_text("font")
        (build / "nested").mkdir()

        assert views.build_assets(str(tmp_path)) == (
            "liveticker/v2/js/font.woff2",
            "liveticker/v2/js/liveticker-v2-style.css",
            "liveticker/v2/js/liveticker-v2.js",
        )

    def test_precache_assets_combine_committed_and_build_files(self, tmp_path):
        build = tmp_path / "js"
        build.mkdir()
        (build / "liveticker-v2.js").write_text("bundle")

        assets = views.precache_assets(str(tmp_path))

        assert assets[: len(views.PRECACHE_ASSETS)] == views.PRECACHE_ASSETS
        assert assets[-1] == "liveticker/v2/js/liveticker-v2.js"

    def test_missing_build_directory_is_not_an_error(self, tmp_path):
        assert views.build_assets(str(tmp_path)) == ()

    def test_worker_template_resolves(self):
        assert finders.find("liveticker/v2/sw.js") is not None


class TestCacheVersion:
    def test_version_is_the_app_version_plus_a_build_stamp(self):
        version = views.cache_version()
        app_version, _, stamp = version.partition("@")

        # Package metadata normalizes pre-releases (`6.37.1-rc.1` →
        # `6.37.1rc1`), so compare by PEP 440, not the raw string.
        assert Version(app_version) == Version(league_manager.__version__)
        assert len(stamp) == 12

    @pytest.mark.parametrize("release", ["6.37.0", "6.37.1-rc.1", "6.37.1"])
    def test_release_versions_compare_canonically(self, monkeypatch, release):
        """RC staging tags and final releases both read as the same release."""
        monkeypatch.setattr(league_manager, "__version__", release)
        monkeypatch.setattr(
            views.metadata, "version", lambda name: str(Version(release))
        )

        app_version, _, stamp = views.cache_version().partition("@")

        assert Version(app_version) == Version(release)
        assert len(stamp) == 12

    def test_a_new_release_version_changes_the_cache(self, monkeypatch):
        monkeypatch.setattr(views.metadata, "version", lambda name: "6.37.1rc1")
        candidate = views.cache_version()

        monkeypatch.setattr(views.metadata, "version", lambda name: "6.37.1")

        assert views.cache_version() != candidate

    def test_missing_distribution_falls_back_to_a_zero_version(self, monkeypatch):
        def missing(name):
            raise views.metadata.PackageNotFoundError(name)

        monkeypatch.setattr(views.metadata, "version", missing)

        app_version, _, stamp = views.cache_version().partition("@")

        assert app_version == "0.0.0"
        assert len(stamp) == 12

    def test_version_changes_when_a_precached_asset_changes(
        self, tmp_path, monkeypatch
    ):
        asset = tmp_path / "liveticker" / "v2" / "app.js"
        asset.parent.mkdir(parents=True)
        asset.write_bytes(b"build one")
        monkeypatch.setattr(views, "PRECACHE_ASSETS", ("liveticker/v2/app.js",))
        monkeypatch.setattr(
            views.finders,
            "find",
            lambda name: str(asset) if name == "liveticker/v2/app.js" else None,
        )

        first = views.cache_version()
        assert views.cache_version() == first
        asset.write_bytes(b"build two with more bytes")
        assert views.cache_version() != first

    def test_missing_asset_is_skipped_in_the_stamp(self, tmp_path, monkeypatch):
        asset = tmp_path / "app.js"
        asset.write_bytes(b"build")
        monkeypatch.setattr(
            views,
            "PRECACHE_ASSETS",
            ("liveticker/v2/app.js", "liveticker/v2/missing.js"),
        )
        monkeypatch.setattr(
            views.finders,
            "find",
            lambda name: str(asset) if name == "liveticker/v2/app.js" else None,
        )

        app_version, _, stamp = views.cache_version().partition("@")

        assert app_version
        assert len(stamp) == 12


class TestAppShell:
    def test_static_app_shell_has_no_server_data(self):
        html = _static_file(APP_SHELL).decode()

        assert '<html lang="de">' in html
        assert 'id="liveticker-v2-app"' in html
        assert 'rel="manifest"' in html
        assert "/static/liveticker/v2/manifest.webmanifest" in html
        assert "{% csrf_token %}" not in html
        assert "csrfmiddlewaretoken" not in html
        assert "{{" not in html and "{%" not in html

    def test_offline_shell_is_self_contained(self):
        html = _static_file("liveticker/v2/offline.html").decode()

        assert '<html lang="de">' in html
        assert "<script src=" not in html
        assert "<link" not in html
        assert "Keine Verbindung" in html
