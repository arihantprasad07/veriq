"""Load Lambda handlers from their individual app.py files."""
from __future__ import annotations
import importlib.util
import itertools
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
_sequence = itertools.count()

def load_handler(name: str) -> Any:
    path = ROOT / "src" / "functions" / name / "app.py"
    module_name = f"veriq_local_{name}_{next(_sequence)}"
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Unable to load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.handler
