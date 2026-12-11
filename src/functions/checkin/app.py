"""Idempotent, atomic event check-in endpoint."""
from __future__ import annotations
import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any
from botocore.exceptions import ClientError
from common.auth import require_group
from common.http import HttpError, body, response, run
from common.metrics import bad_scan
from common.repo import Repo, utc_now
from common.signer import verify_token

def _scan_detail(data: dict[str, Any]) -> dict[str, Any]:
    detail: dict[str, Any] = {}
    if "scanned_at" in data:
        raw = data["scanned_at"]
        if not isinstance(raw, str):
            raise HttpError(400, "bad_request", "scanned_at must be an ISO UTC timestamp")
        try:
            scanned = datetime.fromisoformat(raw[:-1] + "+00:00" if raw.endswith("Z") else raw)
        except ValueError:
            raise HttpError(400, "bad_request", "scanned_at must be an ISO UTC timestamp")
        if scanned.tzinfo is None or scanned.utcoffset() != timedelta(0):
            raise HttpError(400, "bad_request", "scanned_at must be an ISO UTC timestamp")
        now = datetime.now(timezone.utc)
        if scanned > now + timedelta(minutes=5) or scanned < now - timedelta(hours=48):
            raise HttpError(400, "bad_request", "scanned_at must be within the last 48 hours and no more than 5 minutes ahead")
        detail["scanned_at"] = raw
    if "offline" in data:
        if not isinstance(data["offline"], bool):
            raise HttpError(400, "bad_request", "offline must be a boolean")
        detail["offline"] = data["offline"]
    return detail

def _record_business_result(repo: Repo, request_id: str, result: dict[str, Any], audit: dict[str, Any]) -> dict[str, Any] | None:
    try:
        repo.record_result(request_id, result, audit)
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") != "TransactionCanceledException":
            raise
        latest = repo.request(request_id)
        if latest:
            return response(200, {**latest["decoded_response"], "replayed": True})
        raise
    return None

def _handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    actor = require_group(event, {"Scanner", "Organizer"}); data = body(event)
    request_id, gate = str(data.get("request_id", "")).strip(), str(data.get("gate", "")).strip()
    scan_detail = _scan_detail(data)
    token, reg_id = data.get("token"), data.get("reg_id")
    if not request_id or len(request_id) > 128 or not gate or len(gate) > 100 or bool(token) == bool(reg_id):
        raise HttpError(400, "bad_request", "Provide request_id, gate, and exactly one of token or reg_id")
    repo = Repo(); old = repo.request(request_id)
    if old: return response(200, {**old["decoded_response"], "replayed": True})
    attendee = None
    if token:
        signed = verify_token(str(token))
        if signed is None:
            result = {"result": "invalid", "attendee": None, "checked_in_at": None, "gate": gate, "checked_in_by": actor, "flagged": False, "replayed": False, "message": "QR pass is invalid or expired"}
            replay = _record_business_result(repo, request_id, result, repo.audit("checkin", "invalid", actor, gate, request_id, detail=scan_detail))
            if replay: return replay
            bad_scan(gate); return response(200, result)
        attendee = repo.get(f"ATT#{signed['a']}", "PROFILE", True)
    else:
        attendee = repo.attendee_by_reg(str(reg_id).strip())
    if not attendee:
        result = {"result": "not_found", "attendee": None, "checked_in_at": None, "gate": gate, "checked_in_by": actor, "flagged": False, "replayed": False, "message": "Attendee not found"}
        replay = _record_business_result(repo, request_id, result, repo.audit("checkin", "not_found", actor, gate, request_id, detail=scan_detail))
        if replay: return replay
        bad_scan(gate); return response(200, result)
    try:
        result = repo.checkin(attendee, actor, gate, request_id, utc_now(), scan_detail)
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") != "TransactionCanceledException": raise
        latest = repo.request(request_id)
        if latest: return response(200, {**latest["decoded_response"], "replayed": True})
        current = repo.get(f"ATT#{attendee['attendee_id']}", "PROFILE", True) or attendee
        if current.get("checked_in_at"):
            try: result = repo.duplicate(current, actor, gate, request_id, scan_detail)
            except ClientError:
                latest = repo.request(request_id)
                if latest: return response(200, {**latest["decoded_response"], "replayed": True})
                raise
        else:
            raise
    if result["result"] == "duplicate": bad_scan(gate)
    return response(200, result)

def handler(event: dict[str, Any], context: Any) -> dict[str, Any]: return run(_handler, event, context)
