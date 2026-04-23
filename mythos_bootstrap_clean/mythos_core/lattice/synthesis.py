from __future__ import annotations

import fnmatch
import hashlib
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from mythos_core.shared.evidence import aggregate_out_of_base, calibration_for, classify_signal, support_snapshot
from mythos_core.shared.json_io import read_json
from mythos_core.shared.logging import record_event
from mythos_core.shared.query_analysis import QueryProfile, expand_phrases, section_keywords, semantic_terms
from mythos_core.shared.types import ContradictionInfo, EvidenceContext, EvidenceSignal, LatticeClaim, MemoryItem
from mythos_core.shared.utils import normalize_text, phrase_in_text, sentence_split, tokenize


@dataclass
class SynthesizedEvidence:
    primary: MemoryItem | None
    support: list[MemoryItem] = field(default_factory=list)
    snippets: list[str] = field(default_factory=list)


@dataclass
class EvidenceAssessment:
    status: str
    confidence: float
    notes: list[str] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)
    conflict_pairs: list[dict[str, str]] = field(default_factory=list)
    conflict_strength: float = 0.0
    out_of_base_suspicion: float = 0.0
    context: EvidenceContext | None = None
    native_claims: list[LatticeClaim] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        return {
            "status": self.status,
            "confidence": round(self.confidence, 4),
            "has_conflict": bool(self.conflicts or self.conflict_pairs),
            "notes": self.notes,
            "conflicts": self.conflicts,
            "conflict_pairs": self.conflict_pairs,
            "conflict_strength": round(self.conflict_strength, 4),
            "out_of_base_suspicion": round(self.out_of_base_suspicion, 4),
            "native_claims": [claim.to_dict() for claim in self.native_claims],
        }

    def to_context(self) -> EvidenceContext:
        if self.context:
            return self.context
        return EvidenceContext(
            status=self.status,
            confidence=round(self.confidence, 4),
            contradiction=ContradictionInfo(
                has_conflict=bool(self.conflicts or self.conflict_pairs),
                conflict_strength=round(self.conflict_strength, 4),
                conflicts=self.conflicts,
                conflict_pairs=self.conflict_pairs,
            ),
            out_of_base_suspicion=round(self.out_of_base_suspicion, 4),
            notes=self.notes,
        )


ALIASES = {
    "symmetric encryption": ["secret-key encryption", "symmetric encryption", "same key"],
    "asymmetric encryption": ["public-key encryption", "asymmetric encryption", "public key", "private key"],
    "block cipher": ["block cipher", "fixed-size blocks", "blocks of data"],
    "stream cipher": ["stream cipher", "keystream", "one unit at a time"],
    "catastrophic forgetting": ["catastrophic forgetting", "loses performance", "previously learned tasks"],
    "routing system": ["routing system", "computation", "complexity of the task", "efficient ai", "cost"],
}

ROLE_HINTS = {
    "definition": [" is ", " uses ", " happens ", " means ", " stands for "],
    "importance": ["helps", "reduces", "saves", "efficient", "efficiency", "cost", "complexity", "decides", "spend"],
    "example": ["example", "for example", "such as", "aes", "rsa", "chacha20"],
    "support": ["because", "without", "with", "allows", "combines"],
}

NEGATION_MARKERS = [" is not ", " not a ", " does not ", " no es ", " no utiliza ", " incorrect"]
POSITIVE_MARKERS = [" is ", " uses ", " happens ", " means ", " encrypts ", " utiliza ", " es "]
TANGENTIAL_MARKERS = {"banana", "bananas", "weather", "recipe", "football", "unrelated", "irrelevant"}


@lru_cache(maxsize=1)
def _study_policy_payload() -> dict[str, object]:
    policy_path = Path(__file__).resolve().parents[2] / "data" / "fixtures" / "study_policy.json"
    payload = read_json(policy_path, default={})
    if not isinstance(payload, dict):
        return {}
    return payload


@lru_cache(maxsize=1)
def _project_budget_payload() -> dict[str, object]:
    budget_path = Path(__file__).resolve().parents[2] / "data" / "fixtures" / "project_budgets.json"
    payload = read_json(budget_path, default={})
    return payload if isinstance(payload, dict) else {}


def _merge_dict(base: dict[str, object], override: dict[str, object]) -> dict[str, object]:
    merged = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge_dict(merged[key], value)
        else:
            merged[key] = value
    return merged


@lru_cache(maxsize=32)
def _study_response_preference_policy(domain_family: str = "", project: str = "") -> dict[str, object]:
    payload = _study_policy_payload()
    cycle_policy = payload.get("cycle_governance", {})
    if not isinstance(cycle_policy, dict):
        return {}
    competition = cycle_policy.get("competition_policy", {})
    if not isinstance(competition, dict):
        return {}
    preference = competition.get("response_primary_preference", {})
    if not isinstance(preference, dict):
        preference = {}
    effective = {
        key: value
        for key, value in preference.items()
        if key not in {"domain_overrides", "project_overrides"}
    }
    domain_overrides = preference.get("domain_overrides", {})
    if domain_family and isinstance(domain_overrides, dict) and isinstance(domain_overrides.get(domain_family), dict):
        effective = _merge_dict(effective, domain_overrides[domain_family])
    project_overrides = preference.get("project_overrides", {})
    if project and isinstance(project_overrides, dict) and isinstance(project_overrides.get(project), dict):
        effective = _merge_dict(effective, project_overrides[project])
    budget = _project_budget_payload()
    projects = budget.get("projects", {}) if isinstance(budget.get("projects", {}), dict) else {}
    budget_project = projects.get(project, {}) if project else {}
    if isinstance(budget_project, dict) and isinstance(budget_project.get("response_primary_preference"), dict):
        effective = _merge_dict(effective, budget_project["response_primary_preference"])
    return effective


def _claim_polarity(text: str) -> str:
    lowered = f" {normalize_text(text).lower()} "
    if any(marker in lowered for marker in NEGATION_MARKERS):
        return "negative"
    if any(marker in lowered for marker in POSITIVE_MARKERS):
        return "positive"
    return "neutral"


def dedupe_memories(memories: list[MemoryItem]) -> list[MemoryItem]:
    seen: set[str] = set()
    result: list[MemoryItem] = []
    for item in memories:
        signature = normalize_text(item.content).lower()
        if signature in seen:
            continue
        seen.add(signature)
        result.append(item)
    return result


def _expand_phrases(phrases: list[str]) -> list[str]:
    expanded: list[str] = expand_phrases(phrases)
    for phrase in phrases:
        lowered = phrase.lower()
        expanded.extend(ALIASES.get(lowered, []))
    seen: list[str] = []
    for item in expanded:
        if item not in seen:
            seen.append(item)
    return seen


def first_sentence(text: str) -> str:
    sentences = sentence_split(text)
    return sentences[0] if sentences else normalize_text(text)


def support_sentences(text: str) -> list[str]:
    sentences = sentence_split(text)
    if len(sentences) <= 1:
        return []
    return [s.strip() for s in sentences[1:] if s.strip()]


def _content_tokens(item: MemoryItem) -> list[str]:
    return tokenize(normalize_text(item.content))


def _role_overlap(item: MemoryItem, tokens: list[str]) -> float:
    content_tokens = set(_content_tokens(item))
    overlap = sum(1 for token in tokens if token in content_tokens)
    return overlap / max(len(tokens), 1)


def _phrase_signal(item: MemoryItem, phrases: list[str]) -> float:
    lowered_content = normalize_text(item.content).lower()
    best = 0.0
    for phrase in phrases:
        lowered = phrase.lower()
        if not lowered:
            continue
        if phrase_in_text(lowered, lowered_content):
            best = max(best, 1.0)
        else:
            phrase_tokens = [token for token in tokenize(lowered) if len(token) > 2]
            if phrase_tokens:
                ratio = sum(1 for token in phrase_tokens if token in lowered_content) / len(phrase_tokens)
                best = max(best, ratio * 0.55)
    return best


def _role_hint_score(item: MemoryItem, role: str) -> float:
    content = normalize_text(item.content).lower()
    hints = ROLE_HINTS.get(role, [])
    if not hints:
        return 0.0
    score = 0.0
    for hint in hints:
        if hint.strip() and hint.strip() in content:
            score += 0.08
        elif hint in content:
            score += 0.08
    return min(score, 0.24)


def _focus_tokens(text: str) -> list[str]:
    return [
        token for token in semantic_terms(text)
        if len(token) > 2 and token not in {"system", "efficient", "task", "tasks", "idea", "concept", "ai"}
    ]


def _role_penalty(item: MemoryItem, profile: QueryProfile, role: str, concept: str | None = None) -> float:
    content = normalize_text(item.content).lower()
    if profile.intent == "mechanism" and role == "importance":
        focus = concept or (profile.target_phrases[0] if profile.target_phrases else "")
        focus_tokens = _focus_tokens(focus)
        matched = sum(1 for token in focus_tokens if token in content)
        if focus_tokens and matched < max(1, len(focus_tokens) // 2):
            return 0.35
    if profile.intent == "definition" and role in {"support", "importance"}:
        focus = concept or (profile.target_phrases[0] if profile.target_phrases else "")
        focus_tokens = _focus_tokens(focus)
        if focus_tokens and sum(1 for token in focus_tokens if token in content) == 0:
            return 0.18
    return 0.0


def _study_tag_value(item: MemoryItem, prefix: str) -> str:
    for tag in item.semantic_tags:
        raw = str(tag)
        if raw.startswith(prefix):
            return raw.split(prefix, 1)[1]
    return ""


def _study_has_tag(item: MemoryItem, prefix: str, value: str) -> bool:
    expected = f"{prefix}{value}"
    return any(str(tag) == expected for tag in item.semantic_tags)


def _stable_short_hash(*parts: object, size: int = 12) -> str:
    raw = "|".join(normalize_text(str(part)).lower() for part in parts if part is not None)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:size]


def _query_family(profile: QueryProfile, query: str) -> str:
    targets = "_".join(token for phrase in profile.target_phrases[:3] for token in tokenize(phrase)[:3])
    intent = profile.intent or "generic"
    if targets:
        return f"{intent}:{targets}"
    tokens = "_".join(tokenize(query)[:5])
    return f"{intent}:{tokens}"


def _cluster_source_ref(source_ref: str) -> str:
    value = str(source_ref or "").replace("\\", "/").lower()
    if "#" in value:
        value = value.split("#", 1)[0]
    if "?" in value:
        value = value.split("?", 1)[0]
    parts = [part for part in value.split(":") if part]
    path = parts[-1] if parts else value
    segments = [segment for segment in path.split("/") if segment]
    if not segments:
        return path
    if len(segments) >= 2 and segments[-2] in {"tests", "src", "docs", "config", "examples"}:
        return "/".join(segments[-2:])
    return segments[-1]


def _stance_family(stance: str) -> str:
    if "deep_reasoning" in stance or "ambiguous" in stance:
        return "ambiguous_deep_reasoning"
    if "fast_path" in stance or "fast path" in stance:
        return "fast_path_scope"
    if "negative" in stance:
        return "negative"
    if "positive" in stance:
        return "positive"
    return "contextual"


def _path_pattern_score(source_ref: str, policy: dict[str, object]) -> float:
    score = 0.0
    lowered = source_ref.lower()
    path_preferences = policy.get("path_preferences", {}) if isinstance(policy.get("path_preferences", {}), dict) else {}
    patterns = path_preferences.get("patterns", []) if isinstance(path_preferences.get("patterns", []), list) else []
    for item in patterns:
        if not isinstance(item, dict):
            continue
        pattern = str(item.get("pattern", "")).lower()
        if pattern and (fnmatch.fnmatch(lowered, pattern) or pattern in lowered):
            score += float(item.get("score", 0.0) or 0.0)
    source_ref_preferences = policy.get("source_ref_preferences", {}) if isinstance(policy.get("source_ref_preferences", {}), dict) else {}
    for pattern, value in source_ref_preferences.items():
        lowered_pattern = str(pattern).lower()
        if lowered_pattern and (fnmatch.fnmatch(lowered, lowered_pattern) or lowered_pattern in lowered):
            score += float(value or 0.0)
    return score


def _study_source_subkind(item: MemoryItem) -> str:
    tagged = _study_tag_value(item, "study:source_subkind:")
    if tagged:
        return tagged
    source_ref = str(item.source_ref or "")
    if source_ref.startswith("study:"):
        parts = source_ref.split(":")
        if len(parts) >= 4:
            return parts[3]
    tagged_kind = _study_tag_value(item, "study:source_kind:")
    return tagged_kind


def _study_primary_preference_score(item: MemoryItem, profile: QueryProfile, concept: str | None = None, has_operational_sources: bool = False) -> float:
    subkind = _study_source_subkind(item)
    source_kind = _study_tag_value(item, "study:source_kind:")
    trust = _study_tag_value(item, "study:trust:")
    cycle_state = _study_tag_value(item, "study:cycle_state:")
    maturity = _study_tag_value(item, "study:governance_maturity:")
    project = _study_tag_value(item, "study:project:")
    domain_family = calibration_for(profile, text=concept or " ".join(profile.target_phrases)).domain_family
    focus = normalize_text(" ".join([profile.raw_text, concept or "", " ".join(profile.target_phrases)])).lower()
    source_ref = normalize_text(str(item.source_ref or "")).lower()
    score = 0.0

    preference_policy = _study_response_preference_policy(domain_family, project)
    source_preferences = dict(preference_policy.get("source_subkind", {}) if isinstance(preference_policy.get("source_subkind", {}), dict) else {})
    if not source_preferences:
        source_preferences = {
            "test": 0.18,
            "code": 0.15,
            "docs": 0.13,
            "doc": 0.11,
            "readme": -0.06,
            "repo": -0.04,
            "example": -0.04,
        }
    trust_preferences = preference_policy.get("trust_hint", {}) if isinstance(preference_policy.get("trust_hint", {}), dict) else {}
    cycle_preferences = preference_policy.get("cycle_state", {}) if isinstance(preference_policy.get("cycle_state", {}), dict) else {}
    readme_operational_penalty = float(preference_policy.get("readme_operational_penalty", -0.08) or -0.08)
    intent_operational_bonus = float(preference_policy.get("intent_operational_bonus", 0.06) or 0.06)
    score += source_preferences.get(subkind, source_preferences.get(source_kind, 0.0))
    if has_operational_sources and subkind == "readme":
        score += readme_operational_penalty
    if trust == "high":
        score += float(trust_preferences.get("high", 0.05) or 0.05)
    elif trust in {"low", "unknown"}:
        score += float(trust_preferences.get(trust, -0.05) or -0.05)
    if cycle_state == "closed" or maturity == "closed":
        score += float(cycle_preferences.get("closed", 0.04) or 0.04)
    elif cycle_state == "archived":
        score += float(cycle_preferences.get("archived", -0.04) or -0.04)
    if "study:source_conflict" in item.semantic_tags:
        score -= 0.02
    score += _path_pattern_score(source_ref, preference_policy)

    path_calibration = preference_policy.get("path_calibration", {}) if isinstance(preference_policy.get("path_calibration", {}), dict) else {}
    if subkind == "readme":
        normative_markers = path_calibration.get("readme_normative_markers", ["policy", "normative", "contract"])
        introductory_markers = path_calibration.get("readme_introductory_markers", ["overview", "intro", "example"])
        role = _study_tag_value(item, "study:readme_role:")
        if role == "normative" or any(str(marker).lower() in source_ref for marker in normative_markers if str(marker)):
            score += float(path_calibration.get("normative_readme_bonus", path_calibration.get("readme_normative_bonus", 0.08)) or 0.08)
        elif role == "introductory" or any(str(marker).lower() in source_ref for marker in introductory_markers if str(marker)):
            score += float(path_calibration.get("introductory_readme_penalty", path_calibration.get("readme_introductory_penalty", -0.08)) or -0.08)
        else:
            score += float(path_calibration.get("default_readme_penalty", -0.03) or -0.03)
    if subkind == "docs" and any(marker in source_ref for marker in ["routing", "policy", "operational", "docs/"]):
        score += float(path_calibration.get("operational_docs_bonus", 0.05) or 0.05)

    if any(term in focus for term in ["test", "tests"]):
        score += 0.08 if subkind == "test" else 0.0
    if any(term in focus for term in ["code", "route(", "router.py"]):
        score += 0.08 if subkind == "code" else 0.0
    if any(term in focus for term in ["docs", "documentation"]):
        score += 0.06 if subkind == "docs" else 0.0
    if any(term in focus for term in ["always", "should", "does", "fast path", "deep reasoning", "ambiguous"]):
        if subkind in {"test", "code", "docs"}:
            score += intent_operational_bonus
        elif subkind == "readme":
            score -= 0.04
    if any(term in focus for term in ["should", "behavior", "expected", "assert", "always"]) and subkind == "test":
        score += float(preference_policy.get("behavior_test_bonus", 0.06) or 0.06)
    if "code" in focus and "test" in focus:
        if subkind == "test":
            score += float(preference_policy.get("code_test_disagreement_test_bonus", 0.05) or 0.05)
        elif subkind == "code":
            score += float(preference_policy.get("code_test_disagreement_code_bonus", 0.02) or 0.02)
    return score


def score_memory_for_role(
    item: MemoryItem,
    profile: QueryProfile,
    role: str,
    concept: str | None = None,
    primary: MemoryItem | None = None,
) -> float:
    phrases = _expand_phrases([concept] if concept else profile.target_phrases)
    role_tokens = section_keywords(profile, role)
    phrase_signal = _phrase_signal(item, phrases)
    role_overlap = _role_overlap(item, role_tokens)
    role_hints = _role_hint_score(item, role)
    score = (item.gravity_score * 0.30) + (phrase_signal * 0.42) + (role_overlap * 0.18) + role_hints

    content = normalize_text(item.content).lower()
    if role == "definition" and any(content.startswith(f"{phrase.lower()} ") or content.startswith(f"{phrase.lower()} is") or content.startswith(f"{phrase.lower()} uses") or content.startswith(f"{phrase.lower()} happens") for phrase in phrases if phrase):
        score += 0.16
    if role == "importance" and any(term in content for term in ["helps", "reduces", "saves", "efficient", "cost", "complexity", "decides"]):
        score += 0.12
    if role == "example" and any(term in content for term in ["aes", "rsa", "chacha20", "example", "for example"]):
        score += 0.12
    if primary and item.memory_id == primary.memory_id:
        score -= 0.05

    score -= _role_penalty(item, profile, role, concept=concept)
    return score


def choose_primary(memories: list[MemoryItem], profile: QueryProfile, concept: str | None = None) -> MemoryItem | None:
    if not memories:
        return None
    clean = dedupe_memories(memories)
    has_operational_sources = any(_study_source_subkind(item) in {"test", "code", "docs"} for item in clean)
    ranked = sorted(
        clean,
        key=lambda item: (
            score_memory_for_role(item, profile, role="definition", concept=concept)
            + _study_primary_preference_score(
                item,
                profile,
                concept=concept,
                has_operational_sources=has_operational_sources,
            )
        ),
        reverse=True,
    )
    return ranked[0]


def choose_section_memories(
    memories: list[MemoryItem],
    profile: QueryProfile,
    role: str,
    concept: str | None = None,
    primary: MemoryItem | None = None,
    limit: int = 1,
) -> list[MemoryItem]:
    ranked = sorted(
        dedupe_memories(memories),
        key=lambda item: score_memory_for_role(item, profile, role=role, concept=concept, primary=primary),
        reverse=True,
    )
    selected: list[MemoryItem] = []
    seen: set[str] = set()
    for item in ranked:
        if primary and item.memory_id == primary.memory_id and role != "definition":
            continue
        signature = first_sentence(item.content).lower()
        if signature in seen:
            continue
        if role == "importance":
            concept_tokens = _focus_tokens(concept or " ".join(profile.target_phrases))
            lowered = normalize_text(item.content).lower()
            matched = sum(1 for token in concept_tokens if token in lowered)
            required = max(1, len(concept_tokens) // 2)
            if concept_tokens and matched < required:
                continue
        selected.append(item)
        seen.add(signature)
        if len(selected) >= limit:
            break
    return selected


def build_evidence(memories: list[MemoryItem], profile: QueryProfile, concept: str | None = None) -> SynthesizedEvidence:
    clean = dedupe_memories(memories)
    primary = choose_primary(clean, profile, concept=concept)
    support = choose_section_memories(clean, profile, role="support", concept=concept, primary=primary, limit=2)
    snippets: list[str] = []
    if primary:
        snippets.append(first_sentence(primary.content))
        snippets.extend(support_sentences(primary.content)[:1])
    for item in support:
        snippets.append(first_sentence(item.content))
    snippets = [normalize_text(s) for s in snippets if s.strip()]
    return SynthesizedEvidence(primary=primary, support=support, snippets=snippets)


def _claim_from_memory(
    claim_type: str,
    section: str,
    memory: MemoryItem | None,
    text: str | None = None,
    confidence: float = 0.72,
    extra_memory_ids: list[str] | None = None,
    position: int = 1,
) -> LatticeClaim | None:
    claim_text = normalize_text(text or (first_sentence(memory.content) if memory else ""))
    tokens = [token for token in tokenize(claim_text) if len(token) > 3]
    if len(tokens) < 3:
        return None
    memory_ids = [memory.memory_id] if memory else []
    for memory_id in extra_memory_ids or []:
        if memory_id and memory_id not in memory_ids:
            memory_ids.append(memory_id)
    provenance = _claim_provenance(memory)
    claim_id = f"{claim_type}_{position}"
    return LatticeClaim(
        claim_type=claim_type,
        text=claim_text,
        section=section,
        memory_ids=memory_ids,
        confidence=round(confidence, 4),
        claim_id=claim_id,
        source_id=provenance.get("source_id", ""),
        source_kind=provenance.get("source_kind", ""),
        source_subkind=provenance.get("source_subkind", ""),
        project_name=provenance.get("project_name", ""),
        path_ref=provenance.get("path_ref", ""),
        section_ref=section,
        provenance=provenance,
    )


def _claim_provenance(memory: MemoryItem | None) -> dict[str, str]:
    if not memory or not memory.source_ref:
        return {}
    source_ref = str(memory.source_ref)
    provenance = {"source_ref": source_ref}
    if source_ref.startswith("study:"):
        parts = source_ref.split(":")
        if len(parts) >= 3:
            provenance["source_id"] = parts[1]
            provenance["source_kind"] = parts[2]
        if len(parts) >= 4:
            provenance["source_subkind"] = parts[3]
        if len(parts) >= 5:
            provenance["path_ref"] = ":".join(parts[4:])
    else:
        provenance["source_id"] = source_ref
    return provenance


def _study_stance(memory: MemoryItem, query: str) -> str:
    content = normalize_text(memory.content).lower()
    query_text = normalize_text(query).lower()
    if "ambiguous" in query_text and any(term in content for term in ["deep_reasoning", "deep reasoning", "deeper reasoning"]):
        if any(term in content for term in ["do not support", "not support using only", "never needed"]):
            return "opposes_fast_path_only_for_ambiguous_requests"
        return "supports_deep_reasoning_for_ambiguous_requests"
    if "fast path" in query_text or "fast_path" in query_text:
        if any(term in content for term in ["otherwise", "simple lookup", "simple lookups", "stay shallow"]):
            return "supports_fast_path_for_simple_or_non_ambiguous_requests"
        if any(term in content for term in ["always", "ultimate fast path", "only the fast path"]):
            return "overstates_fast_path_scope"
    polarity = _claim_polarity(memory.content)
    if polarity == "negative":
        return "negative_or_limiting_claim"
    if polarity == "positive":
        return "positive_claim"
    return "contextual_claim"


def _source_snippet_ref(memory: MemoryItem) -> dict[str, str]:
    provenance = _claim_provenance(memory)
    return {
        "memory_id": memory.memory_id,
        "source_ref": provenance.get("source_ref", memory.source_ref),
        "path_ref": provenance.get("path_ref", ""),
        "snippet": first_sentence(memory.content),
    }


def build_source_disagreement_claims(
    query: str,
    memories: list[MemoryItem],
    profile: QueryProfile,
    assessment: EvidenceAssessment | None = None,
) -> list[LatticeClaim]:
    if not memories or not assessment or assessment.status != "conflict":
        return []
    if not any(conflict in assessment.conflicts for conflict in {"study_retrieval_competition", "study_source_type_conflict", "persistent_conflict_pair"}):
        return []
    grouped: dict[str, list[MemoryItem]] = {}
    for memory in dedupe_memories(memories):
        subkind = _study_source_subkind(memory)
        if not subkind:
            continue
        stance = _study_stance(memory, query)
        grouped.setdefault(f"{subkind}:{_stance_family(stance)}", []).append(memory)
    claims: list[LatticeClaim] = []
    query_group = _query_family(profile, query)
    for index, (group_key, items) in enumerate(sorted(grouped.items()), start=1):
        source_kind = group_key.split(":", 1)[0]
        stance_group = group_key.split(":", 1)[1] if ":" in group_key else "contextual"
        primary = choose_primary(items, profile)
        if not primary:
            continue
        stance = _study_stance(primary, query)
        stance_group = _stance_family(stance)
        confidence = max(0.45, min(primary.confidence, 0.92))
        memory_ids = [item.memory_id for item in items[:3]]
        snippet_refs = [_source_snippet_ref(item) for item in items[:3]]
        source_cluster_refs = sorted(_cluster_source_ref(str(item.source_ref)) for item in items)
        cluster_id = f"conflict_cluster_{_stable_short_hash(query_group, source_kind, stance_group, *source_cluster_refs)}"
        claim_id = f"source_disagreement_{_stable_short_hash(query_group, source_kind, stance_group, *source_cluster_refs)}"
        provenance = _claim_provenance(primary)
        provenance.update(
            {
                "structured_disagreement": True,
                "source_kind": source_kind,
                "stance": stance,
                "stance_family": stance_group,
                "supporting_memory_ids": memory_ids,
                "snippet_refs": snippet_refs,
                "query_intent": profile.intent,
                "query_family": query_group,
                "group_key": group_key,
                "group_count": len(items),
                "conflict_cluster_id": cluster_id,
                "source_cluster_refs": source_cluster_refs,
                "confidence_basis": "source_kind_trust_and_retrieval_conflict",
            }
        )
        claims.append(
            LatticeClaim(
                claim_type="source_disagreement_claim",
                text=f"{source_kind} stance: {stance}.",
                section="source_disagreement",
                memory_ids=memory_ids,
                confidence=round(confidence, 4),
                source="native_lattice",
                claim_id=claim_id,
                source_id=provenance.get("source_id", ""),
                source_kind=provenance.get("source_kind", source_kind),
                source_subkind=source_kind,
                project_name=_study_tag_value(primary, "study:project:"),
                path_ref=provenance.get("path_ref", ""),
                section_ref="source_disagreement",
                provenance=provenance,
            )
        )
    return claims[:6]


def build_lattice_claims(
    query: str,
    memories: list[MemoryItem],
    profile: QueryProfile,
    assessment: EvidenceAssessment | None = None,
) -> list[LatticeClaim]:
    claims: list[LatticeClaim] = []
    if not memories:
        return claims

    if profile.intent == "comparison":
        targets = profile.target_phrases[:2]
        chosen: list[tuple[str, MemoryItem | None]] = []
        for index, target in enumerate(targets, start=1):
            primary = choose_primary(memories, profile, concept=target)
            chosen.append((target, primary))
            claim = _claim_from_memory("definition_claim", "definition", primary, position=index)
            if claim:
                claims.append(claim)
        if len(chosen) == 2 and chosen[0][1] and chosen[1][1]:
            difference = infer_difference(chosen[0][1].content, chosen[1][1].content)
            claim = _claim_from_memory(
                "key_difference_claim",
                "key_difference",
                chosen[0][1],
                text=difference,
                confidence=0.68,
                extra_memory_ids=[chosen[1][1].memory_id],
                position=1,
            )
            if claim:
                claims.append(claim)
        claims.extend(build_source_disagreement_claims(query, memories, profile, assessment=assessment))
        return claims[:10]

    concept = profile.target_phrases[0] if profile.target_phrases else query
    evidence = build_evidence(memories, profile, concept=concept)
    definition_claim = _claim_from_memory("definition_claim", "definition", evidence.primary, position=1)
    if definition_claim:
        claims.append(definition_claim)

    importance_items = choose_section_memories(
        memories,
        profile,
        role="importance",
        concept=concept,
        primary=evidence.primary,
        limit=1,
    )
    if importance_items:
        claim = _claim_from_memory("importance_claim", "importance", importance_items[0], position=1)
        if claim:
            claims.append(claim)

    example = infer_example([evidence.primary, *evidence.support] if evidence.primary else memories, profile)
    if example:
        source = evidence.primary or (evidence.support[0] if evidence.support else None)
        claim = _claim_from_memory("example_claim", "example", source, text=example, confidence=0.58, position=1)
        if claim:
            claims.append(claim)

    if profile.intent == "mechanism":
        support_ids = [item.memory_id for item in evidence.support]
        mechanism_text = (
            "detecta la complejidad real de la tarea; asigna solo la memoria y el razonamiento necesarios; "
            "devuelve una respuesta suficiente con menor costo"
        )
        claim = _claim_from_memory(
            "mechanism_claim",
            "steps",
            evidence.primary,
            text=mechanism_text,
            confidence=0.55,
            extra_memory_ids=support_ids,
            position=1,
        )
        if claim:
            claims.append(claim)

    claims.extend(build_source_disagreement_claims(query, memories, profile, assessment=assessment))
    return claims[:10]


def assess_evidence(memories: list[MemoryItem], profile: QueryProfile, concept: str | None = None) -> EvidenceAssessment:
    calibration = calibration_for(profile, text=concept or " ".join(profile.target_phrases))
    if not memories:
        context = EvidenceContext(
            status="insufficient",
            confidence=0.0,
            out_of_base_suspicion=1.0,
            notes=["No active memory matched the request."],
            intent=profile.intent,
            domain_family=calibration.domain_family,
            calibration=calibration,
        )
        assessment = EvidenceAssessment(
            status="insufficient",
            confidence=0.0,
            notes=["No active memory matched the request."],
            out_of_base_suspicion=1.0,
            context=context,
        )
        record_event("lattice", "Assessed evidence", **context.to_dict())
        return assessment

    clean = dedupe_memories(memories)
    scored = [
        (item, score_memory_for_role(item, profile, role="definition", concept=concept))
        for item in clean
    ]
    scored.sort(key=lambda pair: pair[1], reverse=True)
    best_score = scored[0][1] if scored else 0.0
    relevant = [(item, score) for item, score in scored if score >= 0.38]
    central_like = [(item, score) for item, score in scored if score >= 0.62]
    text = " ".join(normalize_text(item.content).lower() for item, _ in scored[:4])
    has_negative = any(marker in text for marker in NEGATION_MARKERS)
    has_positive = any(marker in text for marker in POSITIVE_MARKERS)
    conflicts: list[str] = []
    conflict_pairs: list[dict[str, str]] = []
    signals: list[EvidenceSignal] = []
    persistent_conflict_items = [
        item.memory_id for item, _ in scored[:4]
        if any(tag in {"adaptation:conflict_watch", "consolidated:conflict_watch"} for tag in item.semantic_tags)
    ]
    study_source_conflict_items = [
        item.memory_id for item, _ in scored[:6]
        if "study:source_conflict" in item.semantic_tags
    ]
    cycle_pending_items = [
        item.memory_id for item, _ in scored[:6]
        if "study:cycle_pending_review" in item.semantic_tags
    ]
    cycle_risky_items = [
        item.memory_id for item, _ in scored[:6]
        if "study:cycle_risk:high" in item.semantic_tags
    ]
    cycle_closed_items = [
        item.memory_id for item, _ in scored[:6]
        if "study:cycle_state:closed" in item.semantic_tags
    ]
    cycle_archived_items = [
        item.memory_id for item, _ in scored[:6]
        if "study:cycle_state:archived" in item.semantic_tags
    ]
    cycle_ungoverned_items = [
        item.memory_id for item, _ in scored[:6]
        if "study:approved" in item.semantic_tags
        and not any(str(tag).startswith("study:cycle_state:") for tag in item.semantic_tags)
    ]
    cycle_high_score_ungoverned_items = [
        item.memory_id for item, score in scored[:6]
        if score >= 0.66
        and "study:approved" in item.semantic_tags
        and not any(str(tag).startswith("study:cycle_state:") for tag in item.semantic_tags)
    ]
    cycle_trusted_closed_items = [
        item.memory_id for item, _ in scored[:6]
        if "study:cycle_state:closed" in item.semantic_tags
        and (
            "study:trust:high" in item.semantic_tags
            or "study:governance_maturity:closed" in item.semantic_tags
            or "study:source_kind:test" in item.semantic_tags
            or "study:source_kind:doc" in item.semantic_tags
            or item.confidence >= 0.82
        )
    ]
    cycle_low_trust_ungoverned_items = [
        item.memory_id for item, score in scored[:6]
        if score >= 0.62
        and "study:approved" in item.semantic_tags
        and not any(str(tag).startswith("study:cycle_state:") for tag in item.semantic_tags)
        and (
            "study:trust:low" in item.semantic_tags
            or "study:provenance:unknown" in item.semantic_tags
            or item.confidence < 0.76
        )
    ]
    persistent_pair_map: dict[str, list[str]] = {}
    for item, _ in scored[:6]:
        for tag in item.semantic_tags:
            if str(tag).startswith("adaptation:conflict_pair:"):
                pair_id = str(tag).split("adaptation:conflict_pair:", 1)[1]
                persistent_pair_map.setdefault(pair_id, []).append(item.memory_id)

    for item, score in scored:
        lowered_content = normalize_text(item.content).lower()
        target_score = _phrase_signal(item, _expand_phrases([concept] if concept else profile.target_phrases))
        role_tokens = section_keywords(profile, "definition")
        role_overlap = _role_overlap(item, role_tokens)
        signals.append(
            classify_signal(
                memory_id=item.memory_id,
                raw_score=score,
                coverage=max(role_overlap, min(score, 1.0) * 0.55),
                target_coverage=target_score,
                semantic_match=role_overlap,
                calibration=calibration,
                has_distractor=any(marker in lowered_content for marker in TANGENTIAL_MARKERS),
            )
        )

    if has_negative and has_positive:
        conflicts.append("positive_and_negative_claims")
    if "same key" in text and "different key" in text:
        conflicts.append("same_key_vs_different_key")
    if "block cipher" in text and "not a block cipher" in text:
        conflicts.append("block_cipher_claim_conflict")

    focus_terms = set(_focus_tokens(concept or " ".join(profile.target_phrases)))
    for left_index, (left_item, _) in enumerate(scored[:6]):
        left_text = normalize_text(left_item.content).lower()
        left_polarity = _claim_polarity(left_text)
        if left_polarity == "neutral":
            continue
        for right_item, _ in scored[left_index + 1:6]:
            right_text = normalize_text(right_item.content).lower()
            right_polarity = _claim_polarity(right_text)
            if right_polarity == "neutral" or right_polarity == left_polarity:
                continue
            left_terms = set(_focus_tokens(left_text))
            right_terms = set(_focus_tokens(right_text))
            shared_focus = focus_terms & left_terms & right_terms
            if shared_focus or any(term in left_text and term in right_text for term in ["aes", "cipher", "key", "encryption", "routing"]):
                conflict_pairs.append(
                    {
                        "left": left_item.memory_id,
                        "right": right_item.memory_id,
                        "reason": "opposite_polarity_same_focus",
                    }
                )

    if conflict_pairs and "multi_item_conflict" not in conflicts:
        conflicts.append("multi_item_conflict")
    for pair_id, memory_ids in persistent_pair_map.items():
        unique_ids = sorted(set(memory_ids))
        if len(unique_ids) >= 2:
            conflict_pairs.append(
                {
                    "left": unique_ids[0],
                    "right": unique_ids[1],
                    "reason": "persistent_conflict_pair",
                    "conflict_pair_id": pair_id,
                }
            )
    if persistent_pair_map and "persistent_conflict_pair" not in conflicts:
        conflicts.append("persistent_conflict_pair")
    if persistent_conflict_items and "persistent_conflict_watch" not in conflicts:
        conflicts.append("persistent_conflict_watch")
    if study_source_conflict_items:
        conflicts.append("study_source_type_conflict")
        for item_id in study_source_conflict_items[:4]:
            conflict_pairs.append(
                {
                    "left": item_id,
                    "right": "",
                    "reason": "study_source_type_conflict",
                }
            )
    if cycle_pending_items or cycle_risky_items or cycle_archived_items:
        conflicts.append("study_cycle_governance_caution")
    if cycle_closed_items and (cycle_archived_items or cycle_ungoverned_items):
        conflicts.append("study_cycle_competing_governance")
        for item_id in (cycle_closed_items[:2] + cycle_archived_items[:2] + cycle_ungoverned_items[:2]):
            conflict_pairs.append(
                {
                    "left": item_id,
                    "right": "",
                    "reason": "study_cycle_competing_governance",
                }
            )
    if cycle_closed_items and cycle_high_score_ungoverned_items:
        conflicts.append("study_cycle_high_score_ungoverned_competition")
        for item_id in (cycle_closed_items[:2] + cycle_high_score_ungoverned_items[:2]):
            conflict_pairs.append(
                {
                    "left": item_id,
                    "right": "",
                    "reason": "study_cycle_high_score_ungoverned_competition",
                }
            )
    if cycle_trusted_closed_items and cycle_low_trust_ungoverned_items:
        conflicts.append("study_cycle_provenance_trust_competition")
        for item_id in (cycle_trusted_closed_items[:2] + cycle_low_trust_ungoverned_items[:2]):
            conflict_pairs.append(
                {
                    "left": item_id,
                    "right": "",
                    "reason": "study_cycle_provenance_trust_competition",
                }
            )

    out_of_base_suspicion = aggregate_out_of_base(signals, calibration)
    if best_score < calibration.weak_retrieval_score:
        out_of_base_suspicion += 0.45
    if not central_like:
        out_of_base_suspicion += 0.25
    if any(marker in text for marker in TANGENTIAL_MARKERS):
        out_of_base_suspicion += 0.20
    if profile.target_phrases and not any(
        phrase_in_text(alias, text)
        for phrase in profile.target_phrases
        for alias in _expand_phrases([phrase])
    ):
        out_of_base_suspicion += 0.25
    out_of_base_suspicion = min(out_of_base_suspicion, 1.0)

    if conflicts:
        status = "conflict"
        confidence = min(best_score, 0.55)
        notes = ["Evidence contains conflicting claims."]
        if persistent_pair_map:
            notes.append("A formal persistent conflict pair is relevant to the retrieved evidence.")
        if persistent_conflict_items:
            notes.append("Persistent adaptation feedback marks one or more retrieved memories as conflict-watch.")
        if study_source_conflict_items:
            notes.append("A curated study source-type conflict is attached to evidence used here.")
        if cycle_pending_items or cycle_risky_items:
            notes.append("Cycle governance marks one or more retrieved study memories as pending review or high risk.")
        if cycle_archived_items:
            notes.append("Cycle governance marks one or more retrieved study memories as archived operational evidence.")
        if cycle_closed_items and (cycle_archived_items or cycle_ungoverned_items):
            notes.append("Retrieved evidence mixes closed-cycle, archived, or ungoverned study memories.")
        if cycle_closed_items and cycle_high_score_ungoverned_items:
            notes.append("A high-scoring ungoverned study memory competes with closed-cycle evidence.")
        if cycle_trusted_closed_items and cycle_low_trust_ungoverned_items:
            notes.append("Closed-cycle evidence has stronger provenance/trust hints than competing ungoverned evidence.")
    elif out_of_base_suspicion >= calibration.out_of_base_threshold:
        status = "insufficient"
        confidence = min(best_score, 0.45)
        notes = ["Evidence appears out of base or dominated by tangential support."]
    elif not relevant:
        status = "insufficient"
        confidence = best_score
        notes = ["Available memories are weak or tangential."]
    elif len(relevant) == 1 or best_score < 0.62:
        status = "partial"
        confidence = min(best_score, 0.72)
        notes = ["Evidence is useful but partial."]
    else:
        status = "strong"
        confidence = min(best_score, 1.0)
        notes = ["Evidence is direct enough for a normal synthesis."]
        if cycle_closed_items:
            notes.append("Relevant study evidence comes from a closed governance cycle.")
        if cycle_archived_items:
            notes.append("Relevant study evidence comes from an archived governance cycle, so operational confidence stays cautious.")

    if cycle_pending_items or cycle_risky_items or cycle_archived_items:
        notes.append("Study cycle state suggests a cautious synthesis.")
        if status == "strong":
            status = "partial"
            confidence = min(confidence, 0.70)
    if cycle_closed_items and (cycle_archived_items or cycle_ungoverned_items):
        notes.append("Competing study governance states suggest preserving a cautious comparison of evidence.")
        if status == "strong":
            status = "partial"
            confidence = min(confidence, 0.72)
    if cycle_closed_items and cycle_high_score_ungoverned_items:
        notes.append("High-score ungoverned evidence is present, so governance confidence should not decide the answer alone.")
        if status == "strong":
            status = "partial"
        confidence = min(confidence, 0.68)
    if cycle_trusted_closed_items and cycle_low_trust_ungoverned_items:
        notes.append("Provenance and trust hints favor closed-cycle evidence, but competing ungoverned evidence keeps the synthesis cautious.")
        if status == "strong":
            status = "partial"
        confidence = min(confidence, 0.70)

    if any(marker in text for marker in TANGENTIAL_MARKERS):
        notes.append("Tangential or noisy memory was present.")
        if status == "strong":
            status = "partial"
            confidence = min(confidence, 0.72)

    conflict_strength = min((len(conflicts) * 0.35) + (len(conflict_pairs) * 0.25), 1.0)
    assessment = EvidenceAssessment(
        status=status,
        confidence=confidence,
        notes=notes,
        conflicts=conflicts,
        conflict_pairs=conflict_pairs,
        conflict_strength=conflict_strength,
        out_of_base_suspicion=out_of_base_suspicion,
    )
    context = EvidenceContext(
        status=status,
        confidence=round(confidence, 4),
        signals=signals,
        contradiction=ContradictionInfo(
            has_conflict=bool(conflicts or conflict_pairs),
            conflict_strength=round(conflict_strength, 4),
            conflicts=conflicts,
            conflict_pairs=conflict_pairs,
        ),
        out_of_base_suspicion=round(out_of_base_suspicion, 4),
        notes=notes,
        intent=profile.intent,
        domain_family=calibration.domain_family,
        calibration=calibration,
        support_snapshot=support_snapshot(signals),
    )
    assessment.context = context
    record_event("lattice", "Assessed evidence", **context.to_dict())
    return assessment


def section_snippet(
    memories: list[MemoryItem],
    profile: QueryProfile,
    role: str,
    concept: str | None = None,
    primary: MemoryItem | None = None,
) -> str | None:
    section_items = choose_section_memories(memories, profile, role=role, concept=concept, primary=primary, limit=1)
    if not section_items:
        return None
    return first_sentence(section_items[0].content)


def infer_example(memories: list[MemoryItem], profile: QueryProfile | None = None) -> str | None:
    lowered = " ".join(normalize_text(item.content).lower() for item in memories)
    target_text = " ".join(profile.target_phrases).lower() if profile else ""
    if "aes" in lowered or "block cipher" in target_text:
        return "AES es un ejemplo típico de cifrado por bloques."
    if "chacha20" in lowered or "stream cipher" in target_text:
        return "ChaCha20 es un ejemplo moderno de cifrado en flujo."
    if "rsa" in lowered or "asymmetric encryption" in target_text:
        return "RSA es un ejemplo clásico de cifrado asimétrico."
    if "routing system" in lowered or "routing" in target_text:
        return "Un sistema de routing evita gastar el máximo cómputo en tareas sencillas y reserva más razonamiento para tareas complejas."
    return None


def infer_difference(text_a: str, text_b: str) -> str:
    lower_a = normalize_text(text_a).lower()
    lower_b = normalize_text(text_b).lower()
    if "same key" in lower_a and "public key" in lower_b:
        return "La diferencia central es que el cifrado simétrico usa la misma clave para cifrar y descifrar, mientras que el asimétrico separa clave pública y privada."
    if "block cipher" in lower_a and "stream cipher" in lower_b:
        return "La diferencia central es que uno cifra bloques fijos de datos y el otro cifra el flujo de datos unidad por unidad con un keystream."
    if "stream cipher" in lower_a and "block cipher" in lower_b:
        return "La diferencia central es que uno cifra el flujo de datos unidad por unidad con un keystream y el otro cifra bloques fijos de datos."
    if lower_a != lower_b:
        return "La diferencia principal aparece en cómo cada concepto procesa la información y en qué contexto resulta más útil."
    return "No hay suficiente contraste específico en la memoria activa para afirmar una diferencia más fina."
