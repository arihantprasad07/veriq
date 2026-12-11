"""Race two API requests against the same QR pass, locally or when deployed."""
from __future__ import annotations
import argparse
import concurrent.futures
import json
import urllib.request
import uuid

def request_json(url: str, payload: dict, bearer_token: str | None = None) -> dict:
    headers = {"content-type": "application/json"}
    if bearer_token:
        headers["authorization"] = f"Bearer {bearer_token}"
    request = urllib.request.Request(url, data=json.dumps(payload).encode(), headers=headers, method="POST")
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.loads(response.read())

def scan(url: str, token: str, bearer_token: str, request_id: str) -> str:
    data = json.dumps({"request_id": request_id, "gate": "concurrency-check", "token": token}).encode()
    request = urllib.request.Request(url.rstrip("/") + "/api/checkin", data=data, headers={"content-type": "application/json", "authorization": f"Bearer {bearer_token}"}, method="POST")
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.loads(response.read())["result"]

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", required=True, help="Local or deployed API base URL")
    parser.add_argument("--qr-token", required=True, help="Fresh attendee QR token")
    auth = parser.add_mutually_exclusive_group(required=True)
    auth.add_argument("--bearer-token", help="JWT/access token for a deployed API")
    auth.add_argument("--local-fake-auth", action="store_true", help="Log in to the local demo fake-auth endpoint")
    parser.add_argument("--username", default="scanner1")
    parser.add_argument("--password", default="scanner1-demo")
    args = parser.parse_args()
    bearer_token = args.bearer_token
    if args.local_fake_auth:
        login = request_json(args.base_url.rstrip("/") + "/local/login", {"username": args.username, "password": args.password})
        bearer_token = login["token"]
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: scan(args.base_url, args.qr_token, bearer_token, str(uuid.uuid4())), range(2)))
    print(json.dumps(results))
    if results.count("success") != 1 or results.count("duplicate") != 1:
        raise SystemExit("Expected one success and one duplicate")

if __name__ == "__main__":
    main()
