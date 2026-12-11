"""All DynamoDB table operations for the application."""
from __future__ import annotations
import base64
import json
import random
import time
import uuid
from datetime import datetime, timezone
from typing import Any
import boto3
from botocore.exceptions import ClientError
from boto3.dynamodb.conditions import Key
from common import config
from common.http import HttpError

def make_client() -> Any:
    """Create the low-level DynamoDB client (replaceable in tests)."""
    return boto3.client("dynamodb")

def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")

class Repo:
    def __init__(self, table_name: str | None = None, resource: Any = None, client: Any = None) -> None:
        self.resource = resource or boto3.resource("dynamodb")
        self.client = client if client is not None else make_client()
        self.table = self.resource.Table(table_name or config.TABLE_NAME)
        self.name = table_name or config.TABLE_NAME

    def get(self, pk: str, sk: str, consistent: bool = False) -> dict[str, Any] | None:
        return self.table.get_item(Key={"PK": pk, "SK": sk}, ConsistentRead=consistent).get("Item")

    def allocate_registration(self) -> int:
        result = self.table.update_item(Key={"PK": "STATS", "SK": "SEQ"}, UpdateExpression="ADD seq :one", ExpressionAttributeValues={":one": 1}, ReturnValues="UPDATED_NEW")
        return int(result["Attributes"]["seq"])

    def _transact(self, items: list[dict[str, Any]]) -> None:
        retryable = {"TransactionConflict", "ThrottlingError", "ProvisionedThroughputExceeded"}
        for attempt in range(6):
            try:
                self.client.transact_write_items(TransactItems=items)
                return
            except ClientError as exc:
                if exc.response.get("Error", {}).get("Code") != "TransactionCanceledException":
                    raise
                reasons = exc.response.get("CancellationReasons", [])
                codes = [reason.get("Code", "None") for reason in reasons if reason.get("Code", "None") != "None"]
                if not codes or not all(code in retryable for code in codes):
                    raise
                if attempt == 5:
                    raise HttpError(503, "busy", "Please retry") from exc
                time.sleep(random.uniform(0, min(0.4, 0.025 * 2**attempt)))

    def register(self, item: dict[str, Any], request_id: str | None = None) -> None:
        reg = {"PK": f"REG#{item['reg_id']}", "SK": "REG", "attendee_id": item["attendee_id"]}
        self._transact([
            {"Put": {"TableName": self.name, "Item": {k: {"S": str(v)} for k, v in item.items()}, "ConditionExpression": "attribute_not_exists(PK)"}},
            {"Put": {"TableName": self.name, "Item": {k: {"S": str(v)} for k, v in reg.items()}, "ConditionExpression": "attribute_not_exists(PK)"}},
            {"Update": {"TableName": self.name, "Key": {"PK": {"S": "STATS"}, "SK": {"S": "TOTAL"}}, "UpdateExpression": "ADD registered :one", "ExpressionAttributeValues": {":one": {"N": "1"}}}},
        ])

    def attendee_by_reg(self, reg_id: str) -> dict[str, Any] | None:
        index = self.get(f"REG#{reg_id}", "REG", True)
        return self.get(f"ATT#{index['attendee_id']}", "PROFILE", True) if index else None

    def roster(self, limit: int, next_token: str | None = None) -> tuple[list[dict[str, Any]], str | None]:
        params: dict[str, Any] = {
            "IndexName": "GSI2",
            "KeyConditionExpression": Key("GSI2PK").eq("ATT"),
            "Limit": limit,
        }
        if next_token:
            try:
                padded = next_token + "=" * (-len(next_token) % 4)
                start_key = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")))
                if not isinstance(start_key, dict): raise ValueError
                params["ExclusiveStartKey"] = start_key
            except (ValueError, TypeError, json.JSONDecodeError):
                raise HttpError(400, "bad_request", "next must be a valid roster cursor")
        result = self.table.query(**params)
        items = [{"attendee_id": item["attendee_id"], "reg_id": item["reg_id"], "name": item["name"], "checked_in": bool(item.get("checked_in_at"))} for item in result.get("Items", [])]
        last_key = result.get("LastEvaluatedKey")
        encoded = base64.urlsafe_b64encode(json.dumps(last_key, separators=(",", ":")).encode("utf-8")).rstrip(b"=").decode("ascii") if last_key else None
        return items, encoded

    def audit(self, action: str, result: str, actor: str, gate: str, request_id: str, attendee: dict[str, Any] | None = None, detail: dict[str, Any] | None = None) -> dict[str, Any]:
        ts, ident = utc_now(), str(uuid.uuid4())
        item = {"PK": f"AUDIT#{ts}#{ident}", "SK": "AUDIT", "GSI1PK": "AUDIT", "GSI1SK": f"{ts}#{ident}", "action": action, "result": result, "actor": actor, "gate": gate, "request_id": request_id, "attendee_id": (attendee or {}).get("attendee_id", ""), "reg_id": (attendee or {}).get("reg_id", ""), "name": (attendee or {}).get("name", ""), "email": (attendee or {}).get("email", ""), "detail": json.dumps(detail or {}, separators=(",", ":"))}
        return item

    def record_result(self, request_id: str, response: dict[str, Any], audit: dict[str, Any]) -> None:
        self._transact([
            {"Put": {"TableName": self.name, "Item": {"PK": {"S": f"REQ#{request_id}"}, "SK": {"S": "REQ"}, "response": {"S": json.dumps(response)}, "ttl": {"N": str(int(datetime.now(timezone.utc).timestamp()) + 7 * 86400)}}, "ConditionExpression": "attribute_not_exists(PK)"}},
            {"Put": {"TableName": self.name, "Item": {k: {"S": str(v)} for k, v in audit.items()}, "ConditionExpression": "attribute_not_exists(PK)"}},
        ])

    def request(self, request_id: str) -> dict[str, Any] | None:
        item = self.get(f"REQ#{request_id}", "REQ", True)
        if item:
            item["decoded_response"] = json.loads(item["response"])
        return item

    def checkin(self, attendee: dict[str, Any], actor: str, gate: str, request_id: str, now: str, detail: dict[str, Any] | None = None) -> dict[str, Any]:
        audit = self.audit("checkin", "success", actor, gate, request_id, attendee, detail)
        audit["time"] = now
        response = {"result": "success", "attendee": {"name": attendee["name"], "reg_id": attendee["reg_id"]}, "checked_in_at": now, "gate": gate, "checked_in_by": actor, "flagged": False, "replayed": False, "message": "Check-in successful"}
        self._transact([
            {"Update": {"TableName": self.name, "Key": {"PK": {"S": f"ATT#{attendee['attendee_id']}"}, "SK": {"S": "PROFILE"}}, "UpdateExpression": "SET checked_in_at=:now, checked_in_by=:actor, gate=:gate", "ConditionExpression": "attribute_not_exists(checked_in_at)", "ExpressionAttributeValues": {":now": {"S": now}, ":actor": {"S": actor}, ":gate": {"S": gate}}}},
            {"Update": {"TableName": self.name, "Key": {"PK": {"S": "STATS"}, "SK": {"S": "TOTAL"}}, "UpdateExpression": "ADD checked_in :one", "ExpressionAttributeValues": {":one": {"N": "1"}}}},
            {"Update": {"TableName": self.name, "Key": {"PK": {"S": "STATS"}, "SK": {"S": f"GATE#{gate}"}}, "UpdateExpression": "ADD checked_in :one", "ExpressionAttributeValues": {":one": {"N": "1"}}}},
            {"Put": {"TableName": self.name, "Item": {"PK": {"S": f"REQ#{request_id}"}, "SK": {"S": "REQ"}, "response": {"S": json.dumps(response)}, "ttl": {"N": str(int(datetime.now(timezone.utc).timestamp()) + 7 * 86400)}}, "ConditionExpression": "attribute_not_exists(PK)"}},
            {"Put": {"TableName": self.name, "Item": {k: {"S": str(v)} for k, v in audit.items()}, "ConditionExpression": "attribute_not_exists(PK)"}},
        ])
        return response

    def duplicate(self, attendee: dict[str, Any], actor: str, gate: str, request_id: str, detail: dict[str, Any] | None = None) -> dict[str, Any]:
        original_gate = str(attendee.get("gate", ""))
        audit_detail = {**(detail or {}), "original_gate": original_gate}
        audit = self.audit("checkin", "duplicate", actor, gate, request_id, attendee, audit_detail)
        response = {"result": "duplicate", "attendee": {"name": attendee["name"], "reg_id": attendee["reg_id"]}, "checked_in_at": attendee.get("checked_in_at"), "gate": original_gate, "checked_in_by": attendee.get("checked_in_by"), "flagged": True, "replayed": False, "message": "This attendee was already checked in"}
        self._transact([
            {"Update": {"TableName": self.name, "Key": {"PK": {"S": "STATS"}, "SK": {"S": "TOTAL"}}, "UpdateExpression": "ADD flagged :one", "ExpressionAttributeValues": {":one": {"N": "1"}}}},
            {"Put": {"TableName": self.name, "Item": {"PK": {"S": f"REQ#{request_id}"}, "SK": {"S": "REQ"}, "response": {"S": json.dumps(response)}, "ttl": {"N": str(int(datetime.now(timezone.utc).timestamp()) + 7 * 86400)}}, "ConditionExpression": "attribute_not_exists(PK)"}},
            {"Put": {"TableName": self.name, "Item": {k: {"S": str(v)} for k, v in audit.items()}, "ConditionExpression": "attribute_not_exists(PK)"}},
        ])
        return response

    def override(self, attendee: dict[str, Any], actor: str, gate: str, reason: str, request_id: str, now: str) -> dict[str, Any]:
        detail = {"previous_checked_in_at": attendee.get("checked_in_at"), "previous_checked_in_by": attendee.get("checked_in_by"), "previous_gate": attendee.get("gate"), "reason": reason, "actor": actor}
        audit = self.audit("override", "success", actor, gate, request_id, attendee, detail)
        audit["time"] = now
        result = {"result": "success", "attendee": {"name": attendee["name"], "reg_id": attendee["reg_id"]}, "checked_in_at": now, "gate": gate, "checked_in_by": actor, "flagged": False, "replayed": False, "message": "Check-in overridden"}
        self._transact([
            {"Update": {"TableName": self.name, "Key": {"PK": {"S": f"ATT#{attendee['attendee_id']}"}, "SK": {"S": "PROFILE"}}, "UpdateExpression": "SET checked_in_at=:now, checked_in_by=:actor, gate=:gate, overridden=:yes", "ConditionExpression": "attribute_exists(checked_in_at)", "ExpressionAttributeValues": {":now": {"S": now}, ":actor": {"S": actor}, ":gate": {"S": gate}, ":yes": {"BOOL": True}}}},
            {"Put": {"TableName": self.name, "Item": {"PK": {"S": f"REQ#{request_id}"}, "SK": {"S": "REQ"}, "response": {"S": json.dumps(result)}, "ttl": {"N": str(int(datetime.now(timezone.utc).timestamp()) + 7 * 86400)}}, "ConditionExpression": "attribute_not_exists(PK)"}},
            {"Put": {"TableName": self.name, "Item": {k: {"S": str(v)} for k, v in audit.items()}, "ConditionExpression": "attribute_not_exists(PK)"}},
        ])
        return result

    def stats(self) -> dict[str, Any]:
        result = self.table.query(KeyConditionExpression=Key("PK").eq("STATS"), ConsistentRead=True)
        total = next((x for x in result.get("Items", []) if x["SK"] == "TOTAL"), {})
        gates = {x["SK"][5:]: int(x.get("checked_in", 0)) for x in result.get("Items", []) if x["SK"].startswith("GATE#")}
        registered, checked = int(total.get("registered", 0)), int(total.get("checked_in", 0))
        return {"registered": registered, "checked_in": checked, "remaining": registered - checked, "by_gate": gates, "flagged": int(total.get("flagged", 0))}

    def audit_list(self, limit: int) -> list[dict[str, Any]]:
        return self.table.query(IndexName="GSI1", KeyConditionExpression=Key("GSI1PK").eq("AUDIT"), ScanIndexForward=False, Limit=limit).get("Items", [])

def create_table(client: Any, name: str) -> None:
    client.create_table(TableName=name, KeySchema=[{"AttributeName": "PK", "KeyType": "HASH"}, {"AttributeName": "SK", "KeyType": "RANGE"}], AttributeDefinitions=[{"AttributeName": "PK", "AttributeType": "S"}, {"AttributeName": "SK", "AttributeType": "S"}, {"AttributeName": "GSI1PK", "AttributeType": "S"}, {"AttributeName": "GSI1SK", "AttributeType": "S"}, {"AttributeName": "GSI2PK", "AttributeType": "S"}, {"AttributeName": "GSI2SK", "AttributeType": "S"}], GlobalSecondaryIndexes=[{"IndexName": "GSI1", "KeySchema": [{"AttributeName": "GSI1PK", "KeyType": "HASH"}, {"AttributeName": "GSI1SK", "KeyType": "RANGE"}], "Projection": {"ProjectionType": "ALL"}}, {"IndexName": "GSI2", "KeySchema": [{"AttributeName": "GSI2PK", "KeyType": "HASH"}, {"AttributeName": "GSI2SK", "KeyType": "RANGE"}], "Projection": {"ProjectionType": "INCLUDE", "NonKeyAttributes": ["attendee_id", "reg_id", "name", "checked_in_at"]}}], BillingMode="PAY_PER_REQUEST")
    resource = boto3.resource("dynamodb", region_name=client.meta.region_name)
    resource.Table(name).put_item(Item={"PK": "STATS", "SK": "TOTAL", "registered": 0, "checked_in": 0, "flagged": 0})
    resource.Table(name).put_item(Item={"PK": "STATS", "SK": "SEQ", "seq": 0})
