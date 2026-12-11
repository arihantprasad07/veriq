"""Organizer live attendance counts."""
from __future__ import annotations
from typing import Any
from common.auth import require_group
from common.http import response, run
from common.repo import Repo

def _handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    require_group(event, {"Organizer"}); return response(200, Repo().stats())

def handler(event: dict[str, Any], context: Any) -> dict[str, Any]: return run(_handler, event, context)
