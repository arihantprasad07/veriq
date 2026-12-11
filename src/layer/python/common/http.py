"""API Gateway HTTP response helpers."""
from __future__ import annotations
import base64
import json
from typing import Any

class HttpError(Exception):
    def __init__(self, status: int, error: str, message: str) -> None:
        super().__init__(message); self.status = status; self.error = error; self.message = message

def response(status: int, body: dict[str, Any]) -> dict[str, Any]:
    return {"statusCode": status, "headers": {"content-type": "application/json", "cache-control": "no-store"}, "body": json.dumps(body, separators=(",", ":"))}

def body(event: dict[str, Any]) -> dict[str, Any]:
    try:
        raw = event.get("body") or "{}"
        if event.get("isBase64Encoded"):
            raw = base64.b64decode(raw).decode()
        value = json.loads(raw)
        if not isinstance(value, dict):
            raise ValueError
        return value
    except (ValueError, TypeError, json.JSONDecodeError):
        raise HttpError(400, "bad_request", "Body must be a JSON object")

def handle_error(error: HttpError) -> dict[str, Any]:
    return response(error.status, {"error": error.error, "message": error.message})

def run(handler: Any, event: dict[str, Any], context: Any) -> dict[str, Any]:
    try:
        return handler(event, context)
    except HttpError as exc:
        return handle_error(exc)
    except Exception as exc:
        print(json.dumps({"error_type": type(exc).__name__}, separators=(",", ":")))
        return response(500, {"error": "internal", "message": "Something went wrong"})
