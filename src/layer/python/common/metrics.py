"""CloudWatch Embedded Metric Format logging."""
from __future__ import annotations
import json
import time
from typing import Any

def bad_scan(gate: str | None = None) -> None:
    dimensions: list[list[str]] = [[]]
    value: dict[str, Any] = {"_aws": {"Timestamp": int(time.time() * 1000), "CloudWatchMetrics": [{"Namespace": "EventCheckIn", "Dimensions": dimensions, "Metrics": [{"Name": "BadScans", "Unit": "Count"}]}]}, "BadScans": 1}
    if gate:
        dimensions.append(["Gate"])
        value["Gate"] = gate
    print(json.dumps(value, separators=(",", ":")))
