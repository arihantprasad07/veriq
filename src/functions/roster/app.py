"""Paginated attendee roster for authenticated scanner caching."""
from __future__ import annotations
from typing import Any
from common.auth import require_group
from common.http import HttpError, response, run
from common.repo import Repo

def _handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    require_group(event, {"Scanner", "Organizer"})
    query = event.get("queryStringParameters") or {}
    try:
        limit = int(query.get("limit", "500"))
    except (TypeError, ValueError):
        raise HttpError(400, "bad_request", "limit must be an integer")
    if not 1 <= limit <= 500:
        raise HttpError(400, "bad_request", "limit must be between 1 and 500")
    items, next_token = Repo().roster(limit, query.get("next"))
    return response(200, {"items": items, "next": next_token})

def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    return run(_handler, event, context)
