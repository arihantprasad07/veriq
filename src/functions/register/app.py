"""Public attendee registration endpoint."""
from __future__ import annotations
import re
import uuid
from datetime import datetime, timezone
from typing import Any
import segno
from common import config
from common.http import HttpError, body, response, run
from common.repo import Repo, utc_now
from common.signer import make_token

def _handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    data = body(event)
    name, email = str(data.get("name", "")).strip(), str(data.get("email", "")).strip()
    if not 1 <= len(name) <= 120 or not 3 <= len(email) <= 254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise HttpError(400, "bad_request", "A valid name and email are required")
    repo = Repo(); sequence = repo.allocate_registration(); reg_id = f"EVT-{sequence:04d}"
    attendee_id = str(uuid.uuid4())
    item = {"PK": f"ATT#{attendee_id}", "SK": "PROFILE", "attendee_id": attendee_id, "reg_id": reg_id, "name": name, "email": email, "created_at": utc_now()}
    repo.register(item)
    token = make_token(attendee_id)
    qr = segno.make(token, error="M")
    import io
    stream = io.StringIO(); qr.save(stream, kind="svg", xmldecl=False)
    return response(201, {"reg_id": reg_id, "attendee_id": attendee_id, "qr_token": token, "qr_svg": stream.getvalue()})

def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    return run(_handler, event, context)
