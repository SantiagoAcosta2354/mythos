from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path
from dataclasses import dataclass, field
from typing import Any


@dataclass
class MythosEvent:
    component: str
    message: str
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "component": self.component,
            "message": self.message,
            "details": self.details,
        }


_EVENTS: list[MythosEvent] = []


def get_logger(name: str) -> logging.Logger:
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger
    logger.setLevel(logging.INFO)
    if os.environ.get("MYTHOS_LOG_STDERR") == "1":
        handler: logging.Handler = logging.StreamHandler()
    else:
        handler = logging.NullHandler()
    formatter = logging.Formatter("[%(asctime)s] %(levelname)s %(name)s: %(message)s")
    handler.setFormatter(formatter)
    logger.addHandler(handler)
    logger.propagate = False
    return logger


def record_event(component: str, message: str, **details: Any) -> None:
    _EVENTS.append(MythosEvent(component=component, message=message, details=details))
    get_logger(f"mythos.{component}").info("%s %s", message, details)


def recent_events(component: str | None = None) -> list[MythosEvent]:
    if component is None:
        return list(_EVENTS)
    return [event for event in _EVENTS if event.component == component]


def clear_events() -> None:
    _EVENTS.clear()


def _cleanup_debug_runs(directory: Path, keep: int = 0, max_age_seconds: float = 0.0, max_total_bytes: int = 0) -> int:
    if not directory.exists():
        return 0
    files = sorted(directory.glob("*.json"), key=lambda item: item.stat().st_mtime, reverse=True)
    removed = 0
    protected = set(files[:keep]) if keep > 0 else set()
    now = time.time()

    for path in list(files):
        if path in protected:
            continue
        age = now - path.stat().st_mtime
        if max_age_seconds > 0 and age > max_age_seconds:
            path.unlink()
            removed += 1
            files.remove(path)

    if keep > 0:
        for path in files[keep:]:
            if path.exists():
                path.unlink()
                removed += 1
        files = [path for path in files[:keep] if path.exists()]

    if max_total_bytes > 0:
        total = sum(path.stat().st_size for path in files if path.exists())
        for path in reversed(files):
            if total <= max_total_bytes:
                break
            if path.exists():
                size = path.stat().st_size
                path.unlink()
                total -= size
                removed += 1
    return removed


def persist_events(
    path: str | os.PathLike[str],
    component: str | None = None,
    run_id: str | None = None,
    keep_latest: int = 0,
    max_age_seconds: float = 0.0,
    max_total_bytes: int = 0,
) -> dict[str, object]:
    selected = recent_events(component)
    run_id = run_id or f"run_{int(time.time() * 1000)}"
    target = Path(path)
    if str(path).endswith(os.sep) or (target.exists() and target.is_dir()) or target.suffix == "":
        target = target / f"{run_id}.json"
    elif "{run_id}" in str(path):
        target = Path(str(path).format(run_id=run_id))
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "run_id": run_id,
        "created_at": time.time(),
        "events": [event.to_dict() for event in selected],
    }
    with target.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
    removed = _cleanup_debug_runs(
        target.parent,
        keep=keep_latest,
        max_age_seconds=max_age_seconds,
        max_total_bytes=max_total_bytes,
    )
    return {"path": str(target), "count": len(selected), "run_id": run_id, "removed_old_runs": removed}
