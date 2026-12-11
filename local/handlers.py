from __future__ import annotations
import importlib.util
import itertools
from pathlib import Path
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
LAYER_PATH = str(ROOT / "src" / "layer" / "python")
if LAYER_PATH not in sys.path:
    sys.path.insert(0, LAYER_PATH)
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
