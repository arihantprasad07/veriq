"""Environment-backed application settings."""
from __future__ import annotations
import os

def setting(name: str, default: str = "") -> str:
    return os.getenv(name, default)

def integer(name: str, default: int) -> int:
    try:
        return int(setting(name, str(default)))
    except ValueError:
        return default

def number(name: str, default: float = 0.0) -> float:
    try:
        return float(setting(name, str(default)))
    except ValueError:
        return default

TABLE_NAME = setting("TABLE_NAME", "event-checkin")
SIGNER = setting("SIGNER", "local")
KMS_KEY_ID = setting("KMS_KEY_ID")
LOCAL_QR_SECRET = setting("LOCAL_QR_SECRET", "development-only-change-me")
QR_TTL_HOURS = integer("QR_TTL_HOURS", 72)
NOTIFY_MODE = setting("NOTIFY_MODE", "log")
SENDER_EMAIL = setting("SENDER_EMAIL")
TOPIC_ARN = setting("TOPIC_ARN")
NOTIFY_FAIL_RATE = number("NOTIFY_FAIL_RATE", 0.0)
