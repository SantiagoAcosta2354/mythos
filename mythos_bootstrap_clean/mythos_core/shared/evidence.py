from __future__ import annotations

import json
from pathlib import Path

from mythos_core.shared.query_analysis import QueryProfile
from mythos_core.shared.types import EvidenceCalibration, EvidenceSignal, LatticeClaim, MemoryItem, SupportEvaluation, SupportSnapshot
from mythos_core.shared.utils import normalize_text, sentence_split, tokenize


DOMAIN_TERMS = {
    "cryptography": {
        "aes", "cipher", "ciphers", "encryption", "key", "keys", "public", "private",
        "symmetric", "asymmetric", "stream", "block", "signature", "signatures",
        "proof", "commitment", "homomorphic", "galois", "rsa",
    },
    "systems": {
        "routing", "cache", "placement", "performance", "computation", "latency",
        "runtime", "memory", "pipeline", "router", "request", "requests", "ambiguous",
        "fast", "path", "deep", "reasoning", "docs", "doc", "code", "tests", "test",
    },
    "learning": {
        "learning", "forgetting", "model", "models", "adaptation", "tasks",
    },
}

DEFAULT_POLICY = {
    "version": "phase9a-1",
    "intents": {
    "definition": {
        "central_coverage_floor": 0.34,
        "central_target_floor": 0.82,
        "support_coverage_floor": 0.25,
        "support_target_floor": 0.45,
        "out_of_base_threshold": 0.68,
        "weak_retrieval_score": 0.38,
        "tangential_penalty": 0.18,
        "distractor_penalty": 0.36,
        "max_tangential_share": 0.45,
        "confidence_floor": 0.62,
    },
    "comparison": {
        "central_coverage_floor": 0.30,
        "central_target_floor": 0.50,
        "support_coverage_floor": 0.22,
        "support_target_floor": 0.45,
        "out_of_base_threshold": 0.62,
        "weak_retrieval_score": 0.34,
        "tangential_penalty": 0.16,
        "distractor_penalty": 0.34,
        "max_tangential_share": 0.35,
        "confidence_floor": 0.58,
    },
    "mechanism": {
        "central_coverage_floor": 0.28,
        "central_target_floor": 0.62,
        "support_coverage_floor": 0.20,
        "support_target_floor": 0.35,
        "out_of_base_threshold": 0.66,
        "weak_retrieval_score": 0.36,
        "tangential_penalty": 0.15,
        "distractor_penalty": 0.32,
        "max_tangential_share": 0.42,
        "confidence_floor": 0.58,
    },
    "generic": {
        "central_coverage_floor": 0.32,
        "central_target_floor": 0.70,
        "support_coverage_floor": 0.24,
        "support_target_floor": 0.40,
        "out_of_base_threshold": 0.64,
        "weak_retrieval_score": 0.36,
        "tangential_penalty": 0.18,
        "distractor_penalty": 0.35,
        "max_tangential_share": 0.40,
        "confidence_floor": 0.60,
    },
    },
    "domains": {
        "cryptography": {"central_target_floor_delta": 0.04, "out_of_base_threshold_delta": -0.04},
        "systems": {"support_coverage_floor_delta": -0.03, "out_of_base_threshold_delta": 0.03},
        "learning": {},
        "general": {"out_of_base_threshold_delta": -0.05, "confidence_floor_delta": 0.03},
    },
}

INTENT_BASELINES = DEFAULT_POLICY["intents"]


def load_calibration_policy(path: Path | None = None) -> dict[str, object]:
    candidate = path or Path(__file__).resolve().parents[2] / "data" / "fixtures" / "evidence_calibration.json"
    if candidate.exists():
        try:
            payload = json.loads(candidate.read_text(encoding="utf-8"))
            if isinstance(payload, dict) and "intents" in payload:
                return payload
        except (OSError, json.JSONDecodeError):
            pass
    return DEFAULT_POLICY


def infer_domain_family(profile: QueryProfile, text: str = "") -> str:
    tokens = set(tokenize(normalize_text(" ".join(profile.target_phrases + profile.anchor_terms) + " " + text).lower()))
    best_domain = "general"
    best_hits = 0
    for domain, terms in DOMAIN_TERMS.items():
        hits = len(tokens & terms)
        if hits > best_hits:
            best_domain = domain
            best_hits = hits
    return best_domain


def calibration_for(profile: QueryProfile, text: str = "") -> EvidenceCalibration:
    policy = load_calibration_policy()
    intents = policy.get("intents", INTENT_BASELINES)
    if not isinstance(intents, dict):
        intents = INTENT_BASELINES
    baseline = dict(intents.get(profile.intent, intents.get("generic", INTENT_BASELINES["generic"])))
    domain = infer_domain_family(profile, text=text)
    domains = policy.get("domains", {})
    domain_adjustments = domains.get(domain, {}) if isinstance(domains, dict) else {}

    if isinstance(domain_adjustments, dict):
        for key, value in domain_adjustments.items():
            if not key.endswith("_delta"):
                continue
            target_key = key[:-6]
            if target_key in baseline:
                baseline[target_key] = float(baseline[target_key]) + float(value)

    baseline["central_target_floor"] = min(max(float(baseline["central_target_floor"]), 0.0), 0.95)
    baseline["support_coverage_floor"] = min(max(float(baseline["support_coverage_floor"]), 0.12), 0.80)
    baseline["out_of_base_threshold"] = min(max(float(baseline["out_of_base_threshold"]), 0.35), 0.90)

    return EvidenceCalibration(intent=profile.intent, domain_family=domain, **baseline)


def classify_signal(
    memory_id: str,
    raw_score: float,
    coverage: float,
    target_coverage: float,
    semantic_match: float,
    calibration: EvidenceCalibration,
    has_distractor: bool = False,
) -> EvidenceSignal:
    if (
        target_coverage >= calibration.central_target_floor
        and coverage >= calibration.central_coverage_floor
        and not has_distractor
    ):
        role = "central"
    elif target_coverage >= calibration.support_target_floor or coverage >= calibration.support_coverage_floor:
        role = "support"
    elif has_distractor or coverage < max(0.12, calibration.support_coverage_floor * 0.65):
        role = "distractor"
    else:
        role = "tangential"

    penalty = 0.0
    if role == "tangential":
        penalty = calibration.tangential_penalty
    elif role == "distractor":
        penalty = calibration.distractor_penalty
    adjusted = max(raw_score - penalty, 0.0)

    suspicion = 0.0
    if target_coverage == 0.0:
        suspicion += 0.32
    if coverage < calibration.support_coverage_floor:
        suspicion += 0.22
    if role in {"tangential", "distractor"}:
        suspicion += 0.24
    if adjusted > 0.42 and target_coverage == 0.0:
        suspicion += 0.14
    if semantic_match < 0.18 and coverage >= calibration.support_coverage_floor:
        suspicion += 0.12
    suspicion = min(suspicion, 1.0)

    rejection_reason = ""
    if role == "distractor" and adjusted < 0.42:
        rejection_reason = "low_score_distractor"
    elif role == "tangential" and adjusted < 0.34:
        rejection_reason = "low_score_tangential"

    return EvidenceSignal(
        memory_id=memory_id,
        role=role,
        raw_score=round(raw_score, 4),
        score=round(adjusted, 4),
        coverage=round(coverage, 4),
        target_coverage=round(target_coverage, 4),
        out_of_base_suspicion=round(suspicion, 4),
        intent_alignment=round(min((coverage * 0.7) + (target_coverage * 0.3), 1.0), 4),
        semantic_match=round(semantic_match, 4),
        rejection_reason=rejection_reason,
    )


def support_snapshot(signals: list[EvidenceSignal], limit: int = 3) -> SupportSnapshot:
    primary = [signal.memory_id for signal in signals if signal.role == "central" and not signal.rejection_reason][:limit]
    support = [signal.memory_id for signal in signals if signal.role == "support" and not signal.rejection_reason][:limit]
    rejected = [
        {
            "memory_id": signal.memory_id,
            "role": signal.role,
            "reason": signal.rejection_reason or "not_selected",
        }
        for signal in signals
        if signal.rejection_reason or signal.role in {"tangential", "distractor"}
    ][:limit]
    return SupportSnapshot(primary_evidence=primary, support_evidence=support, rejected_evidence=rejected)


def aggregate_out_of_base(signals: list[EvidenceSignal], calibration: EvidenceCalibration) -> float:
    if not signals:
        return 1.0
    selected = [signal for signal in signals if not signal.rejection_reason]
    active = selected or signals
    max_suspicion = max(signal.out_of_base_suspicion for signal in active)
    tangential_count = sum(1 for signal in active if signal.role in {"tangential", "distractor"})
    tangential_share = tangential_count / max(len(active), 1)
    best_score = max(signal.score for signal in active)
    suspicion = max_suspicion
    if tangential_share > calibration.max_tangential_share:
        suspicion = max(suspicion, 0.72)
    if best_score < calibration.weak_retrieval_score:
        suspicion = max(suspicion, 0.68)
    return round(min(suspicion, 1.0), 4)


def evaluate_support_snapshot(
    snapshot: SupportSnapshot,
    signals: list[EvidenceSignal],
    memories: list[MemoryItem],
    response_text: str,
    native_claims: list[LatticeClaim | dict[str, object]] | None = None,
) -> SupportEvaluation:
    signal_map = {signal.memory_id: signal for signal in signals}
    memory_map = {memory.memory_id: memory for memory in memories}
    response = normalize_text(response_text).lower()
    sections = _response_sections(response_text)
    central_response = sections["central"]
    notes: list[str] = []

    tangential_present = any(signal.role in {"tangential", "distractor"} for signal in signals)

    def support_ratio(memory_id: str, target_text: str) -> float:
        memory = memory_map.get(memory_id)
        if not memory:
            return 0.0
        target_text = normalize_text(target_text).lower()
        tokens = [token for token in tokenize(normalize_text(memory.content).lower()) if len(token) > 4]
        if not tokens:
            return 0.0
        target_tokens = [token for token in tokenize(target_text) if len(token) > 4]
        signal = signal_map.get(memory_id)
        weighted_tokens = set(tokens)
        overlap = sum(1 for token in weighted_tokens if token in target_text)
        memory_ratio = overlap / max(len(weighted_tokens), 1)
        target_ratio = overlap / max(len(set(target_tokens)), 1)
        ratio = memory_ratio * 0.78
        if signal:
            boost_gate = min(target_ratio / 0.60, 1.0)
            ratio += ((signal.target_coverage * 0.14) + (signal.intent_alignment * 0.08)) * boost_gate
        return min(ratio, 1.0)

    def best_section_ratio(memory_id: str, names: list[str]) -> float:
        return max((support_ratio(memory_id, sections[name]) for name in names if sections.get(name)), default=0.0)

    def strong_section_support(memory_id: str, names: list[str]) -> bool:
        memory = memory_map.get(memory_id)
        if not memory:
            return False
        memory_tokens = set(token for token in tokenize(normalize_text(memory.content).lower()) if len(token) > 4)
        for name in names:
            target_text = sections.get(name, "")
            target_tokens = set(token for token in tokenize(target_text) if len(token) > 4)
            if not target_tokens:
                continue
            overlap_count = len(memory_tokens & target_tokens)
            target_ratio = overlap_count / max(len(target_tokens), 1)
            if overlap_count >= 3 or target_ratio >= 0.60:
                return True
        return False

    def used(memory_id: str, target_text: str = response) -> bool:
        return support_ratio(memory_id, target_text) >= 0.22

    primary_used = any(best_section_ratio(memory_id, ["central", "definition", "difference"]) >= 0.22 for memory_id in snapshot.primary_evidence)
    support_used = any(used(memory_id) for memory_id in snapshot.support_evidence)
    rejected_used = any(best_section_ratio(str(item.get("memory_id", "")), ["central", "definition", "difference"]) >= 0.22 for item in snapshot.rejected_evidence)
    tangential_used = any(
        best_section_ratio(signal.memory_id, ["central", "definition", "difference"]) >= 0.22
        for signal in signals
        if signal.role in {"tangential", "distractor"}
    ) or rejected_used

    primary_scores = [signal_map[memory_id].score for memory_id in snapshot.primary_evidence if memory_id in signal_map]
    primary_grounding = max((best_section_ratio(memory_id, ["central", "definition", "difference"]) for memory_id in snapshot.primary_evidence), default=0.0)
    support_grounding = max((best_section_ratio(memory_id, ["central", "definition", "difference", "importance"]) for memory_id in snapshot.support_evidence), default=0.0)
    phrase_grounding = _phrase_grounding_rows(
        sections=sections,
        primary_ids=snapshot.primary_evidence,
        support_ids=snapshot.support_evidence,
        support_ratio=support_ratio,
    )
    lattice_section_grounding = _lattice_section_grounding(
        sections=sections,
        primary_ids=snapshot.primary_evidence,
        support_ids=snapshot.support_evidence,
        support_ratio=support_ratio,
    )
    explicit_claim_grounding = _explicit_claim_grounding(
        sections=sections,
        primary_ids=snapshot.primary_evidence,
        support_ids=snapshot.support_evidence,
        support_ratio=support_ratio,
        native_claims=native_claims,
    )
    native_claim_grounding = [
        row for row in explicit_claim_grounding
        if row.get("source") == "native_lattice"
    ]
    present_ids = [signal.memory_id for signal in signals]
    response_used_ids = [
        memory_id for memory_id in present_ids
        if used(memory_id)
    ]
    claim_used_ids = sorted(
        {
            str(row.get("winner_memory_id", ""))
            for row in explicit_claim_grounding
            if row.get("winner_memory_id") and float(row.get("best", 0.0) or 0.0) >= 0.18
        }
    )
    source_type_usage: dict[str, int] = {}
    for row in explicit_claim_grounding:
        source_kind = str(row.get("source_kind", "") or "unknown")
        if float(row.get("best", 0.0) or 0.0) >= 0.18:
            source_type_usage[source_kind] = source_type_usage.get(source_kind, 0) + 1
    primary_phrase_grounding = max((row["primary"] for row in phrase_grounding), default=0.0)
    support_phrase_grounding = max((row["support"] for row in phrase_grounding), default=0.0)
    primary_claim_grounding = max((row["primary"] for row in explicit_claim_grounding), default=0.0)
    support_claim_grounding = max((row["support"] for row in explicit_claim_grounding), default=0.0)
    primary_grounding = max(primary_grounding, primary_phrase_grounding)
    support_grounding = max(support_grounding, support_phrase_grounding)
    primary_grounding = max(primary_grounding, primary_claim_grounding)
    support_grounding = max(support_grounding, support_claim_grounding)
    if not snapshot.primary_evidence:
        primary_quality = "primary_weak"
        primary_value = 0.25
        notes.append("No primary evidence selected.")
    elif (
        primary_scores
        and max(primary_scores) >= 0.62
        and primary_used
        and primary_grounding >= 0.28
        and any(strong_section_support(memory_id, ["central", "definition", "difference"]) for memory_id in snapshot.primary_evidence)
    ):
        primary_quality = "primary_correct"
        primary_value = 1.0
    elif primary_scores and max(primary_scores) >= 0.45 and primary_grounding >= 0.16:
        primary_quality = "primary_weak"
        primary_value = 0.55
        notes.append("Primary evidence was present but weak or lightly used.")
    else:
        primary_quality = "primary_misleading"
        primary_value = 0.15
        notes.append("Primary evidence looked misleading or unsupported.")

    support_scores = [signal_map[memory_id].score for memory_id in snapshot.support_evidence if memory_id in signal_map]
    if support_scores and support_used:
        support_quality = "support_helpful"
        support_value = 0.85
    elif snapshot.support_evidence:
        support_quality = "support_unused_or_noise"
        support_value = 0.45
        notes.append("Support evidence was not clearly used.")
    else:
        support_quality = "support_unused_or_noise"
        support_value = 0.50

    if tangential_used:
        notes.append("Tangential evidence appears used in the response.")

    quality = max(min((primary_value * 0.70) + (support_value * 0.30) - (0.25 if tangential_used else 0.0), 1.0), 0.0)
    return SupportEvaluation(
        primary_evidence_quality=primary_quality,
        support_evidence_quality=support_quality,
        support_snapshot_quality=round(quality, 4),
        tangential_present=tangential_present,
        tangential_used=tangential_used,
        section_grounding={
            "primary": round(primary_grounding, 4),
            "support": round(support_grounding, 4),
            "central_length": float(len(central_response.split())),
            "phrase_primary": round(primary_phrase_grounding, 4),
            "phrase_support": round(support_phrase_grounding, 4),
        },
        phrase_grounding=phrase_grounding,
        lattice_section_grounding=lattice_section_grounding,
        explicit_claim_grounding=explicit_claim_grounding,
        native_claim_grounding=native_claim_grounding,
        evidence_usage={
            "present_memory_ids": present_ids,
            "response_used_memory_ids": response_used_ids,
            "claim_used_memory_ids": claim_used_ids,
            "present_count": len(present_ids),
            "response_used_count": len(response_used_ids),
            "claim_used_count": len(claim_used_ids),
            "source_type_usage": source_type_usage,
        },
        notes=notes,
    )


def _phrase_grounding_rows(
    sections: dict[str, str],
    primary_ids: list[str],
    support_ids: list[str],
    support_ratio,
) -> list[dict[str, object]]:
    candidates: list[tuple[str, str]] = []
    for section in ["central", "definition", "difference", "importance"]:
        text = sections.get(section, "")
        if not text:
            continue
        phrases = sentence_split(text) or [text]
        for phrase in phrases[:3]:
            normalized = normalize_text(phrase)
            tokens = [token for token in tokenize(normalized) if len(token) > 4]
            if len(tokens) < 3:
                continue
            candidates.append((section, normalized))
    rows: list[dict[str, object]] = []
    seen: set[str] = set()
    for section, phrase in candidates[:6]:
        key = phrase.lower()
        if key in seen:
            continue
        seen.add(key)
        primary_score = max((support_ratio(memory_id, phrase) for memory_id in primary_ids), default=0.0)
        support_score = max((support_ratio(memory_id, phrase) for memory_id in support_ids), default=0.0)
        rows.append(
            {
                "section": section,
                "phrase": phrase[:160],
                "primary": round(primary_score, 4),
                "support": round(support_score, 4),
                "best": round(max(primary_score, support_score), 4),
                "winner": "primary" if primary_score >= support_score else "support",
            }
        )
    return rows


def _lattice_section_grounding(
    sections: dict[str, str],
    primary_ids: list[str],
    support_ids: list[str],
    support_ratio,
) -> dict[str, dict[str, object]]:
    result: dict[str, dict[str, object]] = {}
    for section in ["definition", "key_difference", "importance", "example", "takeaway", "steps"]:
        text = sections.get(section, "")
        if not text:
            continue
        primary_score = max((support_ratio(memory_id, text) for memory_id in primary_ids), default=0.0)
        support_score = max((support_ratio(memory_id, text) for memory_id in support_ids), default=0.0)
        result[section] = {
            "primary": round(primary_score, 4),
            "support": round(support_score, 4),
            "best": round(max(primary_score, support_score), 4),
            "winner": "primary" if primary_score >= support_score else "support",
            "token_count": len(tokenize(text)),
        }
    return result


def _explicit_claim_grounding(
    sections: dict[str, str],
    primary_ids: list[str],
    support_ids: list[str],
    support_ratio,
    native_claims: list[LatticeClaim | dict[str, object]] | None = None,
) -> list[dict[str, object]]:
    claim_sources: list[dict[str, object]] = []
    if native_claims:
        for claim in native_claims:
            if isinstance(claim, LatticeClaim):
                payload = claim.to_dict()
            elif isinstance(claim, dict):
                payload = claim
            else:
                continue
            claim_sources.append(
                {
                    "claim_type": str(payload.get("claim_type", "native_claim")),
                    "text": str(payload.get("text", "")),
                    "section": str(payload.get("section", "")),
                    "memory_ids": payload.get("memory_ids", []),
                    "source": str(payload.get("source", "native_lattice")),
                    "claim_id": str(payload.get("claim_id", "")),
                    "source_id": str(payload.get("source_id", "")),
                    "source_kind": str(payload.get("source_kind", "")),
                    "source_subkind": str(payload.get("source_subkind", "")),
                    "project_name": str(payload.get("project_name", "")),
                    "path_ref": str(payload.get("path_ref", "")),
                    "provenance": payload.get("provenance", {}),
                }
            )
    else:
        for claim_type, text in [
            ("definition_claim", sections.get("definition", "")),
            ("key_difference_claim", sections.get("key_difference", "") or sections.get("difference", "")),
            ("importance_claim", sections.get("importance", "")),
            ("example_claim", sections.get("example", "")),
            ("takeaway_claim", sections.get("takeaway", "")),
            ("mechanism_claim", sections.get("steps", "")),
        ]:
            claim_sources.append(
                {
                    "claim_type": claim_type,
                    "text": text,
                    "section": "",
                    "memory_ids": [],
                    "source": "response_inferred",
                    "claim_id": "",
                    "source_id": "",
                    "source_kind": "",
                    "source_subkind": "",
                    "project_name": "",
                    "path_ref": "",
                    "provenance": {},
                }
            )
    claims: list[dict[str, object]] = []
    for source in claim_sources:
        claim_type = str(source.get("claim_type", "claim"))
        text = str(source.get("text", ""))
        if not text:
            continue
        sentences = sentence_split(text) or [text]
        for sentence in sentences[:2]:
            normalized = normalize_text(sentence)
            tokens = [token for token in tokenize(normalized) if len(token) > 4]
            if len(tokens) < 3:
                continue
            primary_pairs = [(memory_id, support_ratio(memory_id, normalized)) for memory_id in primary_ids]
            support_pairs = [(memory_id, support_ratio(memory_id, normalized)) for memory_id in support_ids]
            primary_memory_id, primary_score = max(primary_pairs, key=lambda item: item[1], default=("", 0.0))
            support_memory_id, support_score = max(support_pairs, key=lambda item: item[1], default=("", 0.0))
            winner = "primary" if primary_score >= support_score else "support"
            winner_memory_id = primary_memory_id if winner == "primary" else support_memory_id
            claims.append(
                {
                    "claim_type": claim_type,
                    "claim_id": str(source.get("claim_id", "")),
                    "claim": normalized[:180],
                    "section": str(source.get("section", "")),
                    "primary": round(primary_score, 4),
                    "support": round(support_score, 4),
                    "best": round(max(primary_score, support_score), 4),
                    "winner": winner,
                    "winner_memory_id": winner_memory_id,
                    "primary_memory_id": primary_memory_id,
                    "support_memory_id": support_memory_id,
                    "native_memory_ids": list(source.get("memory_ids", [])) if isinstance(source.get("memory_ids", []), list) else [],
                    "source": str(source.get("source", "response_inferred")),
                    "source_id": str(source.get("source_id", "")),
                    "source_kind": str(source.get("source_kind", "")),
                    "source_subkind": str(source.get("source_subkind", "")),
                    "project_name": str(source.get("project_name", "")),
                    "path_ref": str(source.get("path_ref", "")),
                    "provenance": source.get("provenance", {}) if isinstance(source.get("provenance", {}), dict) else {},
                }
            )
            break
    return claims[:8]


def _response_sections(response: str) -> dict[str, str]:
    lines = [line.strip() for line in response.splitlines() if line.strip()]
    if not lines:
        return {
            "central": response,
            "definition": response,
            "difference": "",
            "key_difference": "",
            "importance": "",
            "example": "",
            "takeaway": "",
            "steps": "",
        }
    content_lines = [
        line for line in lines
        if not line.lower().startswith(("nota de evidencia", "paso ", "ejemplo:", "por qu"))
    ]
    sections = {
        "central": " ".join(content_lines[:2] or lines[:2]),
        "definition": "",
        "difference": "",
        "key_difference": "",
        "importance": "",
        "example": "",
        "takeaway": "",
        "steps": "",
    }
    for line in lines:
        lowered = line.lower()
        if lowered.startswith(("respuesta sintetizada", "respuesta comparativa", "respuesta explicativa")):
            continue
        if lowered.startswith("diferencia clave:"):
            sections["difference"] += " " + line
            sections["key_difference"] += " " + line
        elif lowered.startswith("por qu"):
            sections["importance"] += " " + line
        elif lowered.startswith("ejemplo:"):
            sections["example"] += " " + line
        elif lowered.startswith("resumen operativo:"):
            sections["takeaway"] += " " + line
        elif lowered.startswith("paso "):
            sections["steps"] += " " + line
        elif not lowered.startswith(("nota de evidencia", "paso ")):
            sections["definition"] += " " + line
    for key, value in list(sections.items()):
        sections[key] = normalize_text(value)
    return sections
