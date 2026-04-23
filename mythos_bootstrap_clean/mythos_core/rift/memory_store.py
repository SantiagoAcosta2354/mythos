from __future__ import annotations

import json
import time
from pathlib import Path

from mythos_core.shared.ids import new_id
from mythos_core.shared.json_io import read_json
from mythos_core.shared.types import MemoryItem
from mythos_core.shared.utils import keyword_signature


class MemoryStore:
    def __init__(self, items_dir: Path) -> None:
        self.items_dir = items_dir
        self.items_dir.mkdir(parents=True, exist_ok=True)
        self.last_load_errors: list[str] = []

    def store(
        self,
        content: str,
        memory_type: str = "semantic",
        source_ref: str | None = None,
        confidence: float = 0.8,
        gravity_score: float = 0.5,
    ) -> MemoryItem:
        now = time.time()
        item = MemoryItem(
            memory_id=new_id("mem"),
            content=content,
            memory_type=memory_type,
            semantic_tags=keyword_signature(content, limit=10),
            gravity_score=gravity_score,
            confidence=confidence,
            created_at=now,
            last_access_at=now,
            source_ref=source_ref,
            access_count=0,
        )
        self._write_item(item)
        return item

    def _write_item(self, item: MemoryItem) -> None:
        path = self.items_dir / f"{item.memory_id}.json"
        path.write_text(json.dumps(item.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")

    def update(self, item: MemoryItem) -> None:
        self._write_item(item)

    def all_items(self) -> list[MemoryItem]:
        items: list[MemoryItem] = []
        self.last_load_errors = []
        for path in sorted(self.items_dir.glob("*.json")):
            raw = read_json(path, default=None, on_error=self.last_load_errors.append)
            if isinstance(raw, dict):
                try:
                    items.append(MemoryItem(**raw))
                except TypeError:
                    self.last_load_errors.append(f"Skipping invalid memory schema in {path}")
                    continue
        return items
