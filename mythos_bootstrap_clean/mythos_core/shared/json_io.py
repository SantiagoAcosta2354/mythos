from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

from mythos_core.shared.logging import record_event


def read_json(path: Path, default: Any, on_error: Callable[[str], None] | None = None) -> Any:
    if not path.exists():
        return default
    try:
        text = path.read_text(encoding="utf-8").strip()
    except OSError as exc:
        record_event("data", "Could not read JSON", path=str(path), error=str(exc))
        if on_error:
            on_error(f"Could not read {path}: {exc}")
        return default
    if not text:
        return default
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        record_event("data", "Skipping invalid JSON", path=str(path), error=str(exc))
        if on_error:
            on_error(f"Skipping invalid JSON in {path}: {exc}")
        return default


def iter_jsonl(path: Path, on_error: Callable[[str], None] | None = None) -> Iterable[dict[str, Any]]:
    if not path.exists():
        return
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        record_event("data", "Could not read JSONL", path=str(path), error=str(exc))
        if on_error:
            on_error(f"Could not read {path}: {exc}")
        return

    for line_number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            record_event("data", "Skipping invalid JSONL row", path=str(path), line=line_number, error=str(exc))
            if on_error:
                on_error(f"Skipping invalid JSONL row {path}:{line_number}: {exc}")
            continue
        if isinstance(row, dict):
            yield row
        elif on_error:
            record_event("data", "Skipping non-object JSONL row", path=str(path), line=line_number)
            on_error(f"Skipping non-object JSONL row {path}:{line_number}")
