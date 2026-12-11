"""Organizer-only re-stamping of a previously checked-in attendee."""
from __future__ import annotations
from typing import Any
from botocore.exceptions import ClientError
from common.auth import require_group
from common.http import HttpError, body, response, run
from common.repo import Repo, utc_now

def _handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    actor = require_group(event, {"Organizer"}); data = body(event)
    reg_id, reason = str(data.get("reg_id", "")).strip(), str(data.get("reason", "")).strip()
    request_id, gate = str(data.get("request_id", "")).strip(), str(data.get("gate", "")).strip()
    if not reg_id or not 5 <= len(reason) <= 200 or not request_id or not gate:
        raise HttpError(400, "bad_request", "reg_id, gate, request_id and a 5-200 character reason are required")
    repo = Repo(); previous = repo.request(request_id)
    if previous: return response(200, {**previous["decoded_response"], "replayed": True})
    attendee = repo.attendee_by_reg(reg_id)
    if not attendee: raise HttpError(404, "not_found", "Attendee not found")
    if not attendee.get("checked_in_at"): raise HttpError(409, "conflict", "Attendee has not been checked in")
    try: result = repo.override(attendee, actor, gate, reason, request_id, utc_now())
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") != "TransactionCanceledException": raise
        previous = repo.request(request_id)
        if previous: return response(200, {**previous["decoded_response"], "replayed": True})
        raise HttpError(409, "conflict", "Attendee has not been checked in")
    return response(200, result)

def handler(event: dict[str, Any], context: Any) -> dict[str, Any]: return run(_handler, event, context)
