from __future__ import annotations

from dataclasses import dataclass

from mythos_core.shared.query_analysis import analyze_query
from mythos_core.shared.types import CognitiveRequest
from mythos_core.shared.utils import keyword_signature


@dataclass
class RequestSignals:
    complexity_score: float
    memory_requirement: float
    novelty_score: float
    ambiguity_score: float
    length_score: float
    query_intent: str
    target_phrases: list[str]


_MEMORY_MARKERS = {"antes", "previous", "recordar", "remember", "según", "segun", "earlier"}
_CONCEPT_QUERY_MARKERS = {"explain", "explica", "what is", "qué es", "que es", "define", "definir", "example", "ejemplo"}
_AMBIGUITY_MARKERS = {"why", "how", "por qué", "porque", "compare", "difference", "versus", "vs"}


def analyze_request(request: CognitiveRequest) -> RequestSignals:
    text = request.text.lower()
    profile = analyze_query(request.text)
    tokens = keyword_signature(text, limit=12)
    length_score = min(len(request.text) / 400.0, 1.0)

    memory_requirement = 0.0
    if any(marker in text for marker in _MEMORY_MARKERS):
        memory_requirement += 0.45
    if any(marker in text for marker in _CONCEPT_QUERY_MARKERS):
        memory_requirement += 0.25
    if profile.needs_memory:
        memory_requirement += 0.22
    if profile.intent in {"definition", "comparison", "mechanism"}:
        memory_requirement += 0.18
    if len(request.context_window) > 0:
        memory_requirement += 0.15
    memory_requirement = min(memory_requirement, 1.0)

    ambiguity_score = 0.0
    if "?" in text:
        ambiguity_score += 0.15
    if any(marker in text for marker in _AMBIGUITY_MARKERS):
        ambiguity_score += 0.30
    if len(tokens) > 7:
        ambiguity_score += 0.10
    if profile.intent == "comparison":
        ambiguity_score += 0.15
    ambiguity_score = min(ambiguity_score, 1.0)

    novelty_score = 0.30
    if request.allow_learning:
        novelty_score += 0.15
    if any(token in {"invent", "crear", "nuevo", "novel", "from", "cero"} for token in tokens):
        novelty_score += 0.25
    novelty_score = min(novelty_score, 1.0)

    complexity_score = min((length_score * 0.35) + (ambiguity_score * 0.30) + (memory_requirement * 0.35), 1.0)

    return RequestSignals(
        complexity_score=complexity_score,
        memory_requirement=memory_requirement,
        novelty_score=novelty_score,
        ambiguity_score=ambiguity_score,
        length_score=length_score,
        query_intent=profile.intent,
        target_phrases=profile.target_phrases,
    )
