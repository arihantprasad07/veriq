"""Threaded local HTTP server that routes to the production Lambda handlers."""
from __future__ import annotations
import argparse
import ipaddress
import json
import os
import secrets
import socket
import ssl
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit
from moto import mock_aws
from local.handlers import ROOT, load_handler
from local.seed import seed_attendees

USERS_PATH = ROOT / "local" / "demo_users.json"
WEB_ROOT = ROOT / "web"
LOCAL_DIR = ROOT / ".local"

def lan_ipv4_addresses() -> list[str]:
    """Return usable IPv4 addresses for URLs reachable on the local network."""
    try:
        records = socket.getaddrinfo(socket.gethostname(), None, family=socket.AF_INET)
    except OSError:
        return []
    addresses = {record[4][0] for record in records}
    return sorted(address for address in addresses if not ipaddress.ip_address(address).is_loopback and not ipaddress.ip_address(address).is_link_local)

class LocalServer:
    def __init__(self, host: str = "127.0.0.1", port: int = 0, https: bool = False) -> None:
        self._old_env = {key: os.environ.get(key) for key in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_DEFAULT_REGION", "AWS_REGION", "AWS_EC2_METADATA_DISABLED", "TABLE_NAME", "SIGNER", "NOTIFY_MODE")}
        os.environ.update({"AWS_ACCESS_KEY_ID": "local-only", "AWS_SECRET_ACCESS_KEY": "local-only", "AWS_DEFAULT_REGION": "us-east-1", "AWS_REGION": "us-east-1", "AWS_EC2_METADATA_DISABLED": "true", "TABLE_NAME": "veriq-local-events", "SIGNER": "local", "NOTIFY_MODE": "log"})
        self._mock = mock_aws()
        self._mock.start()
        from common import config
        from common.repo import create_table
        self.config = config
        self._old_config = (config.TABLE_NAME, config.SIGNER, config.NOTIFY_MODE, config.NOTIFY_FAIL_RATE)
        config.TABLE_NAME = "veriq-local-events"; config.SIGNER = "local"; config.NOTIFY_MODE = "log"; config.NOTIFY_FAIL_RATE = 0.0
        import boto3
        self.client = boto3.client("dynamodb", region_name="us-east-1")
        create_table(self.client, "veriq-local-events")
        self.handlers = {name: load_handler(name) for name in ("register", "lookup", "checkin", "override", "stats", "audit", "roster", "notifier")}
        self.tokens: dict[str, dict[str, Any]] = {}
        self.dlq: list[dict[str, Any]] = []
        self._lock = threading.RLock()
        self._threads: list[threading.Thread] = []
        self.https = https
        self.httpd = ThreadingHTTPServer((host, port), self._handler_type())
        self.httpd.app = self  # type: ignore[attr-defined]
        if https:
            self._enable_https()

    @property
    def address(self) -> tuple[str, int]:
        return self.httpd.server_address[0], self.httpd.server_address[1]

    def _handler_type(self):
        app = self
        class Handler(SimpleHTTPRequestHandler):
            server_version = "VerIQLocal/1.0"
            def __init__(self, *args, **kwargs):
                super().__init__(*args, directory=str(WEB_ROOT), **kwargs)
            def log_message(self, format: str, *args: Any) -> None:
                # Avoid logging paths that could contain request values.
                return
            def translate_path(self, path: str) -> str:
                requested = unquote(urlsplit(path).path).lstrip("/") or "index.html"
                candidate = (WEB_ROOT / requested).resolve()
                if candidate != WEB_ROOT and WEB_ROOT not in candidate.parents:
                    return str(WEB_ROOT / "index.html")
                return str(candidate)
            def do_GET(self) -> None:
                parsed = urlsplit(self.path)
                if parsed.path.startswith("/api/") or parsed.path.startswith("/local/"):
                    self._dispatch("GET", parsed.path, parse_qs(parsed.query))
                else:
                    super().do_GET()
            def do_POST(self) -> None:
                parsed = urlsplit(self.path)
                query = parse_qs(parsed.query)
                length = int(self.headers.get("Content-Length", "0"))
                raw_body = self.rfile.read(length).decode("utf-8") if length else "{}"
                self._dispatch("POST", parsed.path, query, raw_body)
            def _dispatch(self, method: str, path: str, query: dict[str, list[str]], raw_body: str = "{}") -> None:
                try:
                    status, payload = app.dispatch(method, path, query, raw_body, self.headers.get("Authorization", ""))
                except Exception:
                    status, payload = 500, {"error": "internal", "message": "Something went wrong"}
                body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers(); self.wfile.write(body)
        return Handler

    def _enable_https(self) -> None:
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.x509.oid import NameOID
        from datetime import datetime, timedelta, timezone
        LOCAL_DIR.mkdir(exist_ok=True)
        key_path, cert_path = LOCAL_DIR / "server-key.pem", LOCAL_DIR / "server-cert.pem"
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "VerIQ local demo")])
        now = datetime.now(timezone.utc)
        subject_alt_names = [x509.DNSName("localhost"), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
        subject_alt_names.extend(x509.IPAddress(ipaddress.ip_address(address)) for address in lan_ipv4_addresses())
        cert = x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(minutes=1)).not_valid_after(now + timedelta(days=7)).add_extension(x509.SubjectAlternativeName(subject_alt_names), critical=False).sign(key, hashes.SHA256())
        key_path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL, serialization.NoEncryption()))
        cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); context.load_cert_chain(cert_path, key_path)
        self.httpd.socket = context.wrap_socket(self.httpd.socket, server_side=True)

    def _claims(self, authorization: str) -> dict[str, Any] | None:
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() != "bearer" or not token:
            return None
        with self._lock:
            return self.tokens.get(token)

    def _api_event(self, method: str, path: str, query: dict[str, list[str]], raw_body: str, authorization: str, path_params: dict[str, str] | None = None) -> dict[str, Any]:
        claims = self._claims(authorization)
        authorizer = {"jwt": {"claims": claims}} if claims is not None else {}
        return {"version": "2.0", "routeKey": f"{method} {path}", "rawPath": path, "headers": {}, "requestContext": {"authorizer": authorizer}, "pathParameters": path_params, "queryStringParameters": {key: values[-1] for key, values in query.items()}, "body": raw_body, "isBase64Encoded": False}

    def dispatch(self, method: str, path: str, query: dict[str, list[str]], raw_body: str, authorization: str) -> tuple[int, dict[str, Any]]:
        if path == "/local/login" and method == "POST":
            try: request = json.loads(raw_body)
            except json.JSONDecodeError: return 400, {"error": "bad_request", "message": "Body must be a JSON object"}
            users = json.loads(USERS_PATH.read_text(encoding="utf-8"))
            user = users.get(str(request.get("username", "")))
            if not user or request.get("password") != user["password"]:
                return 401, {"error": "unauthorized", "message": "Invalid username or password"}
            username = str(request["username"]); token = secrets.token_urlsafe(32)
            group_claim: list[str] | str = f"[{user['groups'][0]}]" if user.get("string_groups") else user["groups"]
            claims = {"username": username, "sub": username, "cognito:groups": group_claim}
            with self._lock: self.tokens[token] = claims
            return 200, {"token": token, "username": username, "groups": user["groups"]}
        if path == "/local/chaos" and method == "POST":
            try: value = float(json.loads(raw_body).get("notify_fail_rate"))
            except (ValueError, TypeError, json.JSONDecodeError): return 400, {"error": "bad_request", "message": "notify_fail_rate must be between 0 and 1"}
            if not 0 <= value <= 1: return 400, {"error": "bad_request", "message": "notify_fail_rate must be between 0 and 1"}
            self.config.NOTIFY_FAIL_RATE = value
            return 200, {"notify_fail_rate": value}
        if path == "/local/dlq" and method == "GET":
            with self._lock: return 200, {"items": list(self.dlq)}
        route, params = self._route(method, path)
        if route is None: return 404, {"error": "not_found", "message": "Route not found"}
        event = self._api_event(method, path, query, raw_body, authorization, params)
        response = self.handlers[route](event, None)
        result_body = json.loads(response.get("body", "{}"))
        status = int(response.get("statusCode", 500))
        if method == "POST" and path in ("/api/checkin", "/api/override") and status == 200 and result_body.get("result") == "success":
            self._enqueue_notification("checkin" if path == "/api/checkin" else "override", result_body)
        return status, result_body

    @staticmethod
    def _route(method: str, path: str) -> tuple[str | None, dict[str, str] | None]:
        static = {("POST", "/api/register"): "register", ("POST", "/api/checkin"): "checkin", ("POST", "/api/override"): "override", ("GET", "/api/stats"): "stats", ("GET", "/api/audit"): "audit", ("GET", "/api/roster"): "roster"}
        if (method, path) in static: return static[(method, path)], None
        if method == "GET" and path.startswith("/api/attendees/"):
            return "lookup", {"reg_id": unquote(path.rsplit("/", 1)[-1])}
        return None, None

    def _enqueue_notification(self, action: str, result: dict[str, Any]) -> None:
        from common.repo import Repo
        attendee = Repo().attendee_by_reg(result.get("attendee", {}).get("reg_id", "")) or {}
        image = {"SK": {"S": "AUDIT"}, "action": {"S": action}, "result": {"S": "success"}, "attendee_id": {"S": attendee.get("attendee_id", "")}, "reg_id": {"S": attendee.get("reg_id", "")}, "name": {"S": attendee.get("name", "")}, "email": {"S": attendee.get("email", "")}, "gate": {"S": result.get("gate", "")}, "time": {"S": result.get("checked_in_at", "")}}
        record = {"eventID": secrets.token_hex(8), "eventName": "INSERT", "dynamodb": {"NewImage": image}}
        thread = threading.Thread(target=self._deliver_notification, args=(record,), daemon=True)
        self._threads.append(thread); thread.start()

    def _deliver_notification(self, record: dict[str, Any]) -> None:
        event = {"Records": [record]}
        for attempt in range(3):
            result = self.handlers["notifier"](event, None)
            if not result.get("batchItemFailures"):
                return
            if attempt < 2: time.sleep(0.05 * (attempt + 1))
        with self._lock: self.dlq.append(record)

    def seed(self, count: int) -> list[dict[str, str]]:
        return seed_attendees(self.handlers["register"], count)

    def start(self) -> None:
        self._serve_thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self._serve_thread.start()

    def close(self) -> None:
        self.httpd.shutdown(); self.httpd.server_close()
        for thread in self._threads: thread.join(timeout=1)
        self._mock.stop()
        self.config.TABLE_NAME, self.config.SIGNER, self.config.NOTIFY_MODE, self.config.NOTIFY_FAIL_RATE = self._old_config
        for key, value in self._old_env.items():
            if value is None: os.environ.pop(key, None)
            else: os.environ[key] = value

def print_seed(rows: list[dict[str, str]]) -> None:
    print("Registration ID  QR token")
    print("---------------  --------")
    for row in rows: print(f"{row['reg_id']:<15}  {row['token']}")

def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Run VerIQ's offline local demo")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--https", action="store_true")
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args(argv)
    server = LocalServer(args.host, args.port, args.https)
    if args.seed: print_seed(server.seed(args.seed))
    server.start()
    scheme = "https" if args.https else "http"
    print(f"VerIQ local demo (this laptop): {scheme}://127.0.0.1:{server.address[1]}")
    lan_addresses = lan_ipv4_addresses()
    if lan_addresses:
        print("Phone access on the same Wi-Fi or phone hotspot:")
        for address in lan_addresses:
            print(f"  {scheme}://{address}:{server.address[1]}")
    else:
        print("No LAN IPv4 address found. Connect to Wi-Fi/hotspot, then check the laptop's network address.")
    if args.https: print(f"Self-signed certificate: {LOCAL_DIR / 'server-cert.pem'}")
    try:
        while True: time.sleep(1)
    except KeyboardInterrupt:
        print("Stopping local demo")
    finally:
        server.close()

if __name__ == "__main__":
    main()
