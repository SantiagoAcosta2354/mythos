from __future__ import annotations

from dataclasses import dataclass, field
import re

from mythos_core.shared.semantic_resources import load_semantic_resources
from mythos_core.shared.utils import normalize_text, tokenize, keyword_signature


@dataclass
class QueryProfile:
    raw_text: str
    normalized_text: str
    intent: str
    target_phrases: list[str] = field(default_factory=list)
    anchor_terms: list[str] = field(default_factory=list)
    wants_steps: bool = False
    wants_example: bool = False
    wants_reasoning: bool = False
    needs_memory: bool = False


_DEF_PATTERNS = [
    re.compile(r"(?:what\s+(?:is|are)|define|definir|qué\s+es|que\s+es)\s+(?:an?\s+)?(.+?)(?:\?|$)", re.IGNORECASE),
    re.compile(r"(?:what\s+(?:is|are)|define|definir|qué\s+es|que\s+es)\s+(.+?)(?:\?|$)", re.IGNORECASE),
]
_COMPARE_PATTERNS = [
    re.compile(r"difference between\s+(.+?)\s+and\s+(.+?)(?:\?|$)", re.IGNORECASE),
    re.compile(r"diferencia entre\s+(.+?)\s+y\s+(.+?)(?:\?|$)", re.IGNORECASE),
    re.compile(r"compare\s+(.+?)\s+(?:and|vs|versus)\s+(.+?)(?:\?|$)", re.IGNORECASE),
]
_HOW_PATTERNS = [
    re.compile(r"how does\s+(.+?)\s+help", re.IGNORECASE),
    re.compile(r"how does\s+(.+?)\s+work", re.IGNORECASE),
    re.compile(r"how\s+does\s+(.+?)\s+improve", re.IGNORECASE),
    re.compile(r"cómo\s+ayuda\s+(.+?)", re.IGNORECASE),
    re.compile(r"cómo\s+funciona\s+(.+?)", re.IGNORECASE),
]
_WHY_PATTERNS = [
    re.compile(r"why\s+(.+?)(?:\?|$)", re.IGNORECASE),
    re.compile(r"por\s+qué\s+(.+?)(?:\?|$)", re.IGNORECASE),
    re.compile(r"porque\s+(.+?)(?:\?|$)", re.IGNORECASE),
]

_GENERIC_WORDS = {
    "what", "is", "the", "a", "an", "does", "do", "how", "help", "with", "step", "by", "difference",
    "between", "and", "explain", "example", "que", "qué", "es", "como", "cómo", "ayuda", "ejemplo",
    "why", "por", "because", "improve", "work", "works", "funciona", "does", "system", "efficient",
    "should", "always", "use", "uses", "using", "for", "whether", "summarize", "summary",
    "docs", "doc", "code", "tests", "test",
}


ROLE_HINTS = {
    "definition": ["define", "meaning", "means", "is", "uses", "happens"],
    "importance": ["important", "helps", "reduces", "improves", "saves", "efficient", "efficiency", "cost", "complexity"],
    "example": ["example", "such as", "for example", "ejemplo"],
    "comparison": ["difference", "versus", "same", "different", "public", "private", "key"],
}

_RESOURCES = load_semantic_resources()


def _singularize(token: str) -> str:
    if len(token) > 4 and token.endswith("ies"):
        return token[:-3] + "y"
    if len(token) > 3 and token.endswith("es"):
        return token[:-2]
    if len(token) > 3 and token.endswith("s"):
        return token[:-1]
    return token


def semantic_terms(text: str, extra_phrases: list[str] | None = None) -> list[str]:
    terms: list[str] = []
    source = normalize_text(text).replace("-", " ").replace("_", " ")
    for token in tokenize(source):
        lowered = token.lower()
        if len(lowered) <= 2 or lowered in _GENERIC_WORDS:
            continue
        variants = [lowered, _singularize(lowered), *_RESOURCES.token_aliases.get(lowered, [])]
        for variant in variants:
            if variant and variant not in terms:
                terms.append(variant)

    for phrase in extra_phrases or []:
        for alias in expand_phrases([phrase]):
            for token in tokenize(alias.replace("-", " ")):
                lowered = token.lower()
                if len(lowered) > 2 and lowered not in _GENERIC_WORDS and lowered not in terms:
                    terms.append(lowered)
    return terms


def expand_phrases(phrases: list[str]) -> list[str]:
    expanded: list[str] = []
    for phrase in phrases:
        cleaned = _clean_phrase(phrase).lower()
        if not cleaned:
            continue
        variants = [cleaned, cleaned.replace("-", " "), cleaned.replace(" ", "-")]
        variants.extend(_RESOURCES.phrase_aliases.get(cleaned, []))
        for variant in variants:
            normalized = normalize_text(variant).lower()
            if normalized and normalized not in expanded:
                expanded.append(normalized)
    return expanded


def _clean_phrase(text: str) -> str:
    cleaned = normalize_text(text).strip(" ?!.,:;\"'")
    cleaned = re.sub(r"^(an?|the)\s+", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(
        r"\b(step by step|paso a paso|with an example|with example|con un ejemplo|and example|y ejemplo)\b",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = normalize_text(cleaned).strip(" ?!.,:;\"'")
    return cleaned


def section_keywords(profile: QueryProfile, role: str) -> list[str]:
    tokens: list[str] = []
    for phrase in profile.target_phrases:
        tokens.extend(tokenize(phrase))
    tokens.extend(profile.anchor_terms)
    tokens.extend(ROLE_HINTS.get(role, []))
    seen: list[str] = []
    for token in tokens:
        lowered = token.lower()
        if len(lowered) <= 2 or lowered in _GENERIC_WORDS:
            continue
        if lowered not in seen:
            seen.append(lowered)
    return seen


def habit_signature(profile: QueryProfile) -> list[str]:
    signature: list[str] = [profile.intent]
    if profile.wants_steps:
        signature.append("stepwise")
    if profile.wants_example:
        signature.append("example")
    if profile.wants_reasoning:
        signature.append("reasoning")
    if profile.needs_memory:
        signature.append("memory")
    if profile.intent in {"definition", "mechanism", "comparison", "explanation"}:
        signature.append("structured")
    return sorted(set(signature))


def analyze_query(text: str) -> QueryProfile:
    normalized = normalize_text(text)
    lowered = normalized.lower()
    wants_steps = "step by step" in lowered or "paso a paso" in lowered
    wants_example = "example" in lowered or "ejemplo" in lowered
    wants_reasoning = any(marker in lowered for marker in ["how", "why", "because", "por qué", "porque", "help", "improve", "work", "funciona"])

    if any(marker in lowered for marker in ["should", "whether", "disagreement", "conflict", "summarize"]):
        wants_reasoning = True

    target_phrases: list[str] = []
    intent = "generic"

    for pattern in _COMPARE_PATTERNS:
        match = pattern.search(normalized)
        if match:
            intent = "comparison"
            target_phrases = [_clean_phrase(match.group(1)), _clean_phrase(match.group(2))]
            break

    if not target_phrases:
        for pattern in _DEF_PATTERNS:
            match = pattern.search(normalized)
            if match:
                intent = "definition"
                target_phrases = [_clean_phrase(match.group(1))]
                break

    if not target_phrases:
        for pattern in _HOW_PATTERNS:
            match = pattern.search(normalized)
            if match:
                intent = "mechanism"
                target_phrases = [_clean_phrase(match.group(1))]
                break

    if not target_phrases:
        for pattern in _WHY_PATTERNS:
            match = pattern.search(normalized)
            if match:
                intent = "mechanism"
                target_phrases = [_clean_phrase(match.group(1))]
                wants_reasoning = True
                break

    if intent == "generic":
        if "explain" in lowered or "explica" in lowered:
            intent = "explanation"
        elif any(marker in lowered for marker in ["should ", "whether ", "summarize", "disagreement", "conflict"]):
            intent = "explanation"
        elif wants_example:
            intent = "example"

    anchor_terms = [token for token in tokenize(normalized) if token not in _GENERIC_WORDS and len(token) > 2]
    if not target_phrases:
        study_targets: list[str] = []
        if "router" in lowered or "routing" in lowered:
            study_targets.append("router")
        if "ambiguous request" in lowered:
            study_targets.append("ambiguous requests")
        if "deep reasoning" in lowered or "deeper reasoning" in lowered or "deep_reasoning" in lowered:
            study_targets.append("deep reasoning")
        if "fast path" in lowered or "fast_path" in lowered:
            study_targets.append("fast path")
        if study_targets:
            for target in study_targets:
                if target not in target_phrases:
                    target_phrases.append(target)
            if intent == "generic":
                intent = "explanation"

    if not target_phrases:
        sig = keyword_signature(normalized, limit=5)
        if sig:
            target_phrases = [" ".join(sig[:2])] if len(sig) >= 2 else [sig[0]]

    needs_memory = intent in {"definition", "comparison", "mechanism", "explanation", "example"}
    if any(marker in lowered for marker in ["ambiguous request", "deep reasoning", "fast path", "disagreement", "conflict"]):
        needs_memory = True

    return QueryProfile(
        raw_text=text,
        normalized_text=lowered,
        intent=intent,
        target_phrases=[phrase for phrase in target_phrases if phrase],
        anchor_terms=anchor_terms,
        wants_steps=wants_steps,
        wants_example=wants_example,
        wants_reasoning=wants_reasoning,
        needs_memory=needs_memory,
    )
