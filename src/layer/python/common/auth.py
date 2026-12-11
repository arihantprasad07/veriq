"""JWT claim and group helpers."""
from __future__ import annotations
import json
from typing import Any, Iterable
from common.http import HttpError

def claims(event: dict[str, Any]) -> dict[str, Any] | None:
    try:
        value = event["requestContext"]["authorizer"]["jwt"]["claims"]
        return value if isinstance(value, dict) else None
    except (KeyError, TypeError):
        return None

def groups(value: Any) -> set[str]:
    if isinstance(value, list):
        return {str(item) for item in value}
    if isinstance(value, str):
        text = value.strip()
        if text.startswith("["):
            try:
                parsed = json.loads(text)
                if isinstance(parsed, list):
                    return {str(item) for item in parsed}
            except json.JSONDecodeError:
                text = text.strip("[]")
        return set(text.replace(",", " ").split())
    return set()

def require_group(event: dict[str, Any], allowed: Iterable[str]) -> str:
    value = claims(event)
    if value is None:
        raise HttpError(401, "unauthorized", "Authentication is required")
    if not groups(value.get("cognito:groups")).intersection(allowed):
        raise HttpError(403, "forbidden", "You do not have permission")
    return str(value.get("username") or value.get("cognito:username") or value.get("sub") or "")
