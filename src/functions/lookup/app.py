"""Attendee lookup for event staff."""
from __future__ import annotations
from typing import Any
from common.auth import require_group
from common.http import HttpError, response, run
from common.repo import Repo

def _handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    require_group(event, {"Scanner", "Organizer"})
    reg_id = str((event.get("pathParameters") or {}).get("reg_id", ""))
    attendee = Repo().attendee_by_reg(reg_id)
    if not attendee: raise HttpError(404, "not_found", "Attendee not found")
    return response(200, {"attendee_id": attendee["attendee_id"], "reg_id": attendee["reg_id"], "name": attendee["name"], "checked_in": bool(attendee.get("checked_in_at")), "checked_in_at": attendee.get("checked_in_at"), "gate": attendee.get("gate")})

def handler(event: dict[str, Any], context: Any) -> dict[str, Any]: return run(_handler, event, context)
