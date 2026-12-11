"""HTTP integration coverage for the threaded local Lambda adapter."""
from __future__ import annotations
import json
import time
import urllib.error
import urllib.request
import pytest
from local.server import LocalServer

@pytest.fixture
def local_server():
    server = LocalServer("127.0.0.1", 0)
    server.start()
    host, port = server.address
    yield f"http://{host}:{port}", server
    server.close()

def call(base: str, method: str, path: str, payload=None, token: str | None = None):
    data = json.dumps(payload).encode() if payload is not None else None
    headers = {"content-type": "application/json"}
    if token: headers["authorization"] = f"Bearer {token}"
    request = urllib.request.Request(base + path, data=data, headers=headers, method=method)
    try:
        response = urllib.request.urlopen(request, timeout=4)
    except urllib.error.HTTPError as exc:
        response = exc
    return response.status, json.loads(response.read())

def login(base: str, user: str, password: str):
    status, result = call(base, "POST", "/local/login", {"username": user, "password": password})
    assert status == 200
    return result["token"]

def test_local_login_register_scan_duplicate_forgery_roster_stats_override_and_roles(local_server):
    base, _ = local_server
    scanner = login(base, "scanner1", "scanner1-demo")
    organizer = login(base, "organizer1", "organizer1-demo")
    status, attendee = call(base, "POST", "/api/register", {"name": "Ada Lovelace", "email": "ada@example.com"})
    assert status == 201
    status, success = call(base, "POST", "/api/checkin", {"request_id": "local-1", "gate": "North", "token": attendee["qr_token"]}, scanner)
    assert status == 200 and success["result"] == "success"
    status, duplicate = call(base, "POST", "/api/checkin", {"request_id": "local-2", "gate": "South", "token": attendee["qr_token"]}, scanner)
    assert status == 200 and duplicate["result"] == "duplicate" and duplicate["gate"] == "North"
    status, forged = call(base, "POST", "/api/checkin", {"request_id": "local-forged", "gate": "North", "token": "forged"}, scanner)
    assert status == 200 and forged["result"] == "invalid"
    status, roster = call(base, "GET", "/api/roster?limit=5", token=scanner)
    assert status == 200 and roster["items"][0]["reg_id"] == attendee["reg_id"]
    assert "email" not in roster["items"][0]
    assert call(base, "GET", "/api/stats", token=scanner)[0] == 403
    status, stats = call(base, "GET", "/api/stats", token=organizer)
    assert status == 200 and stats["registered"] == 1 and stats["checked_in"] == 1
    status, overridden = call(base, "POST", "/api/override", {"reg_id": attendee["reg_id"], "gate": "South", "reason": "Shared pass report", "request_id": "local-override"}, organizer)
    assert status == 200 and overridden["gate"] == "South"
    status, audit = call(base, "GET", "/api/audit?limit=10", token=organizer)
    assert status == 200 and any(item["action"] == "override" and item["detail"]["reason"] == "Shared pass report" for item in audit["items"])

def test_local_notification_failure_does_not_block_checkin(local_server):
    base, _ = local_server
    scanner = login(base, "scanner1", "scanner1-demo")
    assert call(base, "POST", "/local/chaos", {"notify_fail_rate": 1.0})[0] == 200
    _, attendee = call(base, "POST", "/api/register", {"name": "Grace Hopper", "email": "grace@example.com"})
    started = time.monotonic()
    status, result = call(base, "POST", "/api/checkin", {"request_id": "notify-failure", "gate": "A", "token": attendee["qr_token"]}, scanner)
    elapsed = time.monotonic() - started
    assert status == 200 and result["result"] == "success" and elapsed < 1.0
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline:
        _, dlq = call(base, "GET", "/local/dlq")
        if dlq["items"]: break
        time.sleep(0.02)
    assert dlq["items"]
