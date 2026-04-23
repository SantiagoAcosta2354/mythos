from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass
class MythosPaths:
    root: Path
    data: Path
    raw: Path
    glyph_store: Path
    glyph_shards: Path
    glyph_manifests: Path
    rift_store: Path
    rift_items: Path
    rift_indices: Path
    replay: Path
    habits: Path
    benchmarks: Path
    runtime: Path
    patches_file: Path
    history_file: Path
    adaptation_file: Path
    adaptation_ledger_file: Path
    adaptation_summary_file: Path
    consolidation_ledger_file: Path


@dataclass
class MythosSettings:
    top_k_memories: int = 5
    habit_support_threshold: int = 3
    max_chunk_sentences: int = 3
    benchmark_sample_count: int = 5


def build_paths(root: Path) -> MythosPaths:
    data = root / "data"
    return MythosPaths(
        root=root,
        data=data,
        raw=data / "raw",
        glyph_store=data / "glyph_store",
        glyph_shards=data / "glyph_store" / "shards",
        glyph_manifests=data / "glyph_store" / "manifests",
        rift_store=data / "rift_store",
        rift_items=data / "rift_store" / "items",
        rift_indices=data / "rift_store" / "indices",
        replay=data / "replay",
        habits=data / "habits",
        benchmarks=data / "benchmarks",
        runtime=data / "runtime",
        patches_file=data / "runtime" / "patches.json",
        history_file=data / "runtime" / "history.jsonl",
        adaptation_file=data / "runtime" / "adaptation_feedback.jsonl",
        adaptation_ledger_file=data / "runtime" / "adaptation_ledger.jsonl",
        adaptation_summary_file=data / "runtime" / "adaptation_summary.json",
        consolidation_ledger_file=data / "runtime" / "consolidation_ledger.jsonl",
    )


def ensure_directories(paths: MythosPaths) -> None:
    for path in [
        paths.data,
        paths.raw,
        paths.glyph_store,
        paths.glyph_shards,
        paths.glyph_manifests,
        paths.rift_store,
        paths.rift_items,
        paths.rift_indices,
        paths.replay,
        paths.habits,
        paths.benchmarks,
        paths.runtime,
    ]:
        path.mkdir(parents=True, exist_ok=True)

    if not paths.patches_file.exists():
        paths.patches_file.write_text("[]", encoding="utf-8")
    if not paths.history_file.exists():
        paths.history_file.write_text("", encoding="utf-8")
    if not paths.adaptation_file.exists():
        paths.adaptation_file.write_text("", encoding="utf-8")
    if not paths.adaptation_ledger_file.exists():
        paths.adaptation_ledger_file.write_text("", encoding="utf-8")
    if not paths.adaptation_summary_file.exists():
        paths.adaptation_summary_file.write_text("{}", encoding="utf-8")
    if not paths.consolidation_ledger_file.exists():
        paths.consolidation_ledger_file.write_text("", encoding="utf-8")
