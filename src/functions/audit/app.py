"""Organizer audit log query."""
from __future__ import annotations
from typing import Any
from common.auth import require_group
from common.http import HttpError, response, run
from common.repo import Repo

def _handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    require_group(event, {"Organizer"})
    try: limit = int(event.get("queryStringParameters", {}).get("limit", "20"))
    except (TypeError, ValueError): raise HttpError(400, "bad_request", "limit must be an integer")
    if not 1 <= limit <= 100: raise HttpError(400, "bad_request", "limit must be between 1 and 100")
    return response(200, {"items": Repo().audit_list(limit)})

def handler(event: dict[str, Any], context: Any) -> dict[str, Any]: return run(_handler, event, context)
