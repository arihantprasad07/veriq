"""DynamoDB Streams success notification handler."""
from __future__ import annotations
import json
import random
from typing import Any
import boto3
from common import config

def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    if random.random() < max(0.0, min(1.0, config.NOTIFY_FAIL_RATE)):
        raise RuntimeError("Simulated notification failure")
    ses = boto3.client("ses"); sns = boto3.client("sns")
    for record in event.get("Records", []):
        if record.get("eventName") != "INSERT": continue
        image = record.get("dynamodb", {}).get("NewImage", {})
        if image.get("SK", {}).get("S") != "AUDIT" or image.get("result", {}).get("S") != "success": continue
        detail = image.get("detail", {}).get("S", "{}")
        try: details = json.loads(detail)
        except json.JSONDecodeError: details = {}
        attendee = {key: image.get(key, {}).get("S", "") for key in ("attendee_id", "reg_id")}
        email = image.get("email", {}).get("S", "")
        message = json.dumps({"reg_id": attendee["reg_id"], "attendee_id": attendee["attendee_id"], "gate": image.get("gate", {}).get("S", "")})
        if config.NOTIFY_MODE == "aws":
            if email: ses.send_email(Source=config.SENDER_EMAIL, Destination={"ToAddresses": [email]}, Message={"Subject": {"Data": "Event check-in complete"}, "Body": {"Text": {"Data": message}}})
            if config.TOPIC_ARN: sns.publish(TopicArn=config.TOPIC_ARN, Message=message)
        else: print(json.dumps({"event": "checkin_notification", "message": message}, separators=(",", ":")))
    return {"batchItemFailures": []}
