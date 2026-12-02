import argparse
import functools
import http.client
import json
import os
import secrets
import sys
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[1]
API_PORT = int(os.getenv("API_PORT", "8000"))
SITE_PORT = int(os.getenv("SITE_PORT", "8080"))
API_BASE_URL = f"http://127.0.0.1:{API_PORT}"
API_URL = f"{API_BASE_URL}/api/v1/latest"
API_HEALTH_URL = f"{API_BASE_URL}/api/v1/health"
API_HISTORY_URL = f"{API_BASE_URL}/api/v1/history"
SITE_URL = f"http://127.0.0.1:{SITE_PORT}/"
RENDER_API_URL = "https://cura-plus-api.onrender.com/api/v1/readings"
WOKWI_PROXY_TOKEN = "dev-token"


def render_device_token():
    configured_token = os.getenv("RENDER_DEVICE_TOKEN")
    if configured_token:
        return configured_token

    secrets_path = ROOT / "CURA" / "include" / "secrets.h"
    if not secrets_path.is_file():
        return ""
    for line in secrets_path.read_text(encoding="utf-8").splitlines():
        parts = line.strip().split(maxsplit=2)
        if len(parts) != 3 or parts[:2] != ["#define", "DEVICE_API_TOKEN"]:
            continue
        value = parts[2].strip()
        if len(value) < 2 or value[0] != '"' or value[-1] != '"':
            return ""
        token = value[1:-1]
        return "" if token == "REPLACE_WITH_RANDOM_DEVICE_TOKEN" else token
    return ""


RENDER_DEVICE_TOKEN = render_device_token()


def configure_ephemeral_local_admin(api):
    admin_settings = (
        "ADMIN_USERNAME",
        "ADMIN_USER",
        "ADMIN_PASSWORD_HASH",
        "ADMIN_SESSION_SECRET",
        "ADMIN_TOKEN",
    )
    if (
        api.HOST != "127.0.0.1"
        or os.getenv("ADMIN_PASSWORD")
        or any(os.getenv(setting) for setting in admin_settings)
    ):
        return

    password = secrets.token_urlsafe(24)
    api.ADMIN_USERNAME = "admin"
    api.ADMIN_PASSWORD_HASH = api.hash_admin_password(password)
    api.ADMIN_SESSION_SECRET = secrets.token_urlsafe(32)
    print(
        "[API] Admin local temporario (somente neste processo): "
        f"usuario=admin senha={password}",
        flush=True,
    )


def get_response(url, headers=None, data=None, method=None, timeout=1):
    try:
        request = Request(url, data=data, headers=headers or {}, method=method)
        with urlopen(request, timeout=timeout) as response:
            return response.status, response.read()
    except HTTPError as error:
        return error.code, error.read()
    except (URLError, http.client.HTTPException, OSError):
        return None, b""


def api_is_running():
    for url, expected_keys, headers in (
        (API_HEALTH_URL, {"status", "database"}, {}),
        (
            API_URL,
            {"reading", "latest_panic", "active_alerts"},
            {},
        ),
        (
            API_HISTORY_URL,
            {"readings"},
            {},
        ),
    ):
        status, body = get_response(url, headers=headers)
        if status != 200:
            return False
        try:
            payload = json.loads(body)
        except (json.JSONDecodeError, UnicodeDecodeError):
            return False
        if not expected_keys.issubset(payload):
            return False
    return True


def site_is_running():
    status, body = get_response(SITE_URL)
    if status != 200 or b"<!doctype html>" not in body[:128].lower():
        return False

    for path in ("/CURA/readings.sqlite3", "/.git/config"):
        status, _ = get_response(f"{SITE_URL.rstrip('/')}{path}")
        if status not in (403, 404):
            return False

    for path in (
        "docs/pages/index.html",
        "docs/pages/docs.html",
        "docs/admin/index.html",
        "docs/assets/css/admin.css",
        "docs/assets/js/admin.js",
        "docs/assets/js/api.js",
        "docs/assets/css/home.css",
    ):
        status, body = get_response(f"{SITE_URL.rstrip('/')}/{path}")
        if status != 200 or not body:
            return False

    return True


def make_api_server():
    sys.path.insert(0, str(ROOT / "CURA"))
    import api

    api.SITE_URL = SITE_URL
    configure_ephemeral_local_admin(api)
    api.validate_security_configuration()
    return ThreadingHTTPServer((api.HOST, api.PORT), api.ApiHandler)


class FrontendOnlyHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT / "docs"), **kwargs)

    def translate_path(self, path):
        request_path = urlsplit(path).path
        if request_path in ("/admin", "/admin/"):
            request_path = "/admin/index.html"
        elif request_path.startswith("/admin/"):
            request_path = request_path[1:]
        elif request_path.startswith("/docs/"):
            request_path = request_path[len("/docs"):]
        elif not (
            request_path.startswith("/assets/")
            or request_path.startswith("/pages/")
            or request_path == "/favicon.svg"
        ):
            request_path = "/__not_found__"
        return super().translate_path(request_path)

    def end_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
        )
        super().end_headers()

    def do_GET(self):
        request_path = urlsplit(self.path).path
        if request_path in (
            "/api/v1/health",
            "/api/v1/latest",
            "/api/v1/history",
            "/api/v1/admin/logs",
        ):
            self.proxy_api_request("GET")
            return
        if (
            request_path in ("/admin", "/admin/")
            or request_path.startswith("/admin/")
        ):
            super().do_GET()
            return
        if (
            request_path.startswith("/assets/")
            or request_path.startswith("/pages/")
            or request_path == "/favicon.svg"
        ):
            super().do_GET()
            return
        if request_path in ("/", "/index.html"):
            self.send_response(302)
            self.send_header("Location", "/docs/pages/index.html")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return
        if not request_path.startswith("/docs/"):
            self.send_error(404, "Not found")
            return
        super().do_GET()

    def do_POST(self):
        request_path = urlsplit(self.path).path
        if request_path == "/api/v1/readings":
            self.proxy_render_reading()
            return
        if request_path == "/api/v1/admin/login":
            self.proxy_api_request("POST")
            return
        if not request_path.startswith("/api/v1/alerts/"):
            self.send_error(404, "Not found")
            return
        self.proxy_api_request("POST")

    def proxy_api_request(self, method):
        headers = {}
        admin_session = self.headers.get("X-Admin-Session")
        if admin_session:
            headers["X-Admin-Session"] = admin_session
        data = None
        if method == "POST":
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self.send_error(400, "Invalid content length")
                return
            max_body_size = (
                64 * 1024
                if urlsplit(self.path).path == "/api/v1/admin/login"
                else 2048
            )
            if not 0 <= length <= max_body_size:
                self.send_error(413, "Request body too large")
                return
            data = self.rfile.read(length)
            headers["Content-Length"] = str(length)
            content_type = self.headers.get("Content-Type")
            if content_type:
                headers["Content-Type"] = content_type
        status, body = get_response(
            f"{API_BASE_URL}{self.path}",
            headers=headers,
            data=data,
            method=method,
        )
        if status is None:
            status = 503
            body = json.dumps({"error": "api indisponivel"}).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except BrokenPipeError:
            pass

    def proxy_render_reading(self):
        if self.headers.get("X-Device-Token") != WOKWI_PROXY_TOKEN:
            status = 401
            body = json.dumps({"error": "token local invalido"}).encode("utf-8")
        elif not RENDER_DEVICE_TOKEN:
            status = 503
            body = json.dumps(
                {
                    "error": (
                        "Configure DEVICE_API_TOKEN em secrets.h ou "
                        "RENDER_DEVICE_TOKEN no ambiente local"
                    )
                }
            ).encode("utf-8")
        else:
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 1 <= length <= 4096:
                    raise ValueError
                data = self.rfile.read(length)
            except ValueError:
                status = 400
                body = json.dumps({"error": "tamanho do corpo invalido"}).encode(
                    "utf-8"
                )
            else:
                status, body = get_response(
                    RENDER_API_URL,
                    headers={
                        "Content-Type": "application/json",
                        "X-Device-Token": RENDER_DEVICE_TOKEN,
                    },
                    data=data,
                    method="POST",
                    timeout=65,
                )
                if status is None:
                    status = 503
                    body = json.dumps({"error": "Render indisponivel"}).encode(
                        "utf-8"
                    )

        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except BrokenPipeError:
            pass


def make_site_server():
    return ThreadingHTTPServer(("127.0.0.1", SITE_PORT), FrontendOnlyHandler)


def ensure_service(name, is_running, create_server, owned_servers):
    if is_running():
        print(f"{name}: ja ativo", flush=True)
        return

    try:
        server = create_server()
    except OSError as error:
        if is_running():
            print(f"{name}: ja ativo", flush=True)
            return
        port_setting = "API_PORT" if name == "API" else "SITE_PORT"
        port = API_PORT if name == "API" else SITE_PORT
        raise RuntimeError(
            f"{name}: nao foi possivel iniciar na porta {port}; ela pode estar "
            f"ocupada por outro processo. Encerre esse processo ou configure "
            f"{port_setting} com outra porta."
        ) from error

    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    owned_servers.append(server)
    print(f"{name}: iniciado", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()

    if args.check:
        api_ready = api_is_running()
        site_ready = site_is_running()
        print(f"API: {'online' if api_ready else 'offline'}")
        print(f"Site: {'online' if site_ready else 'offline'}")
        return 0 if api_ready and site_ready else 1

    owned_servers = []
    print("Iniciando servicos CUIDA+", flush=True)
    try:
        ensure_service("API", api_is_running, make_api_server, owned_servers)
        ensure_service("Site", site_is_running, make_site_server, owned_servers)
        print(f"Painel local: {SITE_URL}", flush=True)
        print(
            "Para mostrar leituras do Wokwi neste painel, selecione "
            "CURA/wokwi.local.toml e compile o ambiente `wokwi`.",
            flush=True,
        )
        threading.Event().wait()
    except KeyboardInterrupt:
        print("Encerrando servicos CUIDA+", flush=True)
    finally:
        for server in reversed(owned_servers):
            server.shutdown()
            server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())