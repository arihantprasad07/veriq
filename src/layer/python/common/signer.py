"""QR token signing and verification."""
from __future__ import annotations
import base64
import hashlib
import hmac
import json
import os
import time
from typing import Any
import boto3
from botocore.exceptions import BotoCoreError, ClientError
from common import config
from common.http import HttpError

def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")

def _unb64(data: str) -> bytes:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))

class LocalSigner:
    def __init__(self, secret: str | bytes | None = None) -> None:
        if os.getenv("AWS_LAMBDA_FUNCTION_NAME") and os.getenv("ALLOW_LOCAL_SIGNER") != "1":
            raise RuntimeError("LocalSigner is disabled in Lambda; configure KMS signing or explicitly set ALLOW_LOCAL_SIGNER=1")
        selected_secret = config.LOCAL_QR_SECRET if secret is None else secret
        self.secret = selected_secret.encode("utf-8") if isinstance(selected_secret, str) else selected_secret
    def sign(self, payload_bytes: bytes) -> bytes:
        return hmac.new(self.secret, payload_bytes, hashlib.sha256).digest()
    def verify(self, payload_bytes: bytes, mac: bytes) -> bool:
        return hmac.compare_digest(self.sign(payload_bytes), mac)

class KmsSigner:
    def __init__(self, key_id: str | None = None, client: Any = None) -> None:
        self.key_id = key_id or config.KMS_KEY_ID
        self.client = client or boto3.client("kms")
    def sign(self, payload_bytes: bytes) -> bytes:
        return self.client.generate_mac(KeyId=self.key_id, Message=payload_bytes, MacAlgorithm="HMAC_SHA_256")["Mac"]
    def verify(self, payload_bytes: bytes, mac: bytes) -> bool:
        try:
            return bool(self.client.verify_mac(KeyId=self.key_id, Message=payload_bytes, Mac=mac, MacAlgorithm="HMAC_SHA_256")["MacValid"])
        except self.client.exceptions.KMSInvalidMacException:
            return False
        except ValueError:
            return False
        except (ClientError, BotoCoreError) as exc:
            raise HttpError(503, "signer_unavailable", "Signature service unavailable; retry or use the registration ID") from exc

def get_signer() -> LocalSigner | KmsSigner:
    return KmsSigner() if config.SIGNER == "kms" else LocalSigner()

def make_token(attendee_id: str, expires_at: int | None = None, signer: Any = None) -> str:
    payload = json.dumps({"a": attendee_id, "exp": expires_at or int(time.time()) + config.QR_TTL_HOURS * 3600}, separators=(",", ":")).encode()
    signer = signer or get_signer()
    return f"{_b64(payload)}.{_b64(signer.sign(payload))}"

def verify_token(token: str, signer: Any = None, now: int | None = None) -> dict[str, Any] | None:
    try:
        payload_part, mac_part = token.split(".")
        payload = _unb64(payload_part)
        mac = _unb64(mac_part)
        signer = signer or get_signer()
        if not signer.verify(payload, mac):
            return None
        value = json.loads(payload)
        if not isinstance(value.get("a"), str) or int(value["exp"]) <= (now or int(time.time())):
            return None
        return value
    except (ValueError, TypeError, KeyError, json.JSONDecodeError):
        return None
