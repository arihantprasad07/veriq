"""Race two deployed API requests against the same QR pass.

Set API_URL to the deployed API base URL and QR_TOKEN to a fresh pass.
The script expects exactly one success and one duplicate result.
"""
from __future__ import annotations
import concurrent.futures
import json
import os
import urllib.error
import urllib.request
import uuid

def scan(url: str, token: str, request_id: str) -> str:
    data = json.dumps({"request_id": request_id, "gate": "concurrency-check", "token": token}).encode()
    request = urllib.request.Request(url.rstrip("/") + "/api/checkin", data=data, headers={"content-type": "application/json", "authorization": f"Bearer {os.environ['JWT']}"}, method="POST")
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.loads(response.read())["result"]

def main() -> None:
    url, token = os.environ["API_URL"], os.environ["QR_TOKEN"]
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: scan(url, token, str(uuid.uuid4())), range(2)))
    print(json.dumps(results))
    if results.count("success") != 1 or results.count("duplicate") != 1:
        raise SystemExit("Expected one success and one duplicate")

if __name__ == "__main__":
    main()
