from __future__ import annotations

import gzip
import json
import time
from pathlib import Path

from mythos_core.shared.ids import new_id
from mythos_core.shared.json_io import read_json
from mythos_core.shared.types import GlyphChunk


class GlyphStorage:
    def __init__(self, shard_dir: Path, manifest_dir: Path) -> None:
        self.shard_dir = shard_dir
        self.manifest_dir = manifest_dir
        self.last_load_errors: list[str] = []
        self.shard_dir.mkdir(parents=True, exist_ok=True)
        self.manifest_dir.mkdir(parents=True, exist_ok=True)

    def write_shard(self, chunks: list[GlyphChunk], domain: str = "general") -> dict[str, object]:
        shard_id = new_id("glyph_shard")
        payload_path = self.shard_dir / f"{shard_id}.json.gz"
        manifest_path = self.manifest_dir / f"{shard_id}.json"

        payload = [chunk.to_dict() for chunk in chunks]
        with gzip.open(payload_path, "wt", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False)

        manifest = {
            "shard_id": shard_id,
            "domain": domain,
            "created_at": time.time(),
            "item_count": len(chunks),
            "compression_level": max((chunk.compression_level for chunk in chunks), default=0),
            "payload_path": str(payload_path),
        }
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        return manifest

    def load_all_chunks(self) -> list[GlyphChunk]:
        items: list[GlyphChunk] = []
        self.last_load_errors = []
        for manifest_path in sorted(self.manifest_dir.glob("*.json")):
            manifest = read_json(manifest_path, default=None, on_error=self.last_load_errors.append)
            if not isinstance(manifest, dict) or "payload_path" not in manifest:
                self.last_load_errors.append(f"Skipping invalid glyph manifest in {manifest_path}")
                continue
            payload_path = Path(str(manifest["payload_path"]))
            if not payload_path.exists():
                self.last_load_errors.append(f"Skipping missing glyph payload {payload_path}")
                continue
            try:
                with gzip.open(payload_path, "rt", encoding="utf-8") as handle:
                    payload = json.load(handle)
            except (OSError, json.JSONDecodeError):
                self.last_load_errors.append(f"Skipping invalid glyph payload {payload_path}")
                continue
            if not isinstance(payload, list):
                self.last_load_errors.append(f"Skipping non-list glyph payload {payload_path}")
                continue
            for raw in payload:
                if isinstance(raw, dict):
                    try:
                        items.append(GlyphChunk(**raw))
                    except TypeError:
                        self.last_load_errors.append(f"Skipping invalid glyph chunk in {payload_path}")
                        continue
        return items

    def compact(self) -> dict[str, int]:
        all_chunks = self.load_all_chunks()
        dedup: dict[str, GlyphChunk] = {}
        for chunk in all_chunks:
            dedup[chunk.literal_hash] = chunk
        if not dedup:
            return {"before": 0, "after": 0}
        for path in self.shard_dir.glob("*.json.gz"):
            path.unlink()
        for path in self.manifest_dir.glob("*.json"):
            path.unlink()
        self.write_shard(list(dedup.values()), domain="compacted")
        return {"before": len(all_chunks), "after": len(dedup)}
