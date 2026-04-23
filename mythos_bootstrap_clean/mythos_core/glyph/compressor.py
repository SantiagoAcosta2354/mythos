from __future__ import annotations

from mythos_core.glyph.concept_graph_builder import build_concept_edges
from mythos_core.glyph.pattern_miner import mine_patterns
from mythos_core.shared.ids import new_id
from mythos_core.shared.types import GlyphChunk
from mythos_core.shared.utils import keyword_signature, stable_hash


def build_glyph_chunks(text_chunks: list[str], source_ref: str, compression_level: int = 3) -> list[GlyphChunk]:
    seen_hashes: set[str] = set()
    result: list[GlyphChunk] = []

    for chunk in text_chunks:
        literal_hash = stable_hash(chunk)
        if literal_hash in seen_hashes:
            continue
        seen_hashes.add(literal_hash)

        result.append(
            GlyphChunk(
                chunk_id=new_id("glyph"),
                raw_text_ref=source_ref,
                literal_hash=literal_hash,
                semantic_signature=keyword_signature(chunk, limit=8),
                pattern_signature=mine_patterns(chunk),
                concept_edges=build_concept_edges(chunk),
                compression_level=compression_level,
                content=chunk,
            )
        )
    return result
