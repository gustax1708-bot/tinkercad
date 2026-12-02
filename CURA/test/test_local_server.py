import http.client
from contextlib import redirect_stdout
from io import StringIO
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from unittest.mock import patch

from urllib.error import URLError

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "CURA"))

import api
import dev_services


class LocalServerTests(unittest.TestCase):
    def setUp(self):
        self.server = dev_services.ThreadingHTTPServer(
            ("127.0.0.1", 0), dev_services.FrontendOnlyHandler
        )
        self.server_thread = threading.Thread(
            target=self.server.serve_forever, daemon=True
        )
        self.server_thread.start()
        self.connection = http.client.HTTPConnection(
            "127.0.0.1", self.server.server_port
        )

    def tearDown(self):
        self.connection.close()
        self.server.shutdown()
        self.server.server_close()
        self.server_thread.join(timeout=2)

    def test_readiness_probe_treats_disconnected_site_as_offline(self):
        with patch.object(
            dev_services,
            "urlopen",
            side_effect=http.client.RemoteDisconnected(
                "Remote end closed connection without response"
            ),
        ):
            status, body = dev_services.get_response(dev_services.SITE_URL)

        self.assertIsNone(status)
        self.assertEqual(body, b"")
        self.assertFalse(dev_services.site_is_running())

    def test_readiness_probe_treats_url_errors_as_offline(self):
        with patch.object(
            dev_services, "urlopen", side_effect=URLError("connection refused")
        ):
            status, body = dev_services.get_response(dev_services.SITE_URL)

        self.assertIsNone(status)
        self.assertEqual(body, b"")

    def test_occupied_service_port_returns_actionable_error(self):
        with (
            patch.object(dev_services, "SITE_PORT", 18080),
            patch.object(dev_services, "site_is_running", return_value=False),
            patch.object(
                dev_services,
                "make_site_server",
                side_effect=OSError("address already in use"),
            ),
        ):
            with self.assertRaisesRegex(
                RuntimeError, "SITE_PORT com outra porta"
            ):
                dev_services.ensure_service(
                    "Site", dev_services.site_is_running,
                    dev_services.make_site_server, [],
                )

    def test_launcher_prints_only_the_local_dashboard_link(self):
        output = StringIO()
        with (
            patch.object(dev_services.sys, "argv", ["dev_services.py"]),
            patch.object(dev_services, "ensure_service"),
            patch.object(dev_services.threading, "Event") as event,
            redirect_stdout(output),
        ):
            event.return_value.wait.return_value = None
            result = dev_services.main()

        self.assertEqual(result, 0)
        self.assertIn(f"Painel local: {dev_services.SITE_URL}", output.getvalue())
        self.assertIn("CURA/wokwi.local.toml", output.getvalue())
        self.assertNotIn("https://", output.getvalue())
        self.assertNotIn(dev_services.API_BASE_URL, output.getvalue())

    def test_local_api_generates_ephemeral_admin_credentials_on_loopback(self):
        original_values = {
            "HOST": api.HOST,
            "SITE_URL": api.SITE_URL,
            "ADMIN_USERNAME": api.ADMIN_USERNAME,
            "ADMIN_PASSWORD_HASH": api.ADMIN_PASSWORD_HASH,
            "ADMIN_SESSION_SECRET": api.ADMIN_SESSION_SECRET,
        }
        unconfigured_environment = {
            "API_HOST": "",
            "ADMIN_USERNAME": "",
            "ADMIN_USER": "",
            "ADMIN_PASSWORD": "",
            "ADMIN_PASSWORD_HASH": "",
            "ADMIN_SESSION_SECRET": "",
            "ADMIN_TOKEN": "",
        }
        output = StringIO()
        try:
            with patch.dict(dev_services.os.environ, unconfigured_environment):
                api.HOST = "127.0.0.1"
                api.ADMIN_USERNAME = "admin"
                api.ADMIN_PASSWORD_HASH = ""
                api.ADMIN_SESSION_SECRET = (
                    "local-dev-session-secret-not-for-network-use"
                )
                with (
                    patch.object(
                        dev_services, "ThreadingHTTPServer", return_value=object()
                    ),
                    redirect_stdout(output),
                ):
                    server = dev_services.make_api_server()

                self.assertIsNotNone(server)
                api.validate_security_configuration()
                self.assertEqual(api.ADMIN_USERNAME, "admin")
                self.assertTrue(
                    api.verify_admin_password(
                        output.getvalue().split("senha=", 1)[1].strip(),
                        api.ADMIN_PASSWORD_HASH,
                    )
                )
                self.assertIn("somente neste processo", output.getvalue())
        finally:
            for name, value in original_values.items():
                setattr(api, name, value)

    def test_local_admin_fallback_is_not_used_when_api_binds_to_network(self):
        original_host = api.HOST
        original_values = {
            name: getattr(api, name)
            for name in (
                "ADMIN_USERNAME",
                "ADMIN_PASSWORD_HASH",
                "ADMIN_SESSION_SECRET",
            )
        }
        unconfigured_environment = {
            "API_HOST": "0.0.0.0",
            "ADMIN_USERNAME": "",
            "ADMIN_USER": "",
            "ADMIN_PASSWORD": "",
            "ADMIN_PASSWORD_HASH": "",
            "ADMIN_SESSION_SECRET": "",
            "ADMIN_TOKEN": "",
        }
        output = StringIO()
        try:
            with patch.dict(dev_services.os.environ, unconfigured_environment):
                api.HOST = "0.0.0.0"
                api.ADMIN_USERNAME = "admin"
                api.ADMIN_PASSWORD_HASH = ""
                api.ADMIN_SESSION_SECRET = (
                    "local-dev-session-secret-not-for-network-use"
                )
                with (
                    patch.object(
                        dev_services, "ThreadingHTTPServer", return_value=object()
                    ),
                    redirect_stdout(output),
                ):
                    with self.assertRaisesRegex(
                        ValueError, "ADMIN_PASSWORD_HASH"
                    ):
                        dev_services.make_api_server()
            self.assertNotIn("senha=", output.getvalue())
        finally:
            api.HOST = original_host
            for name, value in original_values.items():
                setattr(api, name, value)

    def test_render_token_is_read_from_ignored_local_secrets_file(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            secrets_path = root / "CURA" / "include" / "secrets.h"
            secrets_path.parent.mkdir(parents=True)
            secrets_path.write_text(
                '#define DEVICE_API_TOKEN "test-render-token"\n',
                encoding="utf-8",
            )
            with (
                patch.object(dev_services, "ROOT", root),
                patch.dict(dev_services.os.environ, {"RENDER_DEVICE_TOKEN": ""}),
            ):
                token = dev_services.render_device_token()

        self.assertEqual(token, "test-render-token")

    def test_root_redirects_to_dashboard_page(self):
        self.connection.request("GET", "/")
        response = self.connection.getresponse()
        response.read()
        self.assertEqual(response.status, 302)
        self.assertEqual(response.getheader("Location"), "/docs/pages/index.html")

    def test_alert_actions_forward_admin_session_to_the_api(self):
        response_body = json.dumps({"alert": {"id": 4, "status": "acknowledged"}})
        with patch.object(
            dev_services,
            "get_response",
            return_value=(200, response_body.encode("utf-8")),
        ) as proxy_request:
            self.connection.request(
                "POST",
                "/api/v1/alerts/4/acknowledge",
                headers={"X-Admin-Session": "browser-admin-session"},
            )
            response = self.connection.getresponse()
            body = json.loads(response.read())

        self.assertEqual(response.status, 200)
        self.assertEqual(body["alert"]["status"], "acknowledged")
        args, kwargs = proxy_request.call_args
        self.assertEqual(
            args[0],
            f"{dev_services.API_BASE_URL}/api/v1/alerts/4/acknowledge",
        )
        self.assertEqual(kwargs["method"], "POST")
        self.assertEqual(kwargs["data"], b"")
        self.assertEqual(
            kwargs["headers"]["X-Admin-Session"], "browser-admin-session"
        )

    def test_api_health_is_proxied_without_exposing_device_token_to_frontend(self):
        response_body = json.dumps({"status": "ok", "database": "ok"})
        with patch.object(
            dev_services,
            "get_response",
            return_value=(200, response_body.encode("utf-8")),
        ) as proxy_request:
            self.connection.request("GET", "/api/v1/health")
            response = self.connection.getresponse()
            body = json.loads(response.read())

        self.assertEqual(response.status, 200)
        self.assertEqual(body, {"status": "ok", "database": "ok"})
        self.assertIsNone(response.getheader("X-Device-Token"))
        args, kwargs = proxy_request.call_args
        self.assertEqual(args[0], f"{dev_services.API_BASE_URL}/api/v1/health")
        self.assertEqual(kwargs["method"], "GET")
        self.assertNotIn("X-Device-Token", kwargs["headers"])

    def test_admin_session_is_forwarded_for_log_reads(self):
        response_body = json.dumps({"logs": []}).encode("utf-8")
        with patch.object(
            dev_services,
            "get_response",
            return_value=(200, response_body),
        ) as proxy_request:
            self.connection.request(
                "GET",
                "/api/v1/admin/logs",
                headers={"X-Admin-Session": "browser-admin-session"},
            )
            response = self.connection.getresponse()
            response.read()

        self.assertEqual(response.status, 200)
        _, kwargs = proxy_request.call_args
        self.assertEqual(
            kwargs["headers"]["X-Admin-Session"], "browser-admin-session"
        )
        self.assertNotIn("X-Device-Token", kwargs["headers"])

    def test_admin_login_request_is_forwarded_to_the_api(self):
        payload = json.dumps(
            {"username": "operator", "password": "private-password"}
        ).encode("utf-8")
        response_body = json.dumps({"session_token": "signed-session"}).encode("utf-8")
        with patch.object(
            dev_services,
            "get_response",
            return_value=(200, response_body),
        ) as proxy_request:
            self.connection.request(
                "POST",
                "/api/v1/admin/login",
                payload,
                {"Content-Type": "application/json"},
            )
            response = self.connection.getresponse()
            result = json.loads(response.read())

        self.assertEqual(response.status, 200)
        self.assertEqual(result["session_token"], "signed-session")
        _, kwargs = proxy_request.call_args
        self.assertEqual(kwargs["method"], "POST")
        self.assertEqual(kwargs["data"], payload)
        self.assertEqual(kwargs["headers"]["Content-Type"], "application/json")
        self.assertNotIn("X-Admin-Session", kwargs["headers"])

    def test_admin_page_and_relative_assets_are_served(self):
        for path in ("/admin", "/admin/"):
            self.connection.request("GET", path)
            response = self.connection.getresponse()
            body = response.read()
            self.assertEqual(response.status, 200)
            self.assertIn(b'name="robots" content="noindex, nofollow"', body)

        for path in (
            "/assets/css/admin.css",
            "/assets/js/admin.js",
            "/favicon.svg",
            "/pages/index.html",
        ):
            with self.subTest(path=path):
                self.connection.request("GET", path)
                response = self.connection.getresponse()
                self.assertEqual(response.status, 200)
                self.assertTrue(response.read())

    def test_wokwi_readings_are_forwarded_to_render_with_local_secret(self):
        payload = json.dumps({"heart_rate_bpm": 72}).encode("utf-8")
        response_body = json.dumps({"reading": {"id": 8}}).encode("utf-8")
        with (
            patch.object(dev_services, "RENDER_DEVICE_TOKEN", "render-secret"),
            patch.object(
                dev_services,
                "get_response",
                return_value=(201, response_body),
            ) as proxy_request,
        ):
            self.connection.request(
                "POST",
                "/api/v1/readings",
                payload,
                {
                    "Content-Type": "application/json",
                    "X-Device-Token": "dev-token",
                },
            )
            response = self.connection.getresponse()
            body = json.loads(response.read())

        self.assertEqual(response.status, 201)
        self.assertEqual(body["reading"]["id"], 8)
        args, kwargs = proxy_request.call_args
        self.assertEqual(args[0], dev_services.RENDER_API_URL)
        self.assertEqual(kwargs["method"], "POST")
        self.assertEqual(kwargs["data"], payload)
        self.assertEqual(
            kwargs["headers"]["X-Device-Token"],
            "render-secret",
        )
        self.assertEqual(kwargs["timeout"], 65)

    def test_wokwi_render_proxy_requires_local_header_and_render_secret(self):
        with (
            patch.object(dev_services, "RENDER_DEVICE_TOKEN", ""),
            patch.object(dev_services, "get_response") as proxy_request,
        ):
            self.connection.request(
                "POST",
                "/api/v1/readings",
                json.dumps({"heart_rate_bpm": 72}),
                {"Content-Type": "application/json"},
            )
            response = self.connection.getresponse()
            missing_header = json.loads(response.read())

            self.connection.request(
                "POST",
                "/api/v1/readings",
                json.dumps({"heart_rate_bpm": 72}),
                {
                    "Content-Type": "application/json",
                    "X-Device-Token": "dev-token",
                },
            )
            response = self.connection.getresponse()
            missing_secret = json.loads(response.read())

        self.assertEqual(response.status, 503)
        self.assertIn("DEVICE_API_TOKEN", missing_secret["error"])
        self.assertEqual(missing_header["error"], "token local invalido")
        proxy_request.assert_not_called()

    def test_api_outage_is_returned_as_service_unavailable(self):
        with patch.object(dev_services, "get_response", return_value=(None, b"")):
            self.connection.request("GET", "/api/v1/latest")
            response = self.connection.getresponse()
            body = json.loads(response.read())

        self.assertEqual(response.status, 503)
        self.assertEqual(body, {"error": "api indisponivel"})

    def test_dashboard_page_and_local_assets_are_served(self):
        self.connection.request("GET", "/docs/pages/index.html")
        response = self.connection.getresponse()
        body = response.read()
        self.assertEqual(response.status, 200)
        self.assertIn(b"<!doctype html>", body[:128].lower())
        self.assertIn(b'href="../assets/css/home.css"', body)
        self.assertIn(b'href="hardware.html"', body)

    def test_dashboard_pages_and_overview_links_are_available(self):
        for page in (
            "hardware",
            "firmware",
            "docs",
            "workbench",
            "medications",
            "login",
            "profile",
        ):
            with self.subTest(page=page):
                self.connection.request("GET", f"/docs/pages/{page}.html")
                response = self.connection.getresponse()
                body = response.read()
                self.assertEqual(response.status, 200)
                self.assertIn(b'href="index.html"', body)

    def test_account_controls_are_available_on_all_pages(self):
        for page in (
            "index",
            "hardware",
            "firmware",
            "docs",
            "workbench",
            "medications",
            "login",
            "profile",
        ):
            with self.subTest(page=page):
                self.connection.request("GET", f"/docs/pages/{page}.html")
                response = self.connection.getresponse()
                body = response.read()
                self.assertEqual(response.status, 200)
                self.assertIn(b'data-account-link', body)
                self.assertIn(b'data-welcome-user', body)
                self.assertIn(b'data-auth-action', body)
                self.assertIn(b'aria-label="Meu perfil"', body)

    def test_index_resources_and_navigation_resolve(self):
        site_base = "https://example.github.io/tinkercad/docs/pages/"
        for relative_path in (
            "../assets/css/home.css",
            "../assets/js/api.js",
            "../assets/js/home.js",
            "../assets/js/care-features.js",
            "hardware.html",
            "firmware.html",
            "docs.html",
            "workbench.html",
            "medications.html",
            "login.html",
            "profile.html",
            "index.html",
        ):
            with self.subTest(relative_path=relative_path):
                resolved_path = urlsplit(urljoin(site_base, relative_path)).path
                self.assertTrue(resolved_path.startswith("/tinkercad/docs/"))

        for path in (
            "/docs/assets/css/home.css",
            "/docs/assets/js/home.js",
            "/docs/assets/js/api.js",
            "/docs/assets/js/care-features.js",
            "/docs/pages/index.html",
            "/docs/pages/hardware.html",
            "/docs/pages/firmware.html",
            "/docs/pages/docs.html",
            "/docs/pages/workbench.html",
            "/docs/pages/medications.html",
            "/docs/pages/login.html",
            "/docs/pages/profile.html",
        ):
            with self.subTest(path=path):
                self.connection.request("GET", path)
                response = self.connection.getresponse()
                response.read()
                self.assertEqual(response.status, 200)

    def test_section_pages_link_back_to_site_root(self):
        site_base = "https://example.github.io/tinkercad/docs/pages/"
        for page in ("hardware", "firmware", "docs", "workbench"):
            with self.subTest(page=page):
                self.connection.request("GET", f"/docs/pages/{page}.html")
                response = self.connection.getresponse()
                body = response.read()
                self.assertEqual(response.status, 200)
                self.assertIn(b'href="index.html"', body)
                self.assertEqual(
                    urlsplit(urljoin(site_base, "index.html")).path,
                    "/tinkercad/docs/pages/index.html",
                )
