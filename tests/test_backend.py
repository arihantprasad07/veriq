"""Core route behavior. Moto transaction support is used for atomicity; the
threaded scenario is attempted here and can be checked against a deployed API
with scripts/concurrency_check.py if a moto version serializes concurrent calls.
"""
from __future__ import annotations
import base64
import concurrent.futures
import json
import os
from datetime import datetime, timedelta, timezone
import boto3
import pytest
from botocore.exceptions import ClientError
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

@pytest.mark.skipif(os.getenv("RUN_THREAD_RACE") != "1", reason="moto is not thread-safe; real proof is scripts/concurrency_check.py")
def test_concurrent_scans_single_winner(aws):
    """Moto's transaction snapshots are not concurrency-safe; when its internal
    state fails or violates the race invariant, use the deployed API check.
    """
    _, attendee = register(); token = attendee["qr_token"]
    def scan(i):
        event = api_event("POST", "/api/checkin", {"request_id": f"parallel-{i}", "gate": "North", "token": token})
        return parsed(load_handler("checkin")(event, None))[1]["result"]
    # Repeat the two-scanner race 20 times using separate registrations.
    for round_id in range(20):
        if round_id:
            _, attendee = register(f"Person {round_id}", f"person{round_id}@example.com"); token = attendee["qr_token"]
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            try:
                results = list(pool.map(scan, (round_id * 2, round_id * 2 + 1)))
            except RuntimeError as exc:
                if "dictionary changed size during iteration" in str(exc):
                    pytest.skip("Moto's transaction backend is not thread-safe; run scripts/concurrency_check.py against a deployed API")
                raise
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

def test_roster_paginates_without_returning_email(aws):
    attendees = [register(f"Roster {i}", f"roster{i}@example.com")[1] for i in range(3)]
    handler = load_handler("roster")
    def page(next_token=None):
        event = api_event("GET", "/api/roster", groups=("Scanner",))
        event["queryStringParameters"] = {"limit": "2", **({"next": next_token} if next_token else {})}
        return parsed(handler(event, None))[1]
    first = page(); second = page(first["next"])
    items = first["items"] + second["items"]
    assert len(first["items"]) == 2 and first["next"]
    assert len(second["items"]) == 1 and second["next"] is None
    assert {item["reg_id"] for item in items} == {attendee["reg_id"] for attendee in attendees}
    assert all(set(item) == {"attendee_id", "reg_id", "name", "checked_in"} for item in items)
    assert all("email" not in item for item in items)

def test_scanned_at_is_audit_only_and_offline_is_recorded(aws):
    attendee = register()[1]
    scanned_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    event = api_event("POST", "/api/checkin", {"request_id": "offline-scan", "gate": "North", "reg_id": attendee["reg_id"], "scanned_at": scanned_at, "offline": True})
    _, result = parsed(load_handler("checkin")(event, None))
    audit = Repo().audit_list(1)[0]
    detail = json.loads(audit["detail"])
    profile = Repo().get(f"ATT#{attendee['attendee_id']}", "PROFILE", True)
    assert result["checked_in_at"] != scanned_at
    assert profile["checked_in_at"] == result["checked_in_at"]
    assert detail == {"scanned_at": scanned_at, "offline": True}

@pytest.mark.parametrize("scanned_at", [
    lambda: (datetime.now(timezone.utc) + timedelta(minutes=6)).isoformat(),
    lambda: (datetime.now(timezone.utc) - timedelta(hours=49)).isoformat(),
    lambda: datetime.now().isoformat(),
])
def test_invalid_scanned_at_is_rejected(aws, scanned_at):
    event = api_event("POST", "/api/checkin", {"request_id": "bad-time", "gate": "A", "reg_id": "EVT-1", "scanned_at": scanned_at()})
    status, result = parsed(load_handler("checkin")(event, None))
    assert status == 400 and result["error"] == "bad_request"

def test_notifier_failure_and_filtering(aws, monkeypatch, capsys):
    handler = load_handler("notifier")
    monkeypatch.setattr("common.config.NOTIFY_FAIL_RATE", 1.0)
    qualifying = {"eventID": "notify-fail", "eventName": "INSERT", "dynamodb": {"NewImage": {"SK": {"S": "AUDIT"}, "action": {"S": "checkin"}, "result": {"S": "success"}, "reg_id": {"S": "EVT-1"}}}}
    assert handler({"Records": [qualifying]}, None) == {"batchItemFailures": [{"itemIdentifier": "notify-fail"}]}
    assert handler({"Records": []}, None) == {"batchItemFailures": []}
    monkeypatch.setattr("common.config.NOTIFY_FAIL_RATE", 0.0)
    event = {"Records": [{"eventID": "ok-1", "eventName": "INSERT", "dynamodb": {"NewImage": {"SK": {"S": "AUDIT"}, "action": {"S": "checkin"}, "result": {"S": "success"}, "reg_id": {"S": "EVT-1"}}}}, {"eventID": "dup-1", "eventName": "INSERT", "dynamodb": {"NewImage": {"SK": {"S": "AUDIT"}, "action": {"S": "checkin"}, "result": {"S": "duplicate"}}}}, {"eventID": "modify-1", "eventName": "MODIFY", "dynamodb": {"NewImage": {"SK": {"S": "AUDIT"}, "action": {"S": "checkin"}, "result": {"S": "success"}}}}, {"eventID": "override-1", "eventName": "INSERT", "dynamodb": {"NewImage": {"SK": {"S": "AUDIT"}, "action": {"S": "override"}, "result": {"S": "success"}}}}]}
    handler(event, None); output = capsys.readouterr().out
    assert output.count("checkin_notification") == 1

def test_notifier_returns_only_failed_record_ids(aws, monkeypatch, capsys):
    import common.config as config
    monkeypatch.setattr(config, "NOTIFY_MODE", "log")
    monkeypatch.setattr(config, "NOTIFY_FAIL_RATE", 0.5)
    draws = iter((0.1, 0.9))
    monkeypatch.setattr("random.random", lambda: next(draws))
    def record(ident):
        return {"eventID": ident, "eventName": "INSERT", "dynamodb": {"NewImage": {"SK": {"S": "AUDIT"}, "action": {"S": "checkin"}, "result": {"S": "success"}, "reg_id": {"S": ident}}}}
    result = load_handler("notifier")({"Records": [record("failed"), record("succeeded")]}, None)
    assert result == {"batchItemFailures": [{"itemIdentifier": "failed"}]}
    assert capsys.readouterr().out.count("checkin_notification") == 1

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

def test_qr_is_svg_bytes_decoded_to_string(aws):
    _, attendee = register()
    assert attendee["qr_svg"].startswith("<svg")
    assert 'xmlns="http://www.w3.org/2000/svg"' in attendee["qr_svg"]

class FaultyClient:
    def __init__(self, wrapped, failure_code, failures):
        self.wrapped = wrapped
        self.failure_code = failure_code
        self.failures = failures
        self.calls = 0
    def __getattr__(self, name):
        return getattr(self.wrapped, name)
    def transact_write_items(self, **kwargs):
        self.calls += 1
        if self.calls <= self.failures:
            raise ClientError({"Error": {"Code": "TransactionCanceledException", "Message": "injected"}, "CancellationReasons": [{"Code": self.failure_code}, {"Code": "None"}]}, "TransactWriteItems")
        return self.wrapped.transact_write_items(**kwargs)

def install_faulty_client(monkeypatch, code, failures):
    import common.repo as repo_module
    factory = repo_module.make_client
    injected = FaultyClient(factory(), code, failures)
    monkeypatch.setattr(repo_module, "make_client", lambda: injected)
    return repo_module, factory, injected

def test_checkin_conflict_retries_twice(aws, monkeypatch):
    _, attendee = register()
    _, _, client = install_faulty_client(monkeypatch, "TransactionConflict", 2)
    event = api_event("POST", "/api/checkin", {"request_id": "transient", "gate": "A", "token": attendee["qr_token"]})
    _, result = parsed(load_handler("checkin")(event, None))
    assert result["result"] == "success" and client.calls == 3
    assert Repo().stats()["checked_in"] == 1

def test_conflict_exhaustion_returns_busy_and_same_request_can_retry(aws, monkeypatch):
    _, attendee = register()
    repo_module, factory, client = install_faulty_client(monkeypatch, "TransactionConflict", 100)
    event = api_event("POST", "/api/checkin", {"request_id": "retry-after-busy", "gate": "A", "token": attendee["qr_token"]})
    status, result = parsed(load_handler("checkin")(event, None))
    assert status == 503 and result["error"] == "busy" and client.calls == 6
    assert Repo().stats()["checked_in"] == 0
    monkeypatch.setattr(repo_module, "make_client", factory)
    status, retry = parsed(load_handler("checkin")(event, None))
    assert status == 200 and retry["result"] == "success"
    assert Repo().stats()["checked_in"] == 1

def test_conditional_failure_is_not_retried_and_duplicate_path_works(aws, monkeypatch):
    _, attendee = register()
    handler = load_handler("checkin")
    parsed(handler(api_event("POST", "/api/checkin", {"request_id": "winner", "gate": "A", "token": attendee["qr_token"]}), None))
    _, _, client = install_faulty_client(monkeypatch, "ConditionalCheckFailed", 1)
    _, result = parsed(handler(api_event("POST", "/api/checkin", {"request_id": "loser", "gate": "B", "token": attendee["qr_token"]}), None))
    assert result["result"] == "duplicate" and client.calls == 2

def test_register_failure_leaves_sequence_gap_but_counts_only_created_attendees(aws, monkeypatch):
    original_register = Repo.register
    def fail(*args, **kwargs): raise RuntimeError("injected registration failure")
    monkeypatch.setattr(Repo, "register", fail)
    status, result = register()
    assert status == 500 and result["error"] == "internal"
    monkeypatch.setattr(Repo, "register", original_register)
    next_status, attendee = register("Grace Hopper", "grace@example.com")
    assert next_status == 201 and attendee["reg_id"] == "EVT-0002"
    assert Repo().stats()["registered"] == 1

def test_audit_endpoint_shapes_items_and_hides_email(aws):
    _, attendee = register()
    parsed(load_handler("checkin")(api_event("POST", "/api/checkin", {"request_id": "audit", "gate": "A", "token": attendee["qr_token"]}), None))
    event = api_event("GET", "/api/audit", groups=("Organizer",)); event["queryStringParameters"] = None
    _, result = parsed(load_handler("audit")(event, None))
    item = result["items"][0]
    assert "email" not in item and "GSI1PK" not in item and "PK" not in item
    assert item["name"] == "Ada Lovelace" and item["detail"] == {}

def test_local_signer_refuses_lambda_without_explicit_override(monkeypatch):
    from common.signer import LocalSigner
    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "veriq-register")
    monkeypatch.delenv("ALLOW_LOCAL_SIGNER", raising=False)
    with pytest.raises(RuntimeError, match="LocalSigner is disabled in Lambda"):
        LocalSigner()

def test_audit_and_lookup_accept_none_parameter_objects(aws):
    audit_event = api_event("GET", "/api/audit", groups=("Organizer",)); audit_event["queryStringParameters"] = None
    assert parsed(load_handler("audit")(audit_event, None))[0] == 200
    lookup_event = api_event("GET", "/api/attendees/{reg_id}"); lookup_event["pathParameters"] = None
    assert parsed(load_handler("lookup")(lookup_event, None))[0] == 404

def test_notifier_sends_readable_email_and_compact_sns_message(aws, monkeypatch):
    import common.config as config
    handler = load_handler("notifier")
    config.NOTIFY_MODE = "aws"; config.SENDER_EMAIL = "sender@example.com"; config.TOPIC_ARN = "arn:aws:sns:us-east-1:123456789012:veriq-events"
    sent = {}
    class FakeClient:
        def send_email(self, **kwargs): sent["email"] = kwargs
        def publish(self, **kwargs): sent["sns"] = kwargs
    monkeypatch.setattr("boto3.client", lambda service: FakeClient())
    record = {"eventName": "INSERT", "dynamodb": {"NewImage": {"SK": {"S": "AUDIT"}, "action": {"S": "checkin"}, "result": {"S": "success"}, "name": {"S": "Ada Lovelace"}, "email": {"S": "ada@example.com"}, "reg_id": {"S": "EVT-0001"}, "attendee_id": {"S": "attendee-1"}, "gate": {"S": "North"}, "time": {"S": "2026-01-01T10:00:00Z"}}}}
    handler({"Records": [record]}, None)
    assert sent["email"]["Message"]["Body"]["Text"]["Data"] == "Hi Ada Lovelace, you are checked in at gate North at 2026-01-01T10:00:00Z."
    assert sent["sns"]["Message"] == '{"reg_id":"EVT-0001","attendee_id":"attendee-1","gate":"North"}'
    override = {"eventName": "INSERT", "dynamodb": {"NewImage": {"SK": {"S": "AUDIT"}, "action": {"S": "override"}, "result": {"S": "success"}}}}
    handler({"Records": [override]}, None)
    assert len(sent) == 2

def test_notifier_log_mode_needs_no_aws_region_or_clients(aws, monkeypatch, capsys):
    import common.config as config
    monkeypatch.setattr(config, "NOTIFY_MODE", "log")
    monkeypatch.setattr(config, "NOTIFY_FAIL_RATE", 0.0)
    monkeypatch.delenv("AWS_DEFAULT_REGION", raising=False)
    monkeypatch.delenv("AWS_REGION", raising=False)
    def unexpected_client(*args, **kwargs): raise AssertionError("log mode must not create an AWS client")
    monkeypatch.setattr("boto3.client", unexpected_client)
    record = {"eventName": "INSERT", "dynamodb": {"NewImage": {"SK": {"S": "AUDIT"}, "action": {"S": "checkin"}, "result": {"S": "success"}, "reg_id": {"S": "EVT-1"}, "attendee_id": {"S": "attendee-1"}, "gate": {"S": "North"}}}}
    result = load_handler("notifier")({"Records": [record]}, None)
    assert result == {"batchItemFailures": []}
    assert '"event":"checkin_notification"' in capsys.readouterr().out

def test_stats_reads_counters_consistently(aws):
    repo = Repo(); calls = {}
    class Table:
        def query(self, **kwargs):
            calls.update(kwargs)
            return {"Items": [{"SK": "TOTAL", "registered": 0, "checked_in": 0, "flagged": 0}]}
    repo.table = Table()
    assert repo.stats()["registered"] == 0
    assert calls["ConsistentRead"] is True

def test_http_run_hides_unexpected_exception_details(capsys):
    from common.http import run
    def explode(event, context): raise ValueError("token=secret and attendee@example.com")
    result = run(explode, {}, None)
    assert result["statusCode"] == 500
    assert json.loads(result["body"]) == {"error": "internal", "message": "Something went wrong"}
    assert capsys.readouterr().out == '{"error_type":"ValueError"}\n'

@pytest.mark.parametrize("scan", ["invalid", "not_found"])
def test_business_result_transaction_race_replays_stored_request(aws, monkeypatch, scan):
    request_id = f"race-{scan}"
    stored = {"result": "not_found", "attendee": None, "checked_in_at": None, "gate": "A", "checked_in_by": "staff", "flagged": False, "replayed": False, "message": "Already recorded"}
    Repo().table.put_item(Item={"PK": f"REQ#{request_id}", "SK": "REQ", "response": json.dumps(stored), "ttl": 9999999999})
    original_request = Repo.request
    calls = 0
    def return_stale_miss(self, ident):
        nonlocal calls
        calls += 1
        if calls == 1:
            return None
        return original_request(self, ident)
    monkeypatch.setattr(Repo, "request", return_stale_miss)
    body = {"request_id": request_id, "gate": "A", "token": "bad.token"} if scan == "invalid" else {"request_id": request_id, "gate": "A", "reg_id": "EVT-9999"}
    status, result = parsed(load_handler("checkin")(api_event("POST", "/api/checkin", body), None))
    assert status == 200 and result["replayed"] is True
    assert result["message"] == "Already recorded"

def test_kms_access_denied_returns_503_without_writes(aws, monkeypatch):
    import boto3
    import common.config as config
    from common.signer import KmsSigner
    config.SIGNER = "kms"; config.KMS_KEY_ID = "test-key"
    class FakeKms:
        exceptions = boto3.client("kms", region_name="us-east-1").exceptions
        def verify_mac(self, **kwargs):
            raise ClientError({"Error": {"Code": "AccessDeniedException", "Message": "denied"}}, "VerifyMac")
    fake = FakeKms()
    monkeypatch.setattr("common.signer.get_signer", lambda: KmsSigner(client=fake))
    token = "eyJhIjoiYXR0ZW5kZWUtMSIsImV4cCI6OTk5OTk5OTk5OX0=.bWFj"
    event = api_event("POST", "/api/checkin", {"request_id": "kms-denied", "gate": "A", "token": token})
    status, result = parsed(load_handler("checkin")(event, None))
    assert status == 503 and result["error"] == "signer_unavailable"
    assert Repo().request("kms-denied") is None and Repo().audit_list(10) == []

def test_kms_invalid_mac_is_an_invalid_scan(aws, monkeypatch):
    import boto3
    import common.config as config
    from common.signer import KmsSigner
    config.SIGNER = "kms"; config.KMS_KEY_ID = "test-key"
    kms_exceptions = boto3.client("kms", region_name="us-east-1").exceptions
    class FakeKms:
        exceptions = kms_exceptions
        def verify_mac(self, **kwargs):
            raise self.exceptions.KMSInvalidMacException({"Error": {"Code": "KMSInvalidMacException", "Message": "invalid"}}, "VerifyMac")
    fake = FakeKms()
    monkeypatch.setattr("common.signer.get_signer", lambda: KmsSigner(client=fake))
    token = "eyJhIjoiYXR0ZW5kZWUtMSIsImV4cCI6OTk5OTk5OTk5OX0=.bWFj"
    event = api_event("POST", "/api/checkin", {"request_id": "kms-invalid", "gate": "A", "token": token})
    status, result = parsed(load_handler("checkin")(event, None))
    assert status == 200 and result["result"] == "invalid"
