from __future__ import annotations
import json
from typing import Any
from local.handlers import load_handler

def seed_attendees(register_handler: Any, count: int) -> list[dict[str, str]]:
    rows = []
    for number in range(1, count + 1):
        event = {"body": json.dumps({"name": f"Demo Attendee {number:03d}", "email": f"demo{number:03d}@example.test"})}
        result = register_handler(event, None)
        if result["statusCode"] != 201:
            raise RuntimeError("Unable to create a demo attendee")
        body = json.loads(result["body"])
        rows.append({"reg_id": body["reg_id"], "token": body["qr_token"]})
    return rows

