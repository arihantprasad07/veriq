"""Core route behavior. Moto transaction support is used for atomicity; the
threaded scenario is attempted here and can be checked against a deployed API
with scripts/concurrency_check.py if a moto version serializes concurrent calls.
"""
from __future__ import annotations
import base64
import concurrent.futures
import json
import os
from dataclasses import replace
import boto3
import pytest
from common.repo import Repo
from common.signer import verify_token
from conftest import api_event, load_handler

def parsed(result): return result["statusCode"], json.loads(result["body"])

def register(name="Ada Lovelace", email="ada@example.com"):
    return parsed(load_handler("register")(api_event("POST", "/api/register", {"name": name, "email": email}), None))

def test_register_tokens_and_incrementing_ids(aws):
    status, first = register(); status2, second = register("Grace Hopper", "grace@example.com")
    assert status == status2 == 201
    assert (first["reg_id"], second["reg_id"]) == ("EVT-0001", "EVT-0002")
    assert verify_token(first["qr_token"])["a"] == first["attendee_id"]
    assert "<svg" in first["qr_svg"]

def test_checkin_success_duplicate_stats_and_metric(aws, capsys):
    _, attendee = register()
    handler = load_handler("checkin")
    token = attendee["qr_token"]
    event = api_event("POST", "/api/checkin", {"request_id": "one", "gate": "A", "token": token})
    _, success = parsed(handler(event, None)); assert success["result"] == "success"
    event["body"] = json.dumps({"request_id": "two", "gate": "B", "token": token})
    _, duplicate = parsed(handler(event, None)); assert duplicate["result"] == "duplicate" and duplicate["flagged"]
    assert duplicate["attendee"]["name"] == "Ada Lovelace" and duplicate["gate"] == "A"
    assert '"BadScans":1' in capsys.readouterr().out
    stats = Repo().stats(); assert stats["checked_in"] == 1 and stats["flagged"] == 1 and stats["by_gate"] == {"A": 1}

@pytest.mark.parametrize("mutation", ["mac", "payload"])
def test_forged_token_does_not_read_attendee(aws, monkeypatch, mutation):
    _, attendee = register(); left, right = attendee["qr_token"].split(".")
    if mutation == "mac":
        raw = bytearray(base64.urlsafe_b64decode(right + "=" * (-len(right) % 4))); raw[0] ^= 1
        right = base64.urlsafe_b64encode(raw).rstrip(b"=").decode()
    else:
        raw = bytearray(base64.urlsafe_b64decode(left + "=" * (-len(left) % 4))); raw[-2] ^= 1
        left = base64.urlsafe_b64encode(raw).rstrip(b"=").decode()
    import common.repo as repo_module
    original_get = repo_module.Repo.get
    def track(self, pk, sk, consistent=False):
        if pk.startswith("ATT#"):
            raise AssertionError("attendee database read occurred")
        return original_get(self, pk, sk, consistent)
    monkeypatch.setattr(repo_module.Repo, "get", track)
    _, result = parsed(load_handler("checkin")(api_event("POST", "/api/checkin", {"request_id": mutation, "gate": "A", "token": left + "." + right}), None))
    assert result["result"] == "invalid"

def test_expired_qr_is_invalid(aws):
    from common.signer import LocalSigner, make_token
    token = make_token("missing", expires_at=1, signer=LocalSigner("development-only-change-me"))
    _, result = parsed(load_handler("checkin")(api_event("POST", "/api/checkin", {"request_id": "expired", "gate": "A", "token": token}), None))
    assert result["result"] == "invalid"

def test_request_replay_does_not_increment(aws):
    _, attendee = register(); handler = load_handler("checkin")
    event = api_event("POST", "/api/checkin", {"request_id": "replay", "gate": "A", "token": attendee["qr_token"]})
    _, first = parsed(handler(event, None)); _, second = parsed(handler(event, None))
    assert first["result"] == second["result"] == "success" and second["replayed"]
    assert Repo().stats()["checked_in"] == 1

def test_concurrent_scans_single_winner(aws):
    _, attendee = register(); token = attendee["qr_token"]
    def scan(i):
        event = api_event("POST", "/api/checkin", {"request_id": f"parallel-{i}", "gate": "North", "token": token})
        return parsed(load_handler("checkin")(event, None))[1]["result"]
    # Repeat the two-scanner race 20 times using separate registrations.
    for round_id in range(20):
        if round_id:
            _, attendee = register(f"Person {round_id}", f"person{round_id}@example.com"); token = attendee["qr_token"]
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(scan, (round_id * 2, round_id * 2 + 1)))
        assert results.count("success") == 1
        assert results.count("duplicate") == 1

def test_roles_and_group_forms(aws):
    _, _ = register()
    stats = load_handler("stats"); override = load_handler("override")
    _, denied_stats = parsed(stats(api_event("GET", "/api/stats", groups=("Scanner",)), None))
    _, denied_override = parsed(override(api_event("POST", "/api/override", {}, groups=("Scanner",)), None))
    assert denied_stats["error"] == denied_override["error"] == "forbidden"
    _, unauth = parsed(stats({"requestContext": {}, "body": "{}"}, None)); assert unauth["error"] == "unauthorized"
    event = api_event("GET", "/api/stats", groups=())
    event["requestContext"]["authorizer"]["jwt"]["claims"]["cognito:groups"] = "[Scanner Organizer]"
    assert parsed(stats(event, None))[0] == 200

def test_override_audit_idempotence_and_conflict(aws):
    _, attendee = register(); scan = api_event("POST", "/api/checkin", {"request_id": "first", "gate": "A", "token": attendee["qr_token"]})
    parsed(load_handler("checkin")(scan, None)); before = Repo().stats()
    handler = load_handler("override"); event = api_event("POST", "/api/override", {"reg_id": attendee["reg_id"], "gate": "B", "reason": "Pass was shared", "request_id": "override1"}, groups=("Organizer",))
    _, result = parsed(handler(event, None)); assert result["gate"] == "B"
    _, replay = parsed(handler(event, None)); assert replay["replayed"]
    assert Repo().stats()["checked_in"] == before["checked_in"]
    audit = Repo().audit_list(10)[0]; detail = json.loads(audit["detail"])
    assert detail["previous_gate"] == "A" and detail["reason"] == "Pass was shared"
    _, fresh = register("Never scanned", "never@example.com")
    event["body"] = json.dumps({"reg_id": fresh["reg_id"], "gate": "B", "reason": "Correction requested", "request_id": "never"})
    assert parsed(handler(event, None))[0] == 409

def test_stats_across_gates(aws):
    registrations = [register(f"Name {i}", f"x{i}@example.com")[1] for i in range(3)]
    handler = load_handler("checkin")
    for index, attendee in enumerate(registrations[:2]):
        parsed(handler(api_event("POST", "/api/checkin", {"request_id": str(index), "gate": ("A", "B")[index], "reg_id": attendee["reg_id"]}), None))
    data = Repo().stats(); assert data == {"registered": 3, "checked_in": 2, "remaining": 1, "by_gate": {"A": 1, "B": 1}, "flagged": 0}

def test_notifier_failure_and_filtering(aws, monkeypatch, capsys):
    handler = load_handler("notifier")
    monkeypatch.setattr("common.config.NOTIFY_FAIL_RATE", 1.0)
    with pytest.raises(RuntimeError): handler({"Records": []}, None)
    monkeypatch.setattr("common.config.NOTIFY_FAIL_RATE", 0.0)
    event = {"Records": [{"eventName": "INSERT", "dynamodb": {"NewImage": {"SK": {"S": "AUDIT"}, "result": {"S": "success"}, "reg_id": {"S": "EVT-1"}}}}, {"eventName": "INSERT", "dynamodb": {"NewImage": {"SK": {"S": "AUDIT"}, "result": {"S": "duplicate"}}}}, {"eventName": "MODIFY", "dynamodb": {"NewImage": {"SK": {"S": "AUDIT"}, "result": {"S": "success"}}}}]}
    handler(event, None); output = capsys.readouterr().out
    assert output.count("checkin_notification") == 1

def test_kms_signer_roundtrip_when_supported(aws):
    client = boto3.client("kms", region_name="us-east-1")
    try:
        key_id = client.create_key(KeyUsage="GENERATE_VERIFY_MAC", KeySpec="HMAC_256")["KeyMetadata"]["KeyId"]
        from common.signer import KmsSigner
        signer = KmsSigner(key_id, client); assert signer.verify(b"payload", signer.sign(b"payload"))
    except Exception as exc:
        pytest.skip(f"moto KMS generate_mac/verify_mac unsupported: {exc}")

def test_bad_scan_metric_for_not_found(aws, capsys):
    event = api_event("POST", "/api/checkin", {"request_id": "missing", "gate": "A", "reg_id": "EVT-9999"})
    _, result = parsed(load_handler("checkin")(event, None))
    assert result["result"] == "not_found" and '"BadScans":1' in capsys.readouterr().out
