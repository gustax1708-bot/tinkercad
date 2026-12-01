import http.client
from contextlib import redirect_stdout
from io import StringIO
import json
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import api


class ApiHttpTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_database = api.DATABASE
        self.original_token = api.DEVICE_TOKEN
        self.original_admin_username = api.ADMIN_USERNAME
        self.original_admin_password_hash = api.ADMIN_PASSWORD_HASH
        self.original_admin_session_secret = api.ADMIN_SESSION_SECRET
        api.DATABASE = Path(self.temp_dir.name) / "readings.sqlite3"
        api.DEVICE_TOKEN = "test-token"
        api.ADMIN_USERNAME = "test-admin"
        api.ADMIN_PASSWORD_HASH = api.hash_admin_password("test-admin-password")
        api.ADMIN_SESSION_SECRET = "test-admin-session-secret-" * 2
        api.LOGIN_ATTEMPTS.clear()
        self.admin_session_token = None
        self.server = api.ThreadingHTTPServer(("127.0.0.1", 0), api.ApiHandler)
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
        api.DATABASE = self.original_database
        api.DEVICE_TOKEN = self.original_token
        api.ADMIN_USERNAME = self.original_admin_username
        api.ADMIN_PASSWORD_HASH = self.original_admin_password_hash
        api.ADMIN_SESSION_SECRET = self.original_admin_session_secret
        api.LOGIN_ATTEMPTS.clear()
        self.temp_dir.cleanup()

    def login(self, username="test-admin", password="test-admin-password"):
        self.connection.request(
            "POST",
            "/api/v1/admin/login",
            json.dumps({"username": username, "password": password}),
            {"Content-Type": "application/json"},
        )
        response = self.connection.getresponse()
        return response.status, json.loads(response.read())

    def admin_session(self):
        if self.admin_session_token is None:
            status, result = self.login()
            self.assertEqual(status, 200)
            self.admin_session_token = result["session_token"]
        return self.admin_session_token

    def post_reading(self, payload, token="test-token"):
        self.connection.request(
            "POST",
            "/api/v1/readings",
            json.dumps(payload),
            {
                "Content-Type": "application/json",
                "X-Device-Token": token,
            },
        )
        response = self.connection.getresponse()
        return response.status, json.loads(response.read())

    def post_alert_action(self, alert_id, action, token=None):
        session = token if token is not None else self.admin_session()
        self.connection.request(
            "POST",
            f"/api/v1/alerts/{alert_id}/{action}",
            headers={"X-Admin-Session": session},
        )
        response = self.connection.getresponse()
        return response.status, json.loads(response.read())

    def test_postgres_connection_translates_sqlite_insert_conventions(self):
        cursor = Mock()
        cursor.fetchone.return_value = {"id": 42}
        driver_connection = Mock()
        driver_connection.execute.return_value = cursor
        connection = api.PostgresConnection(driver_connection)

        result = connection.execute(
            "INSERT INTO readings (device_id) VALUES (?)", ("pulseira-01",)
        )

        driver_connection.execute.assert_called_once_with(
            "INSERT INTO readings (device_id) VALUES (%s) RETURNING id",
            ("pulseira-01",),
        )
        self.assertEqual(result.lastrowid, 42)

    def test_api_root_redirects_to_frontend(self):
        self.connection.request("GET", "/")
        response = self.connection.getresponse()
        response.read()
        self.assertEqual(response.status, 302)
        self.assertEqual(response.getheader("Location"), api.SITE_URL)

    def test_unsupported_method_is_logged_without_handler_error(self):
        output = StringIO()
        token = self.admin_session()
        with redirect_stdout(output):
            self.connection.request("PUT", "/api/v1/latest")
            response = self.connection.getresponse()
            body = response.read()

        self.assertEqual(response.status, 501)
        self.assertEqual(
            json.loads(body),
            {"error": "Não foi possível processar a solicitação."},
        )
        self.assertIn("501", output.getvalue())
        self.connection.request(
            "GET",
            "/api/v1/admin/logs",
            headers={"X-Admin-Session": token},
        )
        logs = json.loads(self.connection.getresponse().read())["logs"]
        error_log = next(
            log
            for log in logs
            if log["event_type"] == "api_error" and log["status_code"] == 501
        )
        self.assertIn("Unsupported method", error_log["details"])

    def test_invalid_telemetry_returns_simple_error_and_logs_details(self):
        token = self.admin_session()
        self.connection.request(
            "POST",
            "/api/v1/readings",
            "{",
            {
                "Content-Type": "application/json",
                "X-Device-Token": "test-token",
            },
        )
        response = self.connection.getresponse()
        self.assertEqual(response.status, 400)
        self.assertEqual(
            json.loads(response.read()),
            {"error": "Não foi possível processar os dados enviados."},
        )

        self.connection.request(
            "GET",
            "/api/v1/admin/logs",
            headers={"X-Admin-Session": token},
        )
        logs = json.loads(self.connection.getresponse().read())["logs"]
        error_log = next(
            log
            for log in logs
            if log["event_type"] == "api_error" and log["status_code"] == 400
        )
        self.assertIn("JSONDecodeError", error_log["details"])

    def test_internal_api_errors_are_generic_and_saved_in_admin_logs(self):
        token = self.admin_session()
        connect_database = api.connect_database
        calls = 0

        def fail_first_database_connection():
            nonlocal calls
            calls += 1
            if calls == 1:
                raise sqlite3.OperationalError("sensitive database detail")
            return connect_database()

        with patch.object(
            api,
            "connect_database",
            side_effect=fail_first_database_connection,
        ):
            with self.assertLogs("api", level="ERROR"):
                self.connection.request("GET", "/api/v1/latest")
                response = self.connection.getresponse()
                body = response.read()

            self.assertEqual(response.status, 500)
            self.assertEqual(
                json.loads(body),
                {"error": "Ocorreu um erro interno. Tente novamente."},
            )
            self.assertNotIn(b"sensitive database detail", body)

            self.connection.request(
                "GET",
                "/api/v1/admin/logs",
                headers={"X-Admin-Session": token},
            )
            logs = json.loads(self.connection.getresponse().read())["logs"]

        error_log = next(
            log
            for log in logs
            if log["event_type"] == "api_error" and log["status_code"] == 500
        )
        self.assertIn("OperationalError", error_log["details"])
        self.assertIn("sensitive database detail", error_log["details"])

    def test_disconnected_client_does_not_raise_while_sending_json(self):
        for disconnect_error in (BrokenPipeError, ConnectionResetError):
            with self.subTest(disconnect_error=disconnect_error.__name__):
                handler = api.ApiHandler.__new__(api.ApiHandler)
                handler.headers = {}
                handler.wfile = Mock()
                handler.wfile.write.side_effect = disconnect_error()
                handler.send_response = Mock()
                handler.send_header = Mock()
                handler.send_cors_headers = Mock()
                handler.end_headers = Mock()

                handler.send_json(200, {"status": "ok"})

                handler.wfile.write.assert_called_once()

    def test_telemetry_endpoints_are_not_cached(self):
        for path in ("/api/v1/latest", "/api/v1/history", "/api/v1/health"):
            self.connection.request("GET", path)
            response = self.connection.getresponse()
            response.read()
            self.assertEqual(response.status, 200)
            self.assertEqual(response.getheader("Cache-Control"), "no-store")
            self.assertEqual(response.getheader("X-Content-Type-Options"), "nosniff")
            self.assertEqual(response.getheader("X-Frame-Options"), "DENY")

    def test_health_endpoint_confirms_database_is_available(self):
        self.connection.request(
            "GET", "/api/v1/health", headers={"X-Device-Token": "test-token"}
        )
        response = self.connection.getresponse()
        result = json.loads(response.read())
        self.assertEqual(response.status, 200)
        self.assertEqual(result, {"status": "ok", "database": "ok"})

    def test_cors_allows_local_and_published_dashboard_origins(self):
        for origin, expected in (
            ("http://localhost:8080", "http://localhost:8080"),
            (
                "https://gustax1708-bot.github.io",
                "https://gustax1708-bot.github.io",
            ),
            ("https://attacker.example", None),
        ):
            self.connection.request(
                "OPTIONS",
                "/api/v1/latest",
                headers={"Origin": origin},
            )
            response = self.connection.getresponse()
            response.read()
            self.assertEqual(response.status, 204)
            self.assertEqual(
                response.getheader("Access-Control-Allow-Origin"), expected
            )
            self.assertIn(
                "X-Admin-Session",
                response.getheader("Access-Control-Allow-Headers"),
            )

    def test_telemetry_reads_are_public_but_admin_routes_require_session(self):
        for path in ("/api/v1/latest", "/api/v1/history"):
            self.connection.request("GET", path)
            response = self.connection.getresponse()
            response.read()
            self.assertEqual(response.status, 200)

        self.connection.request("GET", "/api/v1/admin/logs")
        response = self.connection.getresponse()
        response.read()
        self.assertEqual(response.status, 401)

        self.connection.request(
            "POST",
            "/api/v1/alerts/1/resolve",
            headers={"X-Device-Token": "test-token"},
        )
        response = self.connection.getresponse()
        response.read()
        self.assertEqual(response.status, 401)

        token = self.admin_session()
        self.connection.request(
            "GET",
            "/api/v1/admin/logs",
            headers={"X-Admin-Session": token},
        )
        response = self.connection.getresponse()
        logs = json.loads(response.read())
        self.assertEqual(response.status, 200)
        self.assertTrue(any(log["event_type"] == "admin_login_success" for log in logs["logs"]))

    def test_login_failures_are_logged_without_storing_passwords_and_rate_limited(self):
        token = self.admin_session()
        for attempt in range(api.LOGIN_ATTEMPT_LIMIT):
            status, _ = self.login(
                username="unknown-user",
                password="sensitive-test-password",
            )
            self.assertEqual(status, 401)

        status, _ = self.login(
            username="unknown-user",
            password="sensitive-test-password",
        )
        self.assertEqual(status, 429)

        self.connection.request(
            "GET",
            "/api/v1/admin/logs",
            headers={"X-Admin-Session": token},
        )
        response = self.connection.getresponse()
        logs = json.loads(response.read())["logs"]
        failed_logins = [
            log for log in logs if log["event_type"] == "admin_login_failure"
        ]
        self.assertEqual(len(failed_logins), api.LOGIN_ATTEMPT_LIMIT + 1)
        self.assertTrue(all(log["username"] == "unknown-user" for log in failed_logins))
        self.assertNotIn(
            "sensitive-test-password",
            json.dumps(failed_logins),
        )

    def test_malformed_admin_session_is_rejected(self):
        for token in (
            "not-a-session",
            "\u00ff.signature",
            "payload.\u00ff",
            "a" * 2049,
        ):
            with self.subTest(token=token[:20]):
                self.assertFalse(api.admin_session_is_valid(token))

    def test_existing_render_variable_names_are_supported_as_aliases(self):
        with patch.dict(
            api.os.environ,
            {
                "ADMIN_USERNAME": "",
                "ADMIN_USER": "render-admin",
                "ADMIN_SESSION_SECRET": "",
                "ADMIN_TOKEN": "legacy-session-secret",
            },
        ):
            self.assertEqual(
                api.environment_setting(
                    "ADMIN_USERNAME", "ADMIN_USER", "admin"
                ),
                "render-admin",
            )
            self.assertEqual(
                api.environment_setting(
                    "ADMIN_SESSION_SECRET", "ADMIN_TOKEN", "fallback"
                ),
                "legacy-session-secret",
            )

    def test_admin_session_signature_and_expiration_are_verified(self):
        with patch("api.time.time", return_value=1000):
            token, expires_at = api.create_admin_session_token(api.ADMIN_USERNAME)

        with patch("api.time.time", return_value=1001):
            self.assertTrue(api.admin_session_is_valid(token))
        with patch("api.time.time", return_value=expires_at):
            self.assertFalse(api.admin_session_is_valid(token))

    def test_long_admin_username_and_password_are_accepted(self):
        api.ADMIN_USERNAME = "operator-" + "u" * 4000
        long_password = "p" * 4000
        api.ADMIN_PASSWORD_HASH = api.hash_admin_password(long_password)

        status, result = self.login(api.ADMIN_USERNAME, long_password)

        self.assertEqual(status, 200)
        self.assertLessEqual(len(result["session_token"]), 2048)
        self.assertTrue(api.admin_session_is_valid(result["session_token"]))

    def test_admin_password_hash_is_salted_and_verified(self):
        first_hash = api.hash_admin_password("same-password")
        second_hash = api.hash_admin_password("same-password")

        self.assertNotEqual(first_hash, second_hash)
        self.assertTrue(api.verify_admin_password("same-password", first_hash))
        self.assertFalse(api.verify_admin_password("wrong-password", first_hash))
        self.assertFalse(api.verify_admin_password("same-password", "plaintext"))

    def test_device_writes_still_require_token(self):
        self.connection.request(
            "POST",
            "/api/v1/readings",
            json.dumps({"panic": False}),
            {"Content-Type": "application/json"},
        )
        response = self.connection.getresponse()
        response.read()
        self.assertEqual(response.status, 401)

    def test_api_log_does_not_include_biometric_values(self):
        output = StringIO()
        payload = {
            "spo2_percent": 97,
            "heart_rate_bpm": 72,
            "temperature_c": 36.5,
            "sensor_contact": True,
        }
        with redirect_stdout(output):
            status, _ = self.post_reading(payload)

        self.assertEqual(status, 201)
        log = output.getvalue()
        self.assertIn("Telemetria armazenada", log)
        for sensitive_value in ("SpO2", "pulso", "temperatura", "97.0", "72.0", "36.5"):
            self.assertNotIn(sensitive_value, log)

    def test_manual_panic_is_saved_and_remains_visible(self):
        panic = {
            "device_id": "pulseira-01",
            "spo2_percent": 97,
            "heart_rate_bpm": 72,
            "temperature_c": 36.5,
            "panic": True,
            "sensor_contact": True,
        }
        status, _ = self.post_reading(panic)
        self.assertEqual(status, 201)

        routine = {**panic, "panic": False, "heart_rate_bpm": 74}
        status, _ = self.post_reading(routine)
        self.assertEqual(status, 201)

        self.connection.request("GET", "/api/v1/latest")
        response = self.connection.getresponse()
        result = json.loads(response.read())
        self.assertEqual(response.status, 200)
        self.assertFalse(result["reading"]["panic"])
        self.assertTrue(result["latest_panic"]["panic"])
        self.assertEqual(result["latest_panic"]["heart_rate_bpm"], 72)

    def test_simulated_scenarios_keep_missing_data_clear_and_alerts_actionable(self):
        normal = {
            "device_id": "pulseira-01",
            "spo2_percent": 97,
            "heart_rate_bpm": 72,
            "temperature_c": 36.5,
            "sensor_contact": True,
        }
        self.assertEqual(self.post_reading(normal)[0], 201)

        no_contact = {
            **normal,
            "spo2_percent": None,
            "heart_rate_bpm": None,
            "sensor_contact": False,
        }
        status, result = self.post_reading(no_contact)
        self.assertEqual(status, 201)
        self.assertEqual(result["reading"]["status"], "sem_contato")
        self.assertIsNone(result["reading"]["spo2_percent"])
        self.assertIsNone(result["reading"]["heart_rate_bpm"])

        fall = {**normal, "fall_detected": True}
        self.assertEqual(self.post_reading(fall)[0], 201)
        self.assertEqual(self.post_reading(fall)[0], 201)
        self.assertEqual(
            self.post_reading({**normal, "fall_detected": False})[0], 201
        )
        self.assertEqual(self.post_reading(fall)[0], 201)
        self.assertEqual(
            self.post_reading({**normal, "panic": True})[0], 201
        )

        self.connection.request("GET", "/api/v1/latest")
        response = self.connection.getresponse()
        latest = json.loads(response.read())
        self.assertEqual(response.status, 200)
        alerts = latest["active_alerts"]
        self.assertEqual(len(alerts), 3)
        self.assertEqual(
            [alert["alert_type"] for alert in alerts].count("fall"), 2
        )
        self.assertEqual(
            [alert["alert_type"] for alert in alerts].count("panic"), 1
        )

        fall_alert = next(alert for alert in alerts if alert["alert_type"] == "fall")
        self.assertEqual(
            self.post_alert_action(fall_alert["id"], "acknowledge", token="wrong")[0],
            401,
        )
        self.assertEqual(
            self.post_alert_action(fall_alert["id"], "acknowledge")[0], 200
        )
        self.assertEqual(
            self.post_alert_action(fall_alert["id"], "resolve")[0], 200
        )
        self.assertEqual(
            self.post_alert_action(alerts[0]["id"], "dismiss")[0], 404
        )

        self.connection.request("GET", "/api/v1/latest")
        response = self.connection.getresponse()
        remaining = json.loads(response.read())["active_alerts"]
        self.assertEqual(len(remaining), 2)
        self.assertFalse(any(alert["id"] == fall_alert["id"] for alert in remaining))

    def test_latest_valid_reading_is_kept_when_panic_is_logged(self):
        normal = {
            "device_id": "pulseira-01",
            "spo2_percent": 97,
            "heart_rate_bpm": 72,
            "temperature_c": 36.5,
            "panic": False,
            "sensor_contact": True,
        }
        self.assertEqual(self.post_reading(normal)[0], 201)

        panic = {**normal, "panic": True, "sensor_contact": False}
        self.assertEqual(self.post_reading(panic)[0], 201)

        self.connection.request("GET", "/api/v1/latest")
        response = self.connection.getresponse()
        result = json.loads(response.read())
        self.assertEqual(response.status, 200)
        self.assertFalse(result["reading"]["panic"])
        self.assertTrue(result["latest_panic"]["panic"])
        self.assertEqual(result["reading"]["heart_rate_bpm"], 72)
        self.assertEqual(result["reading"]["spo2_percent"], 97)

    def test_abnormal_values_do_not_create_panic(self):
        status, result = self.post_reading(
            {
                "spo2_percent": 80,
                "heart_rate_bpm": 150,
                "panic": False,
                "sensor_contact": True,
            }
        )
        self.assertEqual(status, 201)
        self.assertFalse(result["reading"]["panic"])
        self.assertEqual(result["reading"]["status"], "normal_demo")

    def test_invalid_readings_and_tokens_are_rejected(self):
        status, _ = self.post_reading({"spo2_percent": 120})
        self.assertEqual(status, 400)
        status, _ = self.post_reading({"panic": True}, token="wrong")
        self.assertEqual(status, 401)

    def test_api_allows_loopback_with_development_credentials(self):
        original_token = api.DEVICE_TOKEN
        original_password_hash = api.ADMIN_PASSWORD_HASH
        original_host = api.HOST
        try:
            self.assertEqual(
                api.SITE_URL,
                "https://gustax1708-bot.github.io/tinkercad/pages/index.html",
            )
            self.assertEqual(api.API_CORS_ORIGIN, "http://localhost:8080")
            api.HOST = "127.0.0.1"
            api.DEVICE_TOKEN = "dev-token"
            api.ADMIN_PASSWORD_HASH = api.hash_admin_password("local-password")
            api.validate_security_configuration()
        finally:
            api.DEVICE_TOKEN = original_token
            api.ADMIN_PASSWORD_HASH = original_password_hash
            api.HOST = original_host

    def test_plaintext_admin_password_configuration_is_rejected(self):
        with patch.dict(api.os.environ, {"ADMIN_PASSWORD": "typed-password"}):
            with self.assertRaisesRegex(ValueError, "ADMIN_PASSWORD_HASH"):
                api.validate_security_configuration()

    def test_network_bind_requires_strong_device_and_admin_credentials(self):
        original_token = api.DEVICE_TOKEN
        original_username = api.ADMIN_USERNAME
        original_password_hash = api.ADMIN_PASSWORD_HASH
        original_secret = api.ADMIN_SESSION_SECRET
        original_host = api.HOST
        try:
            api.HOST = "0.0.0.0"
            api.ADMIN_USERNAME = "secure-admin"
            api.ADMIN_PASSWORD_HASH = api.hash_admin_password(
                "strong-admin-password"
            )
            api.ADMIN_SESSION_SECRET = "s" * 32
            for token in ("dev-token", "short-token"):
                with self.subTest(token=token):
                    api.DEVICE_TOKEN = token
                    with self.assertRaises(ValueError):
                        api.validate_security_configuration()

            api.DEVICE_TOKEN = "d" * 32
            api.ADMIN_USERNAME = "admin"
            api.validate_security_configuration()

            api.ADMIN_USERNAME = "secure-admin"
            api.ADMIN_PASSWORD_HASH = api.hash_admin_password("x")
            api.validate_security_configuration()

            api.ADMIN_SESSION_SECRET = "short"
            with self.assertRaises(ValueError):
                api.validate_security_configuration()

            api.ADMIN_SESSION_SECRET = "s" * 32
            api.validate_security_configuration()
            server = api.ThreadingHTTPServer(
                ("0.0.0.0", 0), api.ApiHandler
            )
            server_thread = threading.Thread(
                target=server.serve_forever, daemon=True
            )
            server_thread.start()
            connection = http.client.HTTPConnection(
                "127.0.0.1", server.server_port
            )
            try:
                connection.request("GET", "/api/v1/latest")
                response = connection.getresponse()
                response.read()
                self.assertEqual(response.status, 200)

                connection.request(
                    "GET",
                    "/api/v1/admin/logs",
                )
                response = connection.getresponse()
                response.read()
                self.assertEqual(response.status, 401)

                session_token, _ = api.create_admin_session_token(
                    api.ADMIN_USERNAME
                )
                connection.request(
                    "GET",
                    "/api/v1/admin/logs",
                    headers={"X-Admin-Session": session_token},
                )
                response = connection.getresponse()
                response.read()
                self.assertEqual(response.status, 200)

                connection.request(
                    "POST",
                    "/api/v1/readings",
                    json.dumps({"panic": False, "sensor_contact": True}),
                    {"Content-Type": "application/json"},
                )
                response = connection.getresponse()
                response.read()
                self.assertEqual(response.status, 401)

                connection.request(
                    "POST",
                    "/api/v1/readings",
                    json.dumps({"panic": False, "sensor_contact": True}),
                    {
                        "Content-Type": "application/json",
                        "X-Device-Token": "d" * 32,
                    },
                )
                response = connection.getresponse()
                response.read()
                self.assertEqual(response.status, 201)
            finally:
                connection.close()
                server.shutdown()
                server.server_close()
                server_thread.join(timeout=2)
        finally:
            api.DEVICE_TOKEN = original_token
            api.ADMIN_USERNAME = original_username
            api.ADMIN_PASSWORD_HASH = original_password_hash
            api.ADMIN_SESSION_SECRET = original_secret
            api.HOST = original_host

    def test_api_rejects_unapproved_bind_addresses(self):
        original_host = api.HOST
        try:
            api.HOST = "192.168.1.10"
            with self.assertRaises(ValueError):
                api.validate_security_configuration()
        finally:
            api.HOST = original_host

    def test_new_sensor_values_are_range_checked(self):
        for payload in (
            {"battery_percent": 101},
            {"battery_voltage": 5.1},
            {"acceleration_g": 33},
            {"gyroscope_x_dps": 251},
            {"gyroscope_y_dps": -251},
            {"gyroscope_z_dps": 251},
        ):
            with self.subTest(payload=payload):
                self.assertEqual(self.post_reading(payload)[0], 400)

    def test_temperature_trend_is_interpreted(self):
        self.assertEqual(self.post_reading({"temperature_c": 36.0})[0], 201)
        status, result = self.post_reading({"temperature_c": 36.5})
        self.assertEqual(status, 201)
        self.assertEqual(result["reading"]["temperature_trend"], "subindo")

    def test_new_sensor_fields_migrate_and_persist(self):
        connection = sqlite3.connect(api.DATABASE)
        try:
            connection.execute(
                """CREATE TABLE readings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    device_id TEXT NOT NULL,
                    received_at TEXT NOT NULL,
                    spo2_percent REAL,
                    heart_rate_bpm REAL,
                    temperature_c REAL,
                    panic INTEGER NOT NULL,
                    sensor_contact INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    temperature_trend TEXT NOT NULL
                )"""
            )
            connection.execute(
                """INSERT INTO readings (
                    device_id, received_at, spo2_percent, heart_rate_bpm,
                    temperature_c, panic, sensor_contact, status,
                    temperature_trend
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    "pulseira-01", "2026-01-01T00:00:00+00:00", 96.0,
                    70.0, 36.5, 0, 1, "normal_demo", "estavel",
                ),
            )
            connection.commit()
        finally:
            connection.close()

        status, result = self.post_reading(
            {
                "spo2_percent": 98,
                "heart_rate_bpm": 72,
                "temperature_c": 36.8,
                "battery_percent": 84,
                "battery_voltage": 3.91,
                "acceleration_g": 1.02,
                "gyroscope_x_dps": 18.5,
                "gyroscope_y_dps": -6.0,
                "gyroscope_z_dps": 0.25,
                "motion_active": True,
                "fall_detected": True,
                "sensor_contact": True,
            }
        )

        self.assertEqual(status, 201)
        reading = result["reading"]
        self.assertEqual(reading["battery_percent"], 84.0)
        self.assertEqual(reading["battery_voltage"], 3.91)
        self.assertEqual(reading["acceleration_g"], 1.02)
        self.assertEqual(reading["gyroscope_x_dps"], 18.5)
        self.assertEqual(reading["gyroscope_y_dps"], -6.0)
        self.assertEqual(reading["gyroscope_z_dps"], 0.25)
        self.assertTrue(reading["motion_active"])
        self.assertTrue(reading["fall_detected"])
        self.assertEqual(reading["status"], "queda_possivel")

        self.connection.request("GET", "/api/v1/history")
        response = self.connection.getresponse()
        history = json.loads(response.read())
        self.assertEqual(response.status, 200)
        self.assertEqual(len(history["readings"]), 2)
        self.assertEqual(history["readings"][1]["spo2_percent"], 96.0)

    def test_alert_migration_backfills_historical_panic_and_fall_edges(self):
        connection = sqlite3.connect(api.DATABASE)
        connection.execute(
            """CREATE TABLE readings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_id TEXT NOT NULL,
                received_at TEXT NOT NULL,
                spo2_percent REAL,
                heart_rate_bpm REAL,
                temperature_c REAL,
                fall_detected INTEGER NOT NULL DEFAULT 0,
                panic INTEGER NOT NULL,
                sensor_contact INTEGER NOT NULL,
                status TEXT NOT NULL,
                temperature_trend TEXT NOT NULL
            )"""
        )
        connection.executemany(
            """INSERT INTO readings (
                device_id, received_at, panic, fall_detected,
                sensor_contact, status, temperature_trend
            ) VALUES (?, ?, ?, ?, ?, ?, ?)""",
            [
                ("pulseira-01", "2026-01-01T00:00:00+00:00", 1, 0, 1, "panico", "estavel"),
                ("pulseira-01", "2026-01-01T00:00:10+00:00", 0, 1, 1, "queda_possivel", "estavel"),
                ("pulseira-01", "2026-01-01T00:00:20+00:00", 0, 1, 1, "queda_possivel", "estavel"),
                ("pulseira-01", "2026-01-01T00:00:30+00:00", 0, 0, 1, "normal_demo", "estavel"),
                ("pulseira-01", "2026-01-01T00:00:40+00:00", 0, 1, 1, "queda_possivel", "estavel"),
            ],
        )
        connection.commit()
        connection.close()

        self.connection.request("GET", "/api/v1/latest")
        response = self.connection.getresponse()
        latest = json.loads(response.read())
        self.assertEqual(response.status, 200)
        self.assertEqual(len(latest["active_alerts"]), 3)
        self.assertEqual(
            {alert["alert_type"] for alert in latest["active_alerts"]},
            {"panic", "fall"},
        )


if __name__ == "__main__":
    unittest.main()
