from __future__ import annotations

from mythos_core.shared.utils import chunk_sentences, sentence_split


def chunk_text(text: str, max_sentences: int = 3) -> list[str]:
    paragraphs = [part.strip() for part in text.replace("\r\n", "\n").split("\n\n") if part.strip()]
    chunks: list[str] = []
    for paragraph in paragraphs:
        sentences = sentence_split(paragraph)
        if not sentences:
            chunks.append(paragraph.strip())
            continue
        chunks.extend(chunk_sentences(sentences, max_sentences=max_sentences))
    return [chunk for chunk in chunks if chunk.strip()]
