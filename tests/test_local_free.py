import ipaddress
import json
import socket
import urllib.error
import urllib.request

from local.server import LocalServer


def test_local_server_works_without_outbound_network_or_credentials(monkeypatch):
    for key in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN", "AWS_PROFILE"):
        monkeypatch.delenv(key, raising=False)

    connect = socket.create_connection

    def local_only(address, *args, **kwargs):
        host = address[0]
        if host.lower() != "localhost" and not ipaddress.ip_address(host).is_loopback:
            raise AssertionError(f"Blocked non-local connection to {host}")
        return connect(address, *args, **kwargs)

    monkeypatch.setattr(socket, "create_connection", local_only)
    server = LocalServer("127.0.0.1", 0)
    server.start()
    base = f"http://127.0.0.1:{server.address[1]}"

    def call(method, path, data=None, token=None):
        body = json.dumps(data).encode() if data is not None else None
        headers = {"content-type": "application/json"}
        if token:
            headers["authorization"] = f"Bearer {token}"
        request = urllib.request.Request(base + path, data=body, headers=headers, method=method)
        try:
            response = urllib.request.urlopen(request, timeout=4)
        except urllib.error.HTTPError as error:
            response = error
        return response.status, json.loads(response.read())

    try:
        server.seed(1)
        _, scanner = call("POST", "/local/login", {"username": "scanner1", "password": "scanner1-demo"})
        _, organizer = call("POST", "/local/login", {"username": "organizer1", "password": "organizer1-demo"})
        status, attendee = call("POST", "/api/register", {"name": "Ada Lovelace", "email": "ada@example.test"})
        assert status == 201

        status, checked = call("POST", "/api/checkin", {"request_id": "free-checkin", "gate": "Main", "token": attendee["qr_token"]}, scanner["token"])
        assert status == 200 and checked["result"] == "success"
        status, duplicate = call("POST", "/api/checkin", {"request_id": "free-duplicate", "gate": "North", "token": attendee["qr_token"]}, scanner["token"])
        assert status == 200 and duplicate["result"] == "duplicate" and duplicate["flagged"] is True
        status, forged = call("POST", "/api/checkin", {"request_id": "free-forged", "gate": "Main", "token": "not-a-valid-token"}, scanner["token"])
        assert status == 200 and forged["result"] == "invalid"
        status, stats = call("GET", "/api/stats", token=organizer["token"])
        assert status == 200 and stats["registered"] == 2 and stats["checked_in"] == 1 and stats["flagged"] == 1
    finally:
        server.close()
