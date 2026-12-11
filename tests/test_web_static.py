"""Node-free checks for the vendored static frontend."""
from __future__ import annotations
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"

def test_static_frontend_files_and_runtime_config_exist_and_parse():
    for name in ("index.html", "app.js", "styles.css", "config.js"):
        assert (WEB / name).is_file()
    source = (WEB / "config.js").read_text(encoding="utf-8")
    match = re.search(r"JSON\.parse\('([^']+)'\)", source)
    assert match, "config.js must export its runtime values as a JSON string"
    config = json.loads(match.group(1))
    assert set(config) == {"mode", "region", "clientId", "apiBase"}
    assert config["mode"] in {"local", "cognito"}

def test_static_frontend_has_no_cdn_urls():
    for path in WEB.glob("*"):
        if path.suffix.lower() not in {".html", ".js", ".css"}: continue
        source = path.read_text(encoding="utf-8")
        assert not re.search(r"https?://[^\s\"']+", source), f"External URL found in {path.name}"
