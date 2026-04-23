from __future__ import annotations

import json
from pathlib import Path

from mythos_core.shared.json_io import read_json
from mythos_core.shared.utils import keyword_signature, weighted_overlap


class MicrocircuitStore:
    def __init__(self, patches_file: Path) -> None:
        self.patches_file = patches_file
        self.patches_file.parent.mkdir(parents=True, exist_ok=True)
        self.last_load_errors: list[str] = []
        if not self.patches_file.exists():
            self.patches_file.write_text("[]", encoding="utf-8")

    def load(self) -> list[dict[str, object]]:
        self.last_load_errors = []
        payload = read_json(self.patches_file, default=[], on_error=self.last_load_errors.append)
        if not isinstance(payload, list):
            self.last_load_errors.append(f"Skipping invalid patches payload in {self.patches_file}")
            return []
        return [item for item in payload if isinstance(item, dict)]

    def save(self, patches: list[dict[str, object]]) -> None:
        self.patches_file.write_text(json.dumps(patches, ensure_ascii=False, indent=2), encoding="utf-8")

    def register_patch(self, signature: list[str], hint: str) -> dict[str, object]:
        patches = self.load()
        patch = {"signature": signature[:8], "hint": hint}
        patches.append(patch)
        self.save(patches)
        return patch

    def best_hint(self, query: str) -> str | None:
        query_terms = keyword_signature(query, limit=10)
        best_score = 0.0
        best_hint: str | None = None
        for patch in self.load():
            signature = [str(item) for item in patch.get("signature", [])]
            score = weighted_overlap(query_terms, signature)
            if score > best_score and score >= 0.4:
                best_score = score
                best_hint = str(patch.get("hint", "")).strip()
        return best_hint
