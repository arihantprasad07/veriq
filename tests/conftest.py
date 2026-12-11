"""Shared moto fixtures and unique handler importer."""
from __future__ import annotations
import importlib.util
import itertools
from pathlib import Path
import pytest
import boto3
from moto import mock_aws
from common.repo import create_table

ROOT = Path(__file__).resolve().parents[1]
_names = itertools.count()

def load_handler(name: str):
    path = ROOT / "src" / "functions" / name / "app.py"
    module_name = f"test_lambda_{name}_{next(_names)}"
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None: raise ImportError(str(path))
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module.handler

@pytest.fixture
def aws(monkeypatch):
    with mock_aws():
        monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
        monkeypatch.setenv("TABLE_NAME", "veriq-test-events")
        monkeypatch.setenv("SIGNER", "local")
        import common.config as config
        config.TABLE_NAME = "veriq-test-events"; config.SIGNER = "local"
        client = boto3.client("dynamodb", region_name="us-east-1")
        create_table(client, "veriq-test-events")
        yield client

def api_event(method: str, path: str, payload=None, groups=("Scanner",), username="staff"):
    import json
    return {"version": "2.0", "routeKey": f"{method} {path}", "rawPath": path, "headers": {}, "requestContext": {"authorizer": {"jwt": {"claims": {"sub": username, "username": username, "cognito:groups": list(groups)}}}}, "pathParameters": {}, "queryStringParameters": {}, "body": json.dumps(payload or {}), "isBase64Encoded": False}
