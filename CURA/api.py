import base64
import binascii
import getpass
import hashlib
import hmac
import json
import logging
import os
import secrets
import sqlite3
import sys
import threading
import time
import traceback
from contextlib import contextmanager
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse


HOST = os.getenv("API_HOST", "127.0.0.1")
PORT = int(os.getenv("API_PORT", os.getenv("PORT", "8000")))
SITE_URL = "https://gustax1708-bot.github.io/tinkercad/pages/index.html"
DEVICE_TOKEN = os.getenv("DEVICE_TOKEN", "dev-token")

def environment_setting(primary_name, alias_name, default):
    return os.getenv(primary_name) or os.getenv(alias_name) or default


ADMIN_USERNAME = environment_setting("ADMIN_USERNAME", "ADMIN_USER", "admin")
PBKDF2_ITERATIONS = 600_000
PBKDF2_MAX_ITERATIONS = 2_000_000
ADMIN_PASSWORD_HASH = os.getenv("ADMIN_PASSWORD_HASH", "")
ADMIN_SESSION_SECRET = environment_setting(
    "ADMIN_SESSION_SECRET",
    "ADMIN_TOKEN",
    "local-dev-session-secret-not-for-network-use",
)
ADMIN_SESSION_LIFETIME = 8 * 60 * 60
ADMIN_LOGIN_MAX_BODY_BYTES = 64 * 1024
ADMIN_LOG_DETAIL_MAX_LENGTH = 4000
LOGIN_ATTEMPT_WINDOW = 15 * 60
LOGIN_ATTEMPT_LIMIT = 5
LOGIN_ATTEMPT_TRACK_LIMIT = 10000
LOGIN_ATTEMPTS = {}
LOGIN_ATTEMPTS_LOCK = threading.Lock()
API_CORS_ORIGIN = "http://localhost:8080"
API_CORS_ORIGINS = frozenset(
    origin.strip()
    for origin in os.getenv(
        "API_CORS_ORIGINS",
        f"{API_CORS_ORIGIN},https://gustax1708-bot.github.io",
    ).split(",")
    if origin.strip()
)
DATABASE = Path(os.getenv("DATABASE_PATH", str(Path(__file__).resolve().parent / "readings.sqlite3")))
DATABASE_URL = os.getenv("DATABASE_URL")
LOGGER = logging.getLogger(__name__)


class PostgresCursor:
    def __init__(self, cursor):
        self.cursor = cursor

    @property
    def rowcount(self):
        return self.cursor.rowcount

    @property
    def lastrowid(self):
        row = self.cursor.fetchone()
        return row["id"]

    def fetchone(self):
        return self.cursor.fetchone()

    def fetchall(self):
        return self.cursor.fetchall()


class PostgresConnection:
    def __init__(self, connection):
        self.connection = connection

    def __enter__(self):
        self.connection.__enter__()
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return self.connection.__exit__(exc_type, exc_value, traceback)

    def execute(self, statement, parameters=()):
        statement = statement.replace("?", "%s")
        if statement.lstrip().lower().startswith("insert into readings ("):
            statement = f"{statement.rstrip().rstrip(';')} RETURNING id"
        return PostgresCursor(self.connection.execute(statement, parameters))

    def close(self):
        self.connection.close()


def connect_database():
    if DATABASE_URL:
        import psycopg
        from psycopg.rows import dict_row

        return PostgresConnection(
            psycopg.connect(DATABASE_URL, row_factory=dict_row)
        )
    connection = sqlite3.connect(DATABASE)
    connection.row_factory = sqlite3.Row
    return connection


def reading_columns(connection, is_postgres):
    if is_postgres:
        rows = connection.execute(
            """SELECT column_name FROM information_schema.columns
               WHERE table_schema = current_schema() AND table_name = 'readings'"""
        ).fetchall()
        return {row["column_name"] for row in rows}
    return {
        row["name"] for row in connection.execute("PRAGMA table_info(readings)")
    }


def validate_security_configuration():
    if not DEVICE_TOKEN:
        raise ValueError("DEVICE_TOKEN nao pode ser vazio")
    if os.getenv("ADMIN_PASSWORD"):
        raise ValueError(
            "Remova ADMIN_PASSWORD em texto puro e configure ADMIN_PASSWORD_HASH"
        )
    if not ADMIN_USERNAME or not ADMIN_PASSWORD_HASH or not ADMIN_SESSION_SECRET:
        raise ValueError(
            "ADMIN_USERNAME, ADMIN_PASSWORD_HASH e ADMIN_SESSION_SECRET "
            "sao obrigatorios"
        )
    try:
        parse_admin_password_hash(ADMIN_PASSWORD_HASH)
    except ValueError:
        raise ValueError(
            "ADMIN_PASSWORD_HASH invalido; gere um hash com api.py "
            "--hash-admin-password"
        ) from None
    if HOST not in {"127.0.0.1", "0.0.0.0"}:
        raise ValueError("API_HOST deve ser 127.0.0.1 ou 0.0.0.0")
    if HOST == "0.0.0.0" and (
        DEVICE_TOKEN == "dev-token" or len(DEVICE_TOKEN) < 32
    ):
        raise ValueError(
            "Ao expor a API na rede, defina DEVICE_TOKEN com pelo menos 32 caracteres"
        )
    if HOST == "0.0.0.0" and (
        ADMIN_SESSION_SECRET == "local-dev-session-secret-not-for-network-use"
        or len(ADMIN_SESSION_SECRET) < 32
    ):
        raise ValueError(
            "Ao expor a API, configure ADMIN_SESSION_SECRET (ou ADMIN_TOKEN) "
            "com ao menos 32 caracteres"
        )


def parse_admin_password_hash(encoded_hash):
    if not isinstance(encoded_hash, str) or len(encoded_hash) > 256:
        raise ValueError("hash administrativo invalido")
    try:
        algorithm, iteration_text, salt_text, digest_text = encoded_hash.split("$")
        iterations = int(iteration_text)
        salt = base64.b64decode(
            salt_text.encode("ascii"),
            altchars=b"-_",
            validate=True,
        )
        expected_digest = base64.b64decode(
            digest_text.encode("ascii"),
            altchars=b"-_",
            validate=True,
        )
    except (ValueError, TypeError, UnicodeEncodeError, binascii.Error):
        raise ValueError("hash administrativo invalido") from None
    if (
        algorithm != "pbkdf2_sha256"
        or str(iterations) != iteration_text
        or not PBKDF2_ITERATIONS <= iterations <= PBKDF2_MAX_ITERATIONS
        or len(salt) != 16
        or len(expected_digest) != 32
    ):
        raise ValueError("hash administrativo invalido")
    return iterations, salt, expected_digest


def hash_admin_password(password):
    if not isinstance(password, str) or not password:
        raise ValueError("a senha nao pode ser vazia")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        PBKDF2_ITERATIONS,
        dklen=32,
    )
    return "$".join(
        (
            "pbkdf2_sha256",
            str(PBKDF2_ITERATIONS),
            base64.b64encode(salt).decode("ascii"),
            base64.b64encode(digest).decode("ascii"),
        )
    )


def verify_admin_password(password, encoded_hash):
    if not isinstance(password, str) or not password:
        return False
    try:
        password_bytes = password.encode("utf-8")
        iterations, salt, expected_digest = parse_admin_password_hash(encoded_hash)
    except (UnicodeEncodeError, ValueError):
        return False
    supplied_digest = hashlib.pbkdf2_hmac(
        "sha256",
        password_bytes,
        salt,
        iterations,
        dklen=len(expected_digest),
    )
    return hmac.compare_digest(supplied_digest, expected_digest)


def create_admin_session_token(username):
    expires_at = int(time.time()) + ADMIN_SESSION_LIFETIME
    payload = json.dumps(
        {
            "sub": hashlib.sha256(username.encode("utf-8")).hexdigest(),
            "exp": expires_at,
            "nonce": secrets.token_urlsafe(12),
        },
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    encoded_payload = base64.urlsafe_b64encode(payload).rstrip(b"=").decode("ascii")
    signature = hmac.new(
        ADMIN_SESSION_SECRET.encode("utf-8"),
        encoded_payload.encode("ascii"),
        hashlib.sha256,
    ).digest()
    encoded_signature = base64.urlsafe_b64encode(signature).rstrip(b"=").decode("ascii")
    return f"{encoded_payload}.{encoded_signature}", expires_at


def admin_session_is_valid(token):
    if not token or len(token) > 2048:
        return False
    try:
        encoded_payload, supplied_signature = token.split(".", 1)
        expected_signature = hmac.new(
            ADMIN_SESSION_SECRET.encode("utf-8"),
            encoded_payload.encode("ascii"),
            hashlib.sha256,
        ).digest()
        expected_signature = (
            base64.urlsafe_b64encode(expected_signature).rstrip(b"=").decode("ascii")
        )
        if not hmac.compare_digest(supplied_signature, expected_signature):
            return False
        payload_bytes = base64.urlsafe_b64decode(
            encoded_payload + "=" * (-len(encoded_payload) % 4)
        )
        payload = json.loads(payload_bytes)
    except (ValueError, TypeError):
        return False
    if not isinstance(payload, dict):
        return False
    username_digest = payload.get("sub")
    expires_at = payload.get("exp")
    return (
        isinstance(username_digest, str)
        and hmac.compare_digest(
            username_digest,
            hashlib.sha256(ADMIN_USERNAME.encode("utf-8")).hexdigest(),
        )
        and isinstance(expires_at, int)
        and expires_at > int(time.time())
    )


def login_attempt_is_allowed(remote_address):
    now = time.monotonic()
    with LOGIN_ATTEMPTS_LOCK:
        for address, attempts in tuple(LOGIN_ATTEMPTS.items()):
            recent_attempts = [
                attempt
                for attempt in attempts
                if now - attempt < LOGIN_ATTEMPT_WINDOW
            ]
            if recent_attempts:
                LOGIN_ATTEMPTS[address] = recent_attempts
            else:
                LOGIN_ATTEMPTS.pop(address, None)

        if (
            remote_address not in LOGIN_ATTEMPTS
            and len(LOGIN_ATTEMPTS) >= LOGIN_ATTEMPT_TRACK_LIMIT
        ):
            return False
        attempts = LOGIN_ATTEMPTS.setdefault(remote_address, [])
        if len(attempts) >= LOGIN_ATTEMPT_LIMIT:
            return False
        attempts.append(now)
        return True


def clear_login_attempts(remote_address):
    with LOGIN_ATTEMPTS_LOCK:
        LOGIN_ATTEMPTS.pop(remote_address, None)


@contextmanager
def database_session():
    is_postgres = bool(DATABASE_URL)
    connection = connect_database()
    try:
        with connection:
            reading_id_definition = (
                "BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY"
                if is_postgres
                else "INTEGER PRIMARY KEY AUTOINCREMENT"
            )
            reading_id_type = "BIGINT" if is_postgres else "INTEGER"
            connection.execute(
                f"""CREATE TABLE IF NOT EXISTS readings (
                    id {reading_id_definition},
                    device_id TEXT NOT NULL,
                    received_at TEXT NOT NULL,
                    spo2_percent REAL,
                    heart_rate_bpm REAL,
                    temperature_c REAL,
                    battery_percent REAL,
                    battery_voltage REAL,
                    acceleration_g REAL,
                    gyroscope_x_dps REAL,
                    gyroscope_y_dps REAL,
                    gyroscope_z_dps REAL,
                    motion_active INTEGER NOT NULL DEFAULT 0,
                    fall_detected INTEGER NOT NULL DEFAULT 0,
                    panic INTEGER NOT NULL,
                    sensor_contact INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    temperature_trend TEXT NOT NULL
                )"""
            )
            connection.execute(
                f"""CREATE TABLE IF NOT EXISTS alerts (
                    id {reading_id_definition},
                    reading_id {reading_id_type} NOT NULL REFERENCES readings(id),
                    device_id TEXT NOT NULL,
                    alert_type TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    acknowledged_at TEXT,
                    resolved_at TEXT
                )"""
            )
            connection.execute(
                f"""CREATE TABLE IF NOT EXISTS admin_logs (
                    id {reading_id_definition},
                    created_at TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    username TEXT NOT NULL,
                    path TEXT NOT NULL,
                    remote_address TEXT NOT NULL,
                    status_code INTEGER NOT NULL,
                    details TEXT NOT NULL
                )"""
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_alerts_open "
                "ON alerts(resolved_at, id DESC)"
            )
            connection.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_alerts_reading_type "
                "ON alerts(reading_id, alert_type)"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_admin_logs_created "
                "ON admin_logs(id DESC)"
            )
            columns = reading_columns(connection, is_postgres)
            new_columns = {
                "battery_percent": "REAL",
                "battery_voltage": "REAL",
                "acceleration_g": "REAL",
                "gyroscope_x_dps": "REAL",
                "gyroscope_y_dps": "REAL",
                "gyroscope_z_dps": "REAL",
                "motion_active": "INTEGER NOT NULL DEFAULT 0",
                "fall_detected": "INTEGER NOT NULL DEFAULT 0",
            }
            for name, definition in new_columns.items():
                if name not in columns:
                    connection.execute(
                        f"ALTER TABLE readings ADD COLUMN {name} {definition}"
                    )
            connection.execute(
                """INSERT INTO alerts (
                    reading_id, device_id, alert_type, created_at
                )
                SELECT id, device_id, 'panic', received_at
                FROM readings WHERE panic = 1
                ON CONFLICT DO NOTHING"""
            )
            connection.execute(
                """INSERT INTO alerts (
                    reading_id, device_id, alert_type, created_at
                )
                SELECT id, device_id, 'fall', received_at
                FROM (
                    SELECT id, device_id, received_at, fall_detected,
                           LAG(fall_detected, 1, 0) OVER (
                               PARTITION BY device_id ORDER BY id
                           ) AS previous_fall
                    FROM readings
                )
                WHERE fall_detected = 1 AND previous_fall = 0
                ON CONFLICT DO NOTHING"""
            )
            yield connection
    finally:
        connection.close()


def valid_number(value, minimum, maximum):
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("Leitura numerica invalida")
    if not minimum <= value <= maximum:
        raise ValueError("Leitura fora do intervalo permitido")
    return float(value)


def valid_boolean(payload, key):
    value = payload.get(key, False)
    if not isinstance(value, bool):
        raise ValueError(f"{key} deve ser booleano")
    return value

def interpret(payload, connection):
    spo2 = valid_number(payload.get("spo2_percent"), 50, 100)
    heart_rate = valid_number(payload.get("heart_rate_bpm"), 25, 240)
    temperature = valid_number(payload.get("temperature_c"), 0, 50)
    battery_percent = valid_number(payload.get("battery_percent"), 0, 100)
    battery_voltage = valid_number(payload.get("battery_voltage"), 2.5, 5.0)
    acceleration = valid_number(payload.get("acceleration_g"), 0, 32)
    gyroscope_x = valid_number(payload.get("gyroscope_x_dps"), -250, 250)
    gyroscope_y = valid_number(payload.get("gyroscope_y_dps"), -250, 250)
    gyroscope_z = valid_number(payload.get("gyroscope_z_dps"), -250, 250)
    device_id = payload.get("device_id", "pulseira-01")
    if not isinstance(device_id, str) or not 1 <= len(device_id) <= 64:
        raise ValueError("device_id invalido")

    panic = valid_boolean(payload, "panic")
    contact = valid_boolean(payload, "sensor_contact")
    motion_active = valid_boolean(payload, "motion_active")
    fall_detected = valid_boolean(payload, "fall_detected")
    trend = "estavel"
    if temperature is not None:
        previous = connection.execute(
            """SELECT temperature_c FROM readings
               WHERE device_id = ? AND temperature_c IS NOT NULL
               ORDER BY id DESC LIMIT 1""",
            (device_id,),
        ).fetchone()
        if previous:
            difference = temperature - previous["temperature_c"]
            if difference >= 0.3:
                trend = "subindo"
            elif difference <= -0.3:
                trend = "caindo"

    return {
        "device_id": device_id,
        "received_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "spo2_percent": spo2,
        "heart_rate_bpm": heart_rate,
        "temperature_c": temperature,
        "battery_percent": battery_percent,
        "battery_voltage": battery_voltage,
        "acceleration_g": acceleration,
        "gyroscope_x_dps": gyroscope_x,
        "gyroscope_y_dps": gyroscope_y,
        "gyroscope_z_dps": gyroscope_z,
        "panic": panic,
        "sensor_contact": contact,
        "motion_active": motion_active,
        "fall_detected": fall_detected,
        "status": (
            "panico"
            if panic
            else "queda_possivel"
            if fall_detected
            else "sem_contato"
            if not contact
            else "normal_demo"
        ),
        "temperature_trend": trend,
    }
class ApiHandler(BaseHTTPRequestHandler):
    def device_token_is_valid(self):
        supplied_token = self.headers.get("X-Device-Token", "")
        return hmac.compare_digest(supplied_token, DEVICE_TOKEN)

    def admin_session_is_valid(self):
        return admin_session_is_valid(self.headers.get("X-Admin-Session", ""))

    def record_admin_log(self, event_type, status_code, username="", details=""):
        with database_session() as connection:
            connection.execute(
                """INSERT INTO admin_logs (
                    created_at, event_type, username, path, remote_address,
                    status_code, details
                ) VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    event_type,
                    username[:128],
                    urlparse(self.path).path[:256],
                    str(self.client_address[0])[:64],
                    status_code,
                    details[-ADMIN_LOG_DETAIL_MAX_LENGTH:],
                ),
            )

    def end_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
        )
        super().end_headers()

    def send_cors_headers(self):
        origin = self.headers.get("Origin")
        if origin in API_CORS_ORIGINS:
            self.send_header("Access-Control-Allow-Origin", origin)
        self.send_header("Vary", "Origin")

    def send_json(self, status, payload, audit_details=None):
        if status >= 400 and isinstance(payload, dict):
            details = (
                payload.get("error", "")
                if audit_details is None
                else audit_details
            )
            self.audit_details = details if isinstance(details, str) else ""
        body = json.dumps(payload, ensure_ascii=True).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_cors_headers()
        self.send_header(
            "Access-Control-Allow-Headers",
            "Content-Type, X-Device-Token, X-Admin-Session",
        )
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            return

    def send_error(self, code, message=None, explain=None):
        details = f"HTTP {code}: {message or ''} {explain or ''}".strip()
        self.close_connection = True
        self.send_json(
            code,
            {"error": "Não foi possível processar a solicitação."},
            audit_details=details,
        )

    def send_internal_error(self):
        details = traceback.format_exc()
        LOGGER.error(
            "Erro interno ao processar %s\n%s",
            urlparse(self.path).path,
            details,
        )
        self.send_json(
            500,
            {"error": "Ocorreu um erro interno. Tente novamente."},
            audit_details=details,
        )

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_cors_headers()
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header(
            "Access-Control-Allow-Headers",
            "Content-Type, X-Device-Token, X-Admin-Session",
        )
        self.end_headers()

    def do_GET(self):
        try:
            self.handle_get()
        except Exception:
            self.send_internal_error()

    def handle_get(self):
        path = urlparse(self.path).path
        if path == "/":
            self.send_response(302)
            self.send_header("Location", SITE_URL)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return

        if path == "/api/v1/admin/logs":
            if not self.admin_session_is_valid():
                self.send_json(401, {"error": "sessao administrativa invalida"})
                return
            with database_session() as connection:
                rows = connection.execute(
                    """SELECT id, created_at, event_type, username, path,
                              remote_address, status_code, details
                       FROM admin_logs ORDER BY id DESC LIMIT 200"""
                ).fetchall()
            self.send_json(200, {"logs": [dict(row) for row in rows]})
            return

        if path not in ("/api/v1/latest", "/api/v1/history", "/api/v1/health"):
            self.send_json(404, {"error": "nao encontrado"})
            return
        with database_session() as connection:
            if path.endswith("health"):
                response_payload = {"status": "ok", "database": "ok"}
            elif path.endswith("latest"):
                latest = connection.execute(
                    "SELECT * FROM readings WHERE panic = 0 ORDER BY id DESC LIMIT 1"
                ).fetchone()
                if latest is None:
                    latest = connection.execute(
                        "SELECT * FROM readings ORDER BY id DESC LIMIT 1"
                    ).fetchone()
                latest_panic = connection.execute(
                    "SELECT * FROM readings WHERE panic = 1 ORDER BY id DESC LIMIT 1"
                ).fetchone()
                alert_rows = connection.execute(
                    """SELECT id, reading_id, device_id, alert_type, created_at,
                              acknowledged_at, resolved_at
                       FROM alerts
                       WHERE resolved_at IS NULL
                       ORDER BY id DESC LIMIT 50"""
                ).fetchall()
                response_payload = {
                    "reading": dict(latest) if latest else None,
                    "latest_panic": dict(latest_panic) if latest_panic else None,
                    "active_alerts": [
                        {
                            **dict(alert),
                            "status": (
                                "acknowledged"
                                if alert["acknowledged_at"]
                                else "active"
                            ),
                        }
                        for alert in alert_rows
                    ],
                }
            else:
                rows = connection.execute(
                    "SELECT * FROM readings ORDER BY id DESC LIMIT 100"
                ).fetchall()
                response_payload = {"readings": [dict(row) for row in rows]}
        self.send_json(200, response_payload)

    def do_POST(self):
        try:
            self.handle_post()
        except Exception:
            self.send_internal_error()

    def handle_post(self):
        path = urlparse(self.path).path
        if path == "/api/v1/admin/login":
            self.handle_admin_login()
            return
        if path.startswith("/api/v1/alerts/"):
            self.handle_alert_action(path)
            return
        if path != "/api/v1/readings":
            self.send_json(404, {"error": "nao encontrado"})
            return
        if not self.device_token_is_valid():
            self.send_json(401, {"error": "token invalido"})
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 1 <= length <= 4096:
                raise ValueError("tamanho do corpo invalido")
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict):
                raise ValueError("o corpo deve ser um objeto JSON")
            with database_session() as connection:
                previous_fall = connection.execute(
                    """SELECT fall_detected FROM readings
                       WHERE device_id = ? ORDER BY id DESC LIMIT 1""",
                    (payload.get("device_id", "pulseira-01"),),
                ).fetchone()
                reading = interpret(payload, connection)
                cursor = connection.execute(
                    """INSERT INTO readings (
                        device_id, received_at, spo2_percent, heart_rate_bpm,
                        temperature_c, battery_percent, battery_voltage,
                        acceleration_g, gyroscope_x_dps, gyroscope_y_dps,
                        gyroscope_z_dps, motion_active, fall_detected, panic,
                        sensor_contact, status, temperature_trend
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        reading["device_id"],
                        reading["received_at"],
                        reading["spo2_percent"],
                        reading["heart_rate_bpm"],
                        reading["temperature_c"],
                        reading["battery_percent"],
                        reading["battery_voltage"],
                        reading["acceleration_g"],
                        reading["gyroscope_x_dps"],
                        reading["gyroscope_y_dps"],
                        reading["gyroscope_z_dps"],
                        int(reading["motion_active"]),
                        int(reading["fall_detected"]), int(reading["panic"]),
                        int(reading["sensor_contact"]), reading["status"],
                        reading["temperature_trend"],
                    ),
                )
                reading["id"] = cursor.lastrowid
                alert_types = []
                if reading["panic"]:
                    alert_types.append("panic")
                if (
                    reading["fall_detected"]
                    and not (previous_fall and previous_fall["fall_detected"])
                ):
                    alert_types.append("fall")
                for alert_type in alert_types:
                    connection.execute(
                        """INSERT INTO alerts (
                            reading_id, device_id, alert_type, created_at
                        ) VALUES (?, ?, ?, ?)""",
                        (
                            reading["id"],
                            reading["device_id"],
                            alert_type,
                            reading["received_at"],
                        ),
                    )
            print(
                f"[API] Telemetria armazenada: id={reading['id']} "
                f"alerta={reading['panic']} status={reading['status']}",
                flush=True,
            )
            self.send_json(201, {"reading": reading})
        except (ValueError, json.JSONDecodeError, UnicodeDecodeError) as error:
            self.send_json(
                400,
                {"error": "Não foi possível processar os dados enviados."},
                audit_details=f"{type(error).__name__}: {error}",
            )

    def handle_admin_login(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 1 <= length <= ADMIN_LOGIN_MAX_BODY_BYTES:
                raise ValueError("corpo de login invalido")
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict):
                raise ValueError("corpo de login invalido")
            username = payload.get("username")
            password = payload.get("password")
            if (
                not isinstance(username, str)
                or not isinstance(password, str)
                or not username
                or not password
            ):
                raise ValueError("credenciais invalidas")
        except (ValueError, json.JSONDecodeError, UnicodeDecodeError) as error:
            self.audit_username = ""
            self.send_json(
                400,
                {"error": "Dados de acesso inválidos."},
                audit_details=f"{type(error).__name__}: {error}",
            )
            return

        self.audit_username = username
        remote_address = str(self.client_address[0])
        if not login_attempt_is_allowed(remote_address):
            self.send_json(429, {"error": "muitas tentativas; tente novamente mais tarde"})
            return

        valid_username = hmac.compare_digest(
            username.encode("utf-8"), ADMIN_USERNAME.encode("utf-8")
        )
        valid_password = verify_admin_password(password, ADMIN_PASSWORD_HASH)
        if not (valid_username and valid_password):
            self.send_json(401, {"error": "usuario ou senha invalidos"})
            return

        clear_login_attempts(remote_address)
        session_token, expires_at = create_admin_session_token(ADMIN_USERNAME)
        self.send_json(
            200,
            {"session_token": session_token, "expires_at": expires_at},
        )

    def handle_alert_action(self, path):
        if not self.admin_session_is_valid():
            self.send_json(401, {"error": "sessao administrativa invalida"})
            return

        parts = path.split("/")
        if len(parts) != 6 or parts[3] != "alerts":
            self.send_json(404, {"error": "nao encontrado"})
            return
        try:
            alert_id = int(parts[4])
        except ValueError:
            self.send_json(400, {"error": "id de alerta invalido"})
            return
        action = parts[5]
        if alert_id < 1 or action not in {"acknowledge", "resolve"}:
            self.send_json(404, {"error": "acao de alerta nao encontrada"})
            return

        timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
        column = "acknowledged_at" if action == "acknowledge" else "resolved_at"
        with database_session() as connection:
            cursor = connection.execute(
                f"UPDATE alerts SET {column} = ? WHERE id = ? AND resolved_at IS NULL "
                f"AND {column} IS NULL",
                (timestamp, alert_id),
            )
            alert = connection.execute(
                """SELECT id, reading_id, device_id, alert_type, created_at,
                          acknowledged_at, resolved_at
                   FROM alerts WHERE id = ?""",
                (alert_id,),
            ).fetchone()
        if alert is None:
            self.send_json(404, {"error": "alerta nao encontrado"})
            return
        alert_data = dict(alert)
        alert_data["status"] = (
            "resolved"
            if alert["resolved_at"]
            else "acknowledged"
            if alert["acknowledged_at"]
            else "active"
        )
        self.send_json(200, {"alert": alert_data, "updated": cursor.rowcount == 1})

    def log_request(self, code="-", size="-"):
        super().log_request(code, size)
        try:
            status_code = int(code)
        except (TypeError, ValueError):
            return

        path = urlparse(self.path).path
        if path == "/api/v1/admin/login":
            event_type = (
                "admin_login_success"
                if status_code < 400
                else "admin_login_failure"
            )
        elif path.startswith("/api/v1/admin/") and status_code == 401:
            event_type = "admin_access_denied"
        elif status_code >= 400 and path.startswith("/api/v1/"):
            event_type = "api_error"
        else:
            return

        try:
            self.record_admin_log(
                event_type,
                status_code,
                getattr(self, "audit_username", ""),
                getattr(self, "audit_details", ""),
            )
        except Exception:
            LOGGER.exception(
                "Nao foi possivel armazenar o log da API para %s",
                path,
            )

    def log_message(self, format_string, *args):
        request_line = args[0] if args and isinstance(args[0], str) else ""
        if request_line.startswith(
            ("GET /api/v1/latest", "GET /api/v1/history", "GET /api/v1/health")
        ):
            return
        print(f"{self.address_string()} - {format_string % args}")


if __name__ == "__main__":
    if sys.argv[1:] == ["--hash-admin-password"]:
        password = getpass.getpass("Nova senha administrativa: ")
        confirmation = getpass.getpass("Confirme a senha: ")
        if not password:
            raise SystemExit("A senha nao pode ser vazia.")
        if password != confirmation:
            raise SystemExit("As senhas nao conferem.")
        print(hash_admin_password(password))
        raise SystemExit(0)
    validate_security_configuration()
    with database_session():
        pass
    print(f"API e painel em http://{HOST}:{PORT}")
    ThreadingHTTPServer((HOST, PORT), ApiHandler).serve_forever()
