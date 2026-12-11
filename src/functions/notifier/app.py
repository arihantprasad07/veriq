"""DynamoDB Streams success notification handler."""
from __future__ import annotations
import json
import random
from typing import Any
import boto3
from common import config

def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    records = [
        record for record in event.get("Records", [])
        if record.get("eventName") == "INSERT"
        and record.get("dynamodb", {}).get("NewImage", {}).get("SK", {}).get("S") == "AUDIT"
        and record.get("dynamodb", {}).get("NewImage", {}).get("action", {}).get("S") == "checkin"
        and record.get("dynamodb", {}).get("NewImage", {}).get("result", {}).get("S") == "success"
    ]
    if not records:
        return {"batchItemFailures": []}
    ses = None
    sns = None
    failed: list[dict[str, str]] = []
    for record in records:
        try:
            if random.random() < max(0.0, min(1.0, config.NOTIFY_FAIL_RATE)):
                raise RuntimeError("Simulated notification failure")
            image = record.get("dynamodb", {}).get("NewImage", {})
            attendee = {key: image.get(key, {}).get("S", "") for key in ("attendee_id", "reg_id")}
            name = image.get("name", {}).get("S", "Attendee")
            gate = image.get("gate", {}).get("S", "")
            checked_in_at = image.get("time", {}).get("S", "")
            email = image.get("email", {}).get("S", "")
            message = json.dumps({"reg_id": attendee["reg_id"], "attendee_id": attendee["attendee_id"], "gate": gate}, separators=(",", ":"))
            if config.NOTIFY_MODE == "aws":
                if email:
                    if ses is None: ses = boto3.client("ses")
                    ses.send_email(Source=config.SENDER_EMAIL, Destination={"ToAddresses": [email]}, Message={"Subject": {"Data": "Event check-in complete"}, "Body": {"Text": {"Data": f"Hi {name}, you are checked in at gate {gate} at {checked_in_at}."}}})
                if config.TOPIC_ARN:
                    if sns is None: sns = boto3.client("sns")
                    sns.publish(TopicArn=config.TOPIC_ARN, Message=message)
            else: print(json.dumps({"event": "checkin_notification", "message": message}, separators=(",", ":")))
        except Exception:
            failed.append({"itemIdentifier": record.get("eventID", "")})
    return {"batchItemFailures": failed}
