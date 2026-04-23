from __future__ import annotations

import json
from pathlib import Path

from mythos_core.shared.json_io import iter_jsonl


class ReplayBuffer:
    def __init__(self, replay_dir: Path) -> None:
        self.replay_dir = replay_dir
        self.replay_dir.mkdir(parents=True, exist_ok=True)
        self.file_path = self.replay_dir / "replay.jsonl"
        self.last_load_errors: list[str] = []
        if not self.file_path.exists():
            self.file_path.write_text("", encoding="utf-8")

    def add(self, payload: dict[str, object]) -> None:
        with self.file_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False) + "\n")

    def all(self) -> list[dict[str, object]]:
        rows: list[dict[str, object]] = []
        self.last_load_errors = []
        for row in iter_jsonl(self.file_path, on_error=self.last_load_errors.append):
            rows.append(row)
        return rows
