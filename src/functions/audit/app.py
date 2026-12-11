"""Organizer audit log query."""
from __future__ import annotations
import json
from typing import Any
from common.auth import require_group
from common.http import HttpError, response, run
from common.repo import Repo

def _handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    require_group(event, {"Organizer"})
    try: limit = int((event.get("queryStringParameters") or {}).get("limit", "20"))
    except (TypeError, ValueError): raise HttpError(400, "bad_request", "limit must be an integer")
    if not 1 <= limit <= 100: raise HttpError(400, "bad_request", "limit must be between 1 and 100")
    items = []
    for item in Repo().audit_list(limit):
        try:
            detail = json.loads(item.get("detail", "{}"))
        except (TypeError, json.JSONDecodeError):
            detail = {}
        items.append({"ts": item.get("PK", "").split("#", 2)[1] if item.get("PK", "").count("#") >= 2 else "", "action": item.get("action", ""), "result": item.get("result", ""), "gate": item.get("gate", ""), "actor": item.get("actor", ""), "reg_id": item.get("reg_id", ""), "name": item.get("name", ""), "request_id": item.get("request_id", ""), "detail": detail if isinstance(detail, dict) else {}})
    return response(200, {"items": items})

def handler(event: dict[str, Any], context: Any) -> dict[str, Any]: return run(_handler, event, context)
