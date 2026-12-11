"""Seed sample attendees into the running local demo store."""
from __future__ import annotations
import argparse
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

def main() -> None:
    parser = argparse.ArgumentParser(description="Start the local demo with seeded attendees")
    parser.add_argument("--count", type=int, default=25)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--https", action="store_true")
    args = parser.parse_args()
    from local.server import main as server_main
    server_main(["--port", str(args.port), "--seed", str(args.count)] + (["--https"] if args.https else []))

if __name__ == "__main__":
    main()
