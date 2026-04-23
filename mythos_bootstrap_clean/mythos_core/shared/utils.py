from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter
from typing import Iterable

STOPWORDS = {
    "a", "al", "algo", "and", "ante", "as", "at", "be", "by", "con", "como", "de", "del", "do", "el",
    "en", "es", "esta", "este", "for", "from", "how", "i", "is", "it", "la", "las", "lo", "los", "me",
    "mi", "my", "o", "of", "on", "or", "para", "por", "que", "qué", "se", "su", "the", "to", "tu", "un",
    "una", "y", "you",
}

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[\.\!\?])\s+")
_WORD_RE = re.compile(r"[A-Za-zÁÉÍÓÚáéíóúÑñ0-9_]+")


def stable_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def normalize_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"\s+", " ", text.strip())
    return text


def tokenize(text: str) -> list[str]:
    return [token.lower() for token in _WORD_RE.findall(text)]


def keyword_signature(text: str, limit: int = 8) -> list[str]:
    counts = Counter(token for token in tokenize(text) if token not in STOPWORDS and len(token) > 2)
    return [token for token, _ in counts.most_common(limit)]


def sentence_split(text: str) -> list[str]:
    normalized = text.strip()
    if not normalized:
        return []
    pieces = _SENTENCE_SPLIT_RE.split(normalized)
    return [piece.strip() for piece in pieces if piece.strip()]


def chunk_sentences(sentences: list[str], max_sentences: int = 3) -> list[str]:
    if not sentences:
        return []
    chunks: list[str] = []
    current: list[str] = []
    for sentence in sentences:
        current.append(sentence)
        if len(current) >= max_sentences:
            chunks.append(" ".join(current))
            current = []
    if current:
        chunks.append(" ".join(current))
    return chunks


def jaccard_similarity(a: Iterable[str], b: Iterable[str]) -> float:
    set_a = set(a)
    set_b = set(b)
    if not set_a and not set_b:
        return 1.0
    union = set_a | set_b
    if not union:
        return 0.0
    return len(set_a & set_b) / len(union)


def weighted_overlap(query_terms: list[str], candidate_terms: list[str]) -> float:
    if not query_terms or not candidate_terms:
        return 0.0
    query_counter = Counter(query_terms)
    candidate_counter = Counter(candidate_terms)
    overlap = sum(min(query_counter[t], candidate_counter[t]) for t in query_counter)
    total = sum(query_counter.values())
    return overlap / max(total, 1)



def phrase_in_text(phrase: str, text: str) -> bool:
    phrase = normalize_text(phrase).lower()
    text = normalize_text(text).lower()
    if not phrase:
        return False
    pattern = r"(?<![a-z0-9_])" + re.escape(phrase) + r"(?![a-z0-9_])"
    if re.search(pattern, text) is not None:
        return True
    loose_phrase = re.sub(r"[-_/]+", " ", phrase)
    loose_text = re.sub(r"[-_/]+", " ", text)
    loose_pattern = r"(?<![a-z0-9_])" + re.escape(loose_phrase) + r"(?![a-z0-9_])"
    return re.search(loose_pattern, loose_text) is not None

def sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-x))


def json_dumps(data: object) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True)
