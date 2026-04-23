from __future__ import annotations

from mythos_core.prism.consistency import score_consistency
from mythos_core.prism.cost_model import cost_efficiency, estimate_cost
from mythos_core.shared.evidence import evaluate_support_snapshot
from mythos_core.shared.query_analysis import analyze_query, section_keywords
from mythos_core.shared.types import CognitivePlan, EvaluationReport, EvidenceContext, HabitPattern, LatticeClaim, MemoryItem
from mythos_core.shared.utils import normalize_text, tokenize


SECTION_MARKERS = ["explicación breve:", "por qué importa:", "diferencia clave:", "ejemplo:", "idea complementaria:"]
TANGENTIAL_TERMS = {"banana", "bananas", "weather", "recipe", "football", "streaming service", "public library"}


def _section_relevance_bonus(query: str, response_text: str) -> tuple[float, list[str]]:
    profile = analyze_query(query)
    issues: list[str] = []
    bonus = 0.0
    lowered = response_text.lower()

    if any(marker in lowered for marker in SECTION_MARKERS):
        bonus += 0.03

    target_tokens = [token for phrase in profile.target_phrases for token in tokenize(phrase) if len(token) > 2]
    if target_tokens and any(token in lowered for token in target_tokens):
        bonus += 0.03

    if "por qué importa:" in lowered:
        importance_text = lowered.split("por qué importa:", 1)[1].split("\n", 1)[0]
        importance_tokens = section_keywords(profile, "importance")
        overlap = sum(1 for token in importance_tokens if token in importance_text)
        if overlap == 0:
            issues.append("importance_section_low_relevance")
            bonus -= 0.03
        elif overlap >= 2:
            bonus += 0.04

    if profile.intent == "comparison" and "diferencia clave:" in lowered:
        diff_text = lowered.split("diferencia clave:", 1)[1].split("\n", 1)[0]
        if any(token in diff_text for token in ["diferencia", "clave", "misma", "pública", "privada", "blocks", "keystream"]):
            bonus += 0.03

    return bonus, issues


def evaluate_response(
    query: str,
    response_text: str,
    plan: CognitivePlan,
    memories: list[MemoryItem],
    habits: list[HabitPattern],
    evidence_context: EvidenceContext | None = None,
    native_claims: list[LatticeClaim | dict[str, object]] | None = None,
) -> EvaluationReport:
    issues: list[str] = []
    quality = min(len(response_text.strip()) / 250.0, 1.0)
    if memories:
        quality = min(quality + 0.15, 1.0)

    profile = analyze_query(query)
    lowered = response_text.lower()
    structure_bonus = 0.0
    if profile.intent in {"definition", "mechanism", "comparison", "explanation"}:
        if "\n" in response_text:
            structure_bonus += 0.05
        if any(marker in lowered for marker in SECTION_MARKERS):
            structure_bonus += 0.05
    quality = min(quality + structure_bonus, 1.0)

    section_bonus, section_issues = _section_relevance_bonus(query, response_text)
    quality = min(max(quality + section_bonus, 0.0), 1.0)
    issues.extend(section_issues)

    consistency_score, consistency_issues = score_consistency(response_text)
    issues.extend(consistency_issues)

    retrieval_relevance = 0.0
    if memories:
        retrieval_relevance = min(sum(memory.gravity_score for memory in memories) / max(len(memories), 1), 1.0)

    caution_markers = ["nota de evidencia", "parcial", "conflict", "insuficiente", "provisional", "cauta"]
    has_caution = any(marker in lowered for marker in caution_markers)
    has_evidence_note = "nota de evidencia" in lowered
    mentions_conflict = any(marker in lowered for marker in ["conflict", "conflictivas"])
    mentions_insufficient = any(marker in lowered for marker in ["insuficiente", "provisional", "out of base"])
    epistemic_caution = 0.75
    caution_groundedness = 0.70
    if retrieval_relevance < 0.35:
        epistemic_caution = 1.0 if has_caution else 0.35
        caution_groundedness = 0.85 if has_evidence_note and mentions_insufficient else 0.40
        if not has_caution:
            issues.append("overconfident_with_weak_retrieval")
    elif any(marker in lowered for marker in ["conflict", "conflictivas"]):
        epistemic_caution = 1.0 if has_caution else 0.45
        caution_groundedness = 0.90 if has_evidence_note and mentions_conflict else 0.45
    elif has_caution:
        epistemic_caution = 0.90
        caution_groundedness = 0.75 if has_evidence_note else 0.50

    if has_caution and not has_evidence_note:
        issues.append("cosmetic_caution_without_evidence_note")
    if has_evidence_note and retrieval_relevance >= 0.35:
        caution_groundedness = max(caution_groundedness, 0.75)

    response_tokens = tokenize(normalize_text(response_text))
    uncertainty_markers = sum(
        lowered.count(marker)
        for marker in ["parcial", "provisional", "insuficiente", "conflict", "cauta", "evidencia"]
    )
    uncertainty_verbosity = min((len(response_tokens) / 180.0) * (uncertainty_markers / 4.0), 1.0)
    memory_text = " ".join(normalize_text(memory.content).lower() for memory in memories)
    tangential_contamination = 1.0 if any(term in memory_text or term in lowered for term in TANGENTIAL_TERMS) else 0.0
    support_eval = None
    if evidence_context:
        support_eval = evaluate_support_snapshot(
            evidence_context.support_snapshot,
            evidence_context.signals,
            memories,
            response_text,
            native_claims=native_claims,
        )
        tangential_contamination = 1.0 if support_eval.tangential_present else tangential_contamination
    used_tangential_contamination = 1.0 if support_eval and support_eval.tangential_used else 0.0
    primary_evidence_quality = 0.0
    support_snapshot_quality = 0.0
    if support_eval:
        support_snapshot_quality = support_eval.support_snapshot_quality
        primary_evidence_quality = {
            "primary_correct": 1.0,
            "primary_weak": 0.55,
            "primary_misleading": 0.15,
            "unknown": 0.0,
        }.get(support_eval.primary_evidence_quality, 0.0)
    unsupported_confidence = 0.0
    if retrieval_relevance < 0.35 and not has_caution:
        unsupported_confidence = 1.0
    elif retrieval_relevance < 0.35 and caution_groundedness < 0.70:
        unsupported_confidence = 0.65

    if tangential_contamination and caution_groundedness < 0.70:
        issues.append("tangential_contamination_without_grounded_caution")
    if used_tangential_contamination:
        issues.append("used_tangential_evidence")
    if uncertainty_verbosity > 0.65 and retrieval_relevance < 0.25:
        issues.append("over_verbose_uncertainty")
    if unsupported_confidence >= 0.65:
        issues.append("unsupported_confidence")

    adaptation_recommendations: list[dict[str, object]] = []
    if support_eval:
        if support_eval.primary_evidence_quality == "primary_correct":
            for memory_id in evidence_context.support_snapshot.primary_evidence:
                adaptation_recommendations.append(
                    {"action": "reinforce_memory", "memory_id": memory_id, "reason": "primary_evidence_supported_response"}
                )
        elif support_eval.primary_evidence_quality in {"primary_weak", "primary_misleading"}:
            for memory_id in evidence_context.support_snapshot.primary_evidence:
                adaptation_recommendations.append(
                    {"action": "degrade_memory", "memory_id": memory_id, "reason": support_eval.primary_evidence_quality}
                )
        if evidence_context.contradiction.has_conflict:
            adaptation_recommendations.append({"action": "flag_conflict", "reason": "evidence_context_conflict"})
        if evidence_context.out_of_base_suspicion >= 0.65:
            adaptation_recommendations.append({"action": "mark_out_of_base", "reason": "evidence_context_out_of_base"})

    adaptation_signal_quality = 0.0
    if support_eval:
        useful_actions = sum(
            1 for item in adaptation_recommendations
            if item.get("action") in {"reinforce_memory", "degrade_memory", "flag_conflict", "mark_out_of_base"}
        )
        adaptation_signal_quality = min((useful_actions / max(len(adaptation_recommendations), 1)) if adaptation_recommendations else 0.65, 1.0)
    section_primary_grounding = support_eval.section_grounding.get("primary", 0.0) if support_eval else 0.0
    phrase_grounding_quality = 0.0
    if support_eval and support_eval.phrase_grounding:
        phrase_grounding_quality = max(float(row.get("best", 0.0)) for row in support_eval.phrase_grounding)
    lattice_section_grounding_quality = 0.0
    if support_eval and support_eval.lattice_section_grounding:
        lattice_section_grounding_quality = sum(
            float(row.get("best", 0.0)) for row in support_eval.lattice_section_grounding.values()
        ) / max(len(support_eval.lattice_section_grounding), 1)
    explicit_claim_grounding_quality = 0.0
    if support_eval and support_eval.explicit_claim_grounding:
        explicit_claim_grounding_quality = sum(
            float(row.get("best", 0.0)) for row in support_eval.explicit_claim_grounding
        ) / max(len(support_eval.explicit_claim_grounding), 1)
    native_claim_grounding_quality = explicit_claim_grounding_quality
    if support_eval and support_eval.native_claim_grounding:
        native_claim_grounding_quality = sum(
            float(row.get("best", 0.0)) for row in support_eval.native_claim_grounding
        ) / max(len(support_eval.native_claim_grounding), 1)
    primary_support_grounding = max(
        primary_evidence_quality * max(support_snapshot_quality, 0.1),
        section_primary_grounding,
        phrase_grounding_quality,
        lattice_section_grounding_quality,
        explicit_claim_grounding_quality,
        native_claim_grounding_quality,
    )
    tangential_usage_severity = used_tangential_contamination * max(0.25, 1.0 - caution_groundedness)
    adjustment_readiness = min(
        (adaptation_signal_quality * 0.45)
        + (support_snapshot_quality * 0.25)
        + (epistemic_caution * 0.15)
        + ((1.0 - unsupported_confidence) * 0.15),
        1.0,
    )
    consolidation_readiness = min(
        (adjustment_readiness * 0.45)
        + (primary_support_grounding * 0.25)
        + ((1.0 - tangential_usage_severity) * 0.15)
        + ((1.0 - unsupported_confidence) * 0.15),
        1.0,
    )
    reversible_governance_quality = 0.75
    if adaptation_recommendations:
        actionable = sum(1 for item in adaptation_recommendations if item.get("action") in {"reinforce_memory", "degrade_memory", "flag_conflict", "mark_out_of_base"})
        reversible_governance_quality = min(0.55 + (actionable / max(len(adaptation_recommendations), 1)) * 0.35, 1.0)
    conflict_response_discipline = 0.75
    if evidence_context and evidence_context.contradiction.has_conflict:
        conflict_response_discipline = 1.0 if mentions_conflict and has_evidence_note else 0.35
        if conflict_response_discipline < 0.50:
            issues.append("conflict_without_response_discipline")
    memory_inspection_quality = 0.75
    conflict_pair_governance = 0.75
    if evidence_context and evidence_context.contradiction.has_conflict:
        conflict_pair_governance = min(0.55 + evidence_context.contradiction.conflict_strength * 0.45, 1.0)
    batch_consolidation_readiness = min(
        (consolidation_readiness * 0.50)
        + (reversible_governance_quality * 0.25)
        + (conflict_pair_governance * 0.15)
        + (lattice_section_grounding_quality * 0.10),
        1.0,
    )
    human_review_readiness = min(
        (batch_consolidation_readiness * 0.45)
        + (memory_inspection_quality * 0.25)
        + (reversible_governance_quality * 0.20)
        + (explicit_claim_grounding_quality * 0.10),
        1.0,
    )
    conflict_pair_response_alignment = conflict_response_discipline
    if evidence_context and evidence_context.contradiction.conflict_pairs:
        conflict_pair_response_alignment = 1.0 if mentions_conflict and has_evidence_note else 0.40
    adaptation_history_hygiene = 0.78
    if support_eval and support_eval.explicit_claim_grounding:
        adaptation_history_hygiene = min(adaptation_history_hygiene + 0.07, 1.0)
    review_queue_quality = min((human_review_readiness * 0.55) + (batch_consolidation_readiness * 0.25) + 0.20, 1.0)
    versioned_policy_governance = min(0.72 + (batch_consolidation_readiness * 0.18) + (conflict_pair_governance * 0.10), 1.0)
    if native_claims:
        native_claim_grounding_quality = max(native_claim_grounding_quality, explicit_claim_grounding_quality)
    claim_based_consolidation_readiness = min(
        (consolidation_readiness * 0.40)
        + (native_claim_grounding_quality * 0.30)
        + (explicit_claim_grounding_quality * 0.15)
        + (adaptation_signal_quality * 0.15),
        1.0,
    )
    claim_payloads = [
        claim.to_dict() if isinstance(claim, LatticeClaim) else claim
        for claim in (native_claims or [])
        if isinstance(claim, (LatticeClaim, dict))
    ]
    provenance_claims = [
        claim for claim in claim_payloads
        if claim.get("source_id") or claim.get("source_kind") or claim.get("provenance")
    ]
    study_source_quality = 0.55
    if provenance_claims:
        source_kinds = {str(claim.get("source_kind", "")) for claim in provenance_claims}
        weighted = 0.58
        if "doc" in source_kinds:
            weighted += 0.12
        if "repo" in source_kinds or "file" in source_kinds:
            weighted += 0.06
        if "example" in source_kinds:
            weighted -= 0.08
        study_source_quality = min(max(weighted, 0.0), 1.0)
    claim_provenance_quality = 0.55
    if claim_payloads:
        claim_provenance_quality = len(provenance_claims) / max(len(claim_payloads), 1)
    source_type_conflict_governance = conflict_pair_governance
    if support_eval and support_eval.evidence_usage.get("source_type_usage"):
        source_type_conflict_governance = min(source_type_conflict_governance + 0.05, 1.0)
    study_review_queue_quality = min((review_queue_quality * 0.55) + (claim_provenance_quality * 0.25) + 0.20, 1.0)
    usage = support_eval.evidence_usage if support_eval else {}
    present_count = float(usage.get("present_count", len(memories)) or 0.0)
    response_used_count = float(usage.get("response_used_count", 0.0) or 0.0)
    claim_used_count = float(usage.get("claim_used_count", 0.0) or 0.0)
    evidence_usage_separation_quality = 0.55
    if present_count > 0:
        evidence_usage_separation_quality = min(
            0.35
            + (min(response_used_count / present_count, 1.0) * 0.25)
            + (min(claim_used_count / present_count, 1.0) * 0.25)
            + (0.15 if support_eval and support_eval.evidence_usage else 0.0),
            1.0,
        )
    provenance_grounding_quality = min(
        (native_claim_grounding_quality * 0.45)
        + (claim_provenance_quality * 0.30)
        + (evidence_usage_separation_quality * 0.25),
        1.0,
    )
    study_memories = [
        memory for memory in memories
        if (memory.source_ref and str(memory.source_ref).startswith("study:"))
        or any(str(tag).startswith("study:") for tag in memory.semantic_tags)
    ]
    approved_study_memories = [
        memory for memory in study_memories
        if "study:approved" in memory.semantic_tags
    ]
    study_review_decision_quality = 0.55
    if provenance_claims:
        study_review_decision_quality = 0.78
    if approved_study_memories:
        study_review_decision_quality = min(study_review_decision_quality + 0.10, 1.0)
    approved_claim_ingestion_readiness = 0.50
    if provenance_claims:
        approved_claim_ingestion_readiness += 0.18
    if approved_study_memories:
        approved_claim_ingestion_readiness += 0.20
    if support_eval and support_eval.evidence_usage.get("claim_used_memory_ids"):
        approved_claim_ingestion_readiness += 0.08
    approved_claim_ingestion_readiness = min(approved_claim_ingestion_readiness, 1.0)
    source_type_evidence_discipline = source_type_conflict_governance
    if support_eval and support_eval.evidence_usage.get("source_type_usage"):
        source_type_evidence_discipline = min(source_type_evidence_discipline + 0.08, 1.0)
    if any("study:source_conflict" in memory.semantic_tags for memory in memories):
        source_type_evidence_discipline = max(source_type_evidence_discipline, 0.72 if has_evidence_note or mentions_conflict else 0.48)
        if not (has_evidence_note or mentions_conflict):
            issues.append("study_source_conflict_without_response_discipline")
    study_provenance_memory_quality = 0.55
    if study_memories:
        with_provenance = sum(
            1 for memory in study_memories
            if memory.source_ref and str(memory.source_ref).startswith("study:")
            and any(str(tag).startswith("study:claim:") for tag in memory.semantic_tags)
        )
        study_provenance_memory_quality = with_provenance / max(len(study_memories), 1)
    study_export_auditability = min(
        0.55
        + (0.15 if provenance_claims else 0.0)
        + (0.15 if approved_study_memories else 0.0)
        + (0.10 if support_eval and support_eval.evidence_usage else 0.0),
        1.0,
    )
    local_repo_claims = [
        claim for claim in provenance_claims
        if isinstance(claim.get("provenance", {}), dict) and claim.get("provenance", {}).get("local_repo_path")
    ]
    local_repo_study_governance = 0.55
    if local_repo_claims:
        local_repo_study_governance = 0.82
    if any("study:approved" in memory.semantic_tags for memory in study_memories):
        local_repo_study_governance = min(local_repo_study_governance + 0.08, 1.0)
    license_claims = [
        claim for claim in provenance_claims
        if isinstance(claim.get("provenance", {}), dict) and claim.get("provenance", {}).get("license")
    ]
    license_awareness_quality = 0.55
    if provenance_claims:
        license_awareness_quality = 0.55 + (0.35 * (len(license_claims) / max(len(provenance_claims), 1)))
    if any("study:license:unknown" in memory.semantic_tags for memory in study_memories):
        license_awareness_quality = min(license_awareness_quality, 0.68)
    tombstoned_memories = [memory for memory in study_memories if "study:tombstoned" in memory.semantic_tags]
    study_memory_reversibility = 0.55
    if approved_study_memories:
        study_memory_reversibility = 0.76
    if tombstoned_memories:
        study_memory_reversibility = 0.9
    human_audit_report_quality = min(study_export_auditability + (0.08 if provenance_claims else 0.0), 1.0)
    language_aware_claim_extraction = 0.55
    if any(str(claim.get("claim_type", "")).startswith(("code", "test", "config")) for claim in claim_payloads):
        language_aware_claim_extraction = 0.82
    source_conflict_contract_richness = source_type_conflict_governance
    if any("study:source_conflict" in memory.semantic_tags for memory in study_memories):
        source_conflict_contract_richness = max(source_conflict_contract_richness, 0.74 if has_evidence_note or mentions_conflict else 0.58)

    multi_repo_governance_quality = 0.55
    if any(isinstance(claim.get("provenance", {}), dict) and claim.get("provenance", {}).get("local_repo_path") for claim in claim_payloads):
        multi_repo_governance_quality = 0.78
    project_names = {str(claim.get("project_name", "")) for claim in claim_payloads if isinstance(claim, dict) and claim.get("project_name")}
    if len(project_names) > 1:
        multi_repo_governance_quality = max(multi_repo_governance_quality, 0.86)

    decision_file_auditability = 0.55
    if any(isinstance(claim.get("provenance", {}), dict) and claim.get("provenance", {}).get("queue_token") for claim in claim_payloads):
        decision_file_auditability = 0.72
    if approved_study_memories:
        decision_file_auditability = max(decision_file_auditability, 0.78)

    batch_tombstone_reversibility = 0.55
    if tombstoned_memories:
        batch_tombstone_reversibility = 0.85
    elif approved_study_memories:
        batch_tombstone_reversibility = 0.70

    study_snapshot_diff_quality = min(study_export_auditability + (0.10 if approved_study_memories else 0.0), 1.0)
    language_extraction_precision = language_aware_claim_extraction
    source_conflict_bridge_quality = source_conflict_contract_richness
    if any(str(tag).startswith("study:global_conflict:") for memory in study_memories for tag in memory.semantic_tags):
        source_conflict_bridge_quality = max(source_conflict_bridge_quality, 0.82)

    project_budget_claims = [
        claim for claim in claim_payloads
        if isinstance(claim.get("provenance", {}), dict)
        and (
            claim.get("provenance", {}).get("project_budget")
            or claim.get("provenance", {}).get("cycle_id")
        )
    ]
    project_budget_memories = [
        memory for memory in study_memories
        if any(str(tag).startswith("study:project:") for tag in memory.semantic_tags)
        and (
            any(str(tag).startswith("study:cycle:") for tag in memory.semantic_tags)
            or any(str(tag).startswith("study:claim:") for tag in memory.semantic_tags)
        )
    ]
    project_budget_governance = 0.55
    if project_budget_claims:
        project_budget_governance = 0.82
    if project_budget_memories:
        project_budget_governance = max(project_budget_governance, 0.78)

    retrieval_impact_audit_quality = 0.55
    if study_memories and support_eval and support_eval.evidence_usage:
        retrieval_impact_audit_quality = 0.74
    if any(
        isinstance(claim.get("provenance", {}), dict)
        and claim.get("provenance", {}).get("risk_preview")
        for claim in claim_payloads
    ):
        retrieval_impact_audit_quality = max(retrieval_impact_audit_quality, 0.82)

    governance_cycle_traceability = 0.55
    cycle_claims = [
        claim for claim in claim_payloads
        if isinstance(claim.get("provenance", {}), dict)
        and claim.get("provenance", {}).get("cycle_id")
    ]
    if cycle_claims:
        governance_cycle_traceability = 0.84
    if any(str(tag).startswith("study:cycle:") for memory in study_memories for tag in memory.semantic_tags):
        governance_cycle_traceability = max(governance_cycle_traceability, 0.78)

    license_budget_discipline = license_awareness_quality
    if project_budget_claims and license_claims:
        license_budget_discipline = max(license_budget_discipline, 0.82)
    if any("study:license:unknown" in memory.semantic_tags for memory in study_memories):
        license_budget_discipline = min(license_budget_discipline, 0.68)

    prechange_risk_signal_quality = 0.55
    if any(
        isinstance(claim.get("provenance", {}), dict)
        and claim.get("provenance", {}).get("risk_preview")
        for claim in claim_payloads
    ):
        prechange_risk_signal_quality = 0.82
    elif tombstoned_memories or approved_study_memories:
        prechange_risk_signal_quality = 0.72

    project_diff_auditability = max(study_snapshot_diff_quality, 0.55)
    if project_budget_claims or len(project_names) > 1:
        project_diff_auditability = max(project_diff_auditability, 0.80)

    cycle_payloads = [
        claim.get("provenance", {})
        for claim in claim_payloads
        if isinstance(claim, dict) and isinstance(claim.get("provenance", {}), dict)
    ]
    cycle_state_governance = 0.55
    if any(payload.get("cycle_state") or payload.get("cycle_status") for payload in cycle_payloads):
        cycle_state_governance = 0.84
    elif cycle_claims:
        cycle_state_governance = 0.74

    cycle_accumulation_quality = 0.55
    if any(payload.get("cycle_summary") or payload.get("cycle_counters") for payload in cycle_payloads):
        cycle_accumulation_quality = 0.84
    elif governance_cycle_traceability >= 0.7 and project_budget_governance >= 0.7:
        cycle_accumulation_quality = 0.72

    retrieval_before_after_audit_quality = max(retrieval_impact_audit_quality, 0.55)
    if any(payload.get("before_after_audit") or payload.get("retrieval_before_after") for payload in cycle_payloads):
        retrieval_before_after_audit_quality = 0.86

    budget_override_auditability = 0.55
    if any(payload.get("budget_override") or payload.get("budget_overrides") for payload in cycle_payloads):
        budget_override_auditability = 0.84
    elif "_active_overrides" in {str(payload.get("budget_version", "")) for payload in cycle_payloads}:
        budget_override_auditability = 0.70

    human_cycle_review_readiness = max(human_review_readiness, 0.55)
    if any(payload.get("cycle_review") or payload.get("review_cycle") for payload in cycle_payloads):
        human_cycle_review_readiness = 0.84
    elif cycle_claims and review_queue_quality >= 0.4:
        human_cycle_review_readiness = max(human_cycle_review_readiness, 0.72)

    cycle_diff_human_quality = max(project_diff_auditability, 0.55)
    if any(payload.get("cycle_diff_report") or payload.get("human_cycle_diff") for payload in cycle_payloads):
        cycle_diff_human_quality = 0.86

    cycle_closure_guardrail_quality = max(cycle_state_governance, 0.55)
    if any(payload.get("closure_guardrails") or payload.get("guardrails") for payload in cycle_payloads):
        cycle_closure_guardrail_quality = 0.86

    override_lifecycle_hygiene = max(budget_override_auditability, 0.55)
    if any(payload.get("override_lifecycle") or payload.get("override_status") for payload in cycle_payloads):
        override_lifecycle_hygiene = 0.86

    project_query_history_quality = max(retrieval_before_after_audit_quality, 0.55)
    if any(payload.get("project_query_history") or payload.get("recorded_by") for payload in cycle_payloads):
        project_query_history_quality = 0.86

    claim_source_diff_human_quality = max(cycle_diff_human_quality, 0.55)
    if any(payload.get("claim_source_diff") or payload.get("claim_source_human_diff") for payload in cycle_payloads):
        claim_source_diff_human_quality = 0.86

    cycle_tags = {str(tag) for memory in study_memories for tag in memory.semantic_tags if str(tag).startswith("study:cycle_")}
    cycle_aware_retrieval_discipline = 0.55
    if any(tag.startswith("study:cycle_state:closed") for tag in cycle_tags):
        cycle_aware_retrieval_discipline = 0.82
    if any(tag.startswith("study:cycle_state:archived") for tag in cycle_tags):
        cycle_aware_retrieval_discipline = 0.84 if has_caution or has_evidence_note else 0.52
    if "study:cycle_pending_review" in cycle_tags or "study:cycle_risk:high" in cycle_tags:
        cycle_aware_retrieval_discipline = 0.86 if has_caution or has_evidence_note else 0.48

    cycle_governance_response_alignment = 0.55
    if "study_cycle_governance_caution" in (evidence_context.contradiction.conflicts if evidence_context else []):
        cycle_governance_response_alignment = 0.86 if has_caution or "ciclo" in lowered or "governance" in lowered else 0.48
    elif any(tag.startswith("study:cycle_state:closed") for tag in cycle_tags):
        cycle_governance_response_alignment = 0.78

    configurable_guardrail_governance = max(cycle_closure_guardrail_quality, 0.55)
    if any(
        payload.get("guardrail_policy")
        or (
            isinstance(payload.get("closure_guardrails", {}), dict)
            and isinstance(payload.get("closure_guardrails", {}).get("policy", {}), dict)
            and payload.get("closure_guardrails", {}).get("policy", {}).get("require_bypass_if_pending_reviews") is not None
        )
        for payload in cycle_payloads
    ):
        configurable_guardrail_governance = 0.88

    override_cleanup_operability = max(override_lifecycle_hygiene, 0.55)
    if any(payload.get("override_cleanup_preview") or payload.get("override_cleanup_candidates") for payload in cycle_payloads):
        override_cleanup_operability = 0.86

    canonical_query_audit_quality = max(project_query_history_quality, 0.55)
    if any(payload.get("canonical_query_sets") or payload.get("query_set") or payload.get("query_set_run") for payload in cycle_payloads):
        canonical_query_audit_quality = 0.86

    filtered_human_diff_quality = max(claim_source_diff_human_quality, 0.55)
    if any(
        payload.get("filtered_human_diff")
        or (
            isinstance(payload.get("claim_source_diff", {}), dict)
            and isinstance(payload.get("claim_source_diff", {}).get("filters", {}), dict)
            and any(payload.get("claim_source_diff", {}).get("filters", {}).values())
        )
        for payload in cycle_payloads
    ):
        filtered_human_diff_quality = 0.86

    cycle_state_policy_discipline = max(cycle_aware_retrieval_discipline, 0.55)
    if any(tag.startswith("study:cycle_state:archived") for tag in cycle_tags):
        cycle_state_policy_discipline = 0.86 if has_caution or has_evidence_note else 0.50
    elif any(tag.startswith("study:cycle_state:closed") for tag in cycle_tags):
        cycle_state_policy_discipline = max(cycle_state_policy_discipline, 0.82)

    decision_file_export_quality = max(decision_file_auditability, 0.55)
    if any(payload.get("decision_file_export") or payload.get("decision_file_exports") or payload.get("generated_decision_files") for payload in cycle_payloads):
        decision_file_export_quality = 0.86

    decision_file_roundtrip_quality = max(decision_file_export_quality, 0.55)
    if any(
        payload.get("decision_file_roundtrip")
        or payload.get("decision_file_apply")
        or payload.get("decision_file_applications")
        for payload in cycle_payloads
    ):
        decision_file_roundtrip_quality = 0.88

    decision_validation_quality = max(decision_file_export_quality, 0.55)
    if any(
        payload.get("decision_file_validation")
        or payload.get("validation_errors") is not None
        or payload.get("validation")
        for payload in cycle_payloads
    ):
        decision_validation_quality = 0.86

    query_profile_audit_quality = max(canonical_query_audit_quality, 0.55)
    if any(
        payload.get("query_profile")
        or payload.get("query_set_profile")
        or payload.get("sampled_query_history")
        or payload.get("query_set_runs")
        for payload in cycle_payloads
    ):
        query_profile_audit_quality = 0.86

    cleanup_impact_preview_quality = max(override_cleanup_operability, 0.55)
    if any(
        payload.get("cleanup_impact_preview")
        or (
            isinstance(payload.get("override_cleanup_preview", {}), dict)
            and payload.get("override_cleanup_preview", {}).get("impact_preview")
        )
        for payload in cycle_payloads
    ):
        cleanup_impact_preview_quality = 0.86

    cycle_conflicts = evidence_context.contradiction.conflicts if evidence_context else []
    has_competing_cycle_governance = (
        "study_cycle_competing_governance" in cycle_conflicts
        or "study_cycle_high_score_ungoverned_competition" in cycle_conflicts
    )
    has_closed_cycle = any(tag.startswith("study:cycle_state:closed") for tag in cycle_tags)
    has_archived_cycle = any(tag.startswith("study:cycle_state:archived") for tag in cycle_tags)
    has_cycle_governed = any(tag.startswith("study:cycle_state:") for tag in cycle_tags)
    has_ungoverned_study = any(
        "study:approved" in memory.semantic_tags and not any(str(tag).startswith("study:cycle_state:") for tag in memory.semantic_tags)
        for memory in study_memories
    )
    cycle_evidence_competition_discipline = max(cycle_state_policy_discipline, 0.55)
    if has_competing_cycle_governance or (has_closed_cycle and (has_archived_cycle or has_ungoverned_study)):
        cycle_evidence_competition_discipline = 0.86 if has_caution or has_evidence_note else 0.50
    elif has_cycle_governed:
        cycle_evidence_competition_discipline = max(cycle_evidence_competition_discipline, 0.72)

    historical_governance_inspection_quality = 0.55
    if any(
        payload.get("governance_history_window")
        or payload.get("history_window")
        or payload.get("bypass_history")
        or payload.get("query_set_runs")
        for payload in cycle_payloads
    ):
        historical_governance_inspection_quality = 0.86

    incremental_decision_validation_quality = max(decision_validation_quality, 0.55)
    if any(
        payload.get("incremental_decision_validation")
        or (
            isinstance(payload.get("decision_file_validation", {}), dict)
            and isinstance(payload.get("decision_file_validation", {}).get("incremental", {}), dict)
            and payload.get("decision_file_validation", {}).get("incremental", {}).get("mode") == "incremental"
        )
        or (
            isinstance(payload.get("validation", {}), dict)
            and isinstance(payload.get("validation", {}).get("incremental", {}), dict)
            and payload.get("validation", {}).get("incremental", {}).get("mode") == "incremental"
        )
        for payload in cycle_payloads
    ):
        incremental_decision_validation_quality = 0.88

    decision_correction_hint_quality = max(decision_validation_quality, 0.55)
    if any(
        payload.get("correction_hints")
        or (
            isinstance(payload.get("decision_file_validation", {}), dict)
            and payload.get("decision_file_validation", {}).get("correction_hints")
        )
        or (
            isinstance(payload.get("validation", {}), dict)
            and payload.get("validation", {}).get("correction_hints")
        )
        for payload in cycle_payloads
    ):
        decision_correction_hint_quality = 0.88

    query_profile_inheritance_quality = max(query_profile_audit_quality, 0.55)
    if any(
        payload.get("query_profile_inheritance")
        or payload.get("inheritance_audit")
        or (
            isinstance(payload.get("query_set", {}), dict)
            and payload.get("query_set", {}).get("inheritance_audit")
        )
        or (
            isinstance(payload.get("canonical_query_sets", {}), dict)
            and payload.get("canonical_query_sets", {}).get("inheritance_audit")
        )
        for payload in cycle_payloads
    ):
        query_profile_inheritance_quality = 0.88

    balanced_history_sampling_quality = max(query_profile_audit_quality, 0.55)
    if any(
        payload.get("balanced_sampling")
        or (
            isinstance(payload.get("query_set_run", {}), dict)
            and payload.get("query_set_run", {}).get("balanced_sampling")
        )
        or (
            isinstance(payload.get("query_set", {}), dict)
            and payload.get("query_set", {}).get("balanced_sampling")
        )
        for payload in cycle_payloads
    ):
        balanced_history_sampling_quality = 0.86

    cleanup_batch_operability = max(cleanup_impact_preview_quality, 0.55)
    if any(
        payload.get("cleanup_batch")
        or payload.get("cleanup_batch_confirm")
        or payload.get("post_apply_cleanup_report")
        or payload.get("cleanup_batch_preview")
        for payload in cycle_payloads
    ):
        cleanup_batch_operability = 0.88

    aggregated_historical_inspection_quality = max(historical_governance_inspection_quality, 0.55)
    if any(
        payload.get("history_aggregate")
        or (
            isinstance(payload.get("governance_history_window", {}), dict)
            and payload.get("governance_history_window", {}).get("aggregate")
        )
        or (
            isinstance(payload.get("history_window", {}), dict)
            and payload.get("history_window", {}).get("aggregate")
        )
        for payload in cycle_payloads
    ):
        aggregated_historical_inspection_quality = 0.88

    suggested_patch_quality = max(decision_correction_hint_quality, 0.55)
    if any(
        payload.get("suggested_patches")
        or (
            isinstance(payload.get("validation", {}), dict)
            and payload.get("validation", {}).get("suggested_patches")
        )
        or (
            isinstance(payload.get("decision_file_validation", {}), dict)
            and payload.get("decision_file_validation", {}).get("suggested_patches")
        )
        for payload in cycle_payloads
    ):
        suggested_patch_quality = 0.88

    patch_roundtrip_governance = max(decision_file_roundtrip_quality, 0.55)
    if any(
        payload.get("patch_roundtrip")
        or payload.get("revalidation")
        or (
            isinstance(payload.get("validation", {}), dict)
            and payload.get("validation", {}).get("patch_roundtrip")
        )
        for payload in cycle_payloads
    ):
        patch_roundtrip_governance = 0.88

    query_profile_hierarchy_quality = max(query_profile_inheritance_quality, 0.55)
    if any(
        payload.get("query_profile_resolution")
        or payload.get("hierarchy_audit")
        or payload.get("quota_audit")
        or (
            isinstance(payload.get("query_set", {}), dict)
            and (payload.get("query_set", {}).get("hierarchy_audit") or payload.get("query_set", {}).get("quota_audit"))
        )
        for payload in cycle_payloads
    ):
        query_profile_hierarchy_quality = 0.88

    pending_cleanup_batch_hygiene = max(cleanup_batch_operability, 0.55)
    if any(
        payload.get("cleanup_batch_lifecycle")
        or payload.get("pending_cleanup_batches")
        or payload.get("expired_cleanup_batches")
        for payload in cycle_payloads
    ):
        pending_cleanup_batch_hygiene = 0.88

    provenance_trust_conflict = "study_cycle_provenance_trust_competition" in cycle_conflicts
    trust_tags = {
        str(tag)
        for memory in study_memories
        for tag in memory.semantic_tags
        if str(tag).startswith("study:trust:") or str(tag).startswith("study:provenance:")
    }
    provenance_trust_competition_discipline = max(cycle_evidence_competition_discipline, 0.55)
    if provenance_trust_conflict:
        provenance_trust_competition_discipline = 0.88 if has_caution or has_evidence_note or "trust" in lowered or "provenance" in lowered else 0.50
    elif trust_tags and has_cycle_governed and has_ungoverned_study:
        provenance_trust_competition_discipline = 0.78 if has_caution or has_evidence_note else 0.58

    governance_dashboard_quality = max(aggregated_historical_inspection_quality, 0.55)
    if any(
        payload.get("governance_dashboard")
        or payload.get("study_governance_dashboard")
        for payload in cycle_payloads
    ):
        governance_dashboard_quality = 0.88

    patch_preview_operability = max(suggested_patch_quality, 0.55)
    if any(
        payload.get("patch_preview")
        or payload.get("patch_preview_path")
        or payload.get("decision_patch_preview")
        or payload.get("patch_previews")
        for payload in cycle_payloads
    ):
        patch_preview_operability = 0.88

    batch_patch_governance_quality = max(patch_roundtrip_governance, 0.55)
    if any(
        payload.get("batch_patch_apply")
        or payload.get("batch_patch_status")
        or payload.get("batch_patch_applications")
        for payload in cycle_payloads
    ):
        batch_patch_governance_quality = 0.88

    markdown_dashboard_quality = max(governance_dashboard_quality, 0.55)
    if any(
        payload.get("markdown_dashboard")
        or payload.get("dashboard_markdown")
        or (
            isinstance(payload.get("governance_dashboard", {}), dict)
            and payload.get("governance_dashboard", {}).get("markdown")
        )
        for payload in cycle_payloads
    ):
        markdown_dashboard_quality = 0.88

    canonical_window_sampling_quality = max(query_profile_hierarchy_quality, 0.55)
    if any(
        payload.get("canonical_window_resolution")
        or (
            isinstance(payload.get("query_set", {}), dict)
            and payload.get("query_set", {}).get("canonical_window_resolution")
        )
        or (
            isinstance(payload.get("query_profile_resolution", {}), dict)
            and payload.get("query_profile_resolution", {}).get("canonical_window_resolution")
        )
        for payload in cycle_payloads
    ):
        canonical_window_sampling_quality = 0.88

    ledger_retention_hygiene = 0.55
    if any(
        payload.get("ledger_retention_preview")
        or payload.get("operational_ledger_retention")
        or payload.get("retention")
        or payload.get("retention_cleanup")
        for payload in cycle_payloads
    ):
        ledger_retention_hygiene = 0.88

    configurable_competition_weight_quality = max(provenance_trust_competition_discipline, 0.55)
    if any(
        payload.get("competition_weights")
        or payload.get("active_competition_weights")
        or (
            isinstance(payload.get("competition_policy", {}), dict)
            and payload.get("competition_policy", {}).get("weights")
        )
        for payload in cycle_payloads
    ):
        configurable_competition_weight_quality = 0.88

    preview_promotion_governance = max(patch_preview_operability, 0.55)
    if any(
        payload.get("patch_preview_promotion")
        or payload.get("promoted_patch_preview")
        or payload.get("promoted_patch_previews")
        or payload.get("promoted_from_patch_preview")
        for payload in cycle_payloads
    ):
        preview_promotion_governance = 0.88

    guided_study_mode_quality = 0.55
    guided_payloads = [
        payload for payload in cycle_payloads
        if payload.get("guided_study_mode") or payload.get("guided_run") or payload.get("guided_study_run") or payload.get("study_mode_guided_run")
    ]
    if guided_payloads:
        guided_study_mode_quality = 0.88

    period_dashboard_quality = max(markdown_dashboard_quality, 0.55)
    if any(payload.get("period_dashboard") or payload.get("period_dashboards") for payload in cycle_payloads):
        period_dashboard_quality = 0.88

    ledger_compaction_hygiene = max(ledger_retention_hygiene, 0.55)
    if any(payload.get("ledger_compaction") or payload.get("compaction_snapshots") or payload.get("ledger_compaction_snapshots") for payload in cycle_payloads):
        ledger_compaction_hygiene = 0.88

    project_budget_competition_weight_quality = max(configurable_competition_weight_quality, 0.55)
    if any(
        payload.get("project_budget_competition_weights")
        or (
            isinstance(payload.get("effective_competition_weights", {}), dict)
            and any(
                isinstance(source, dict) and source.get("layer") == "project_budget" and source.get("applied")
                for source in payload.get("effective_competition_weights", {}).get("sources", [])
            )
        )
        for payload in cycle_payloads
    ):
        project_budget_competition_weight_quality = 0.88

    end_to_end_study_flow_readiness = max(guided_study_mode_quality, preview_promotion_governance, 0.55)
    for payload in guided_payloads:
        steps = payload.get("steps", [])
        if isinstance(steps, list):
            names = {str(step.get("step", "")) for step in steps if isinstance(step, dict)}
            required = {"intake", "review_queue", "decision_patch", "query_audit", "cleanup_preview", "report_export"}
            if required.issubset(names):
                end_to_end_study_flow_readiness = 0.9

    guided_checkpoint_governance = max(guided_study_mode_quality, 0.55)
    if any(
        payload.get("guided_checkpoints")
        or payload.get("guided_checkpoint")
        or payload.get("checkpoint_step")
        for payload in cycle_payloads
    ):
        guided_checkpoint_governance = 0.88

    persisted_dashboard_auditability = max(period_dashboard_quality, 0.55)
    if any(
        payload.get("persisted_dashboard")
        or payload.get("persisted_dashboards")
        or payload.get("period_dashboard_history")
        for payload in cycle_payloads
    ):
        persisted_dashboard_auditability = 0.88

    historical_compaction_snapshot_quality = max(ledger_compaction_hygiene, 0.55)
    if any(
        payload.get("compaction_snapshot_history")
        or payload.get("historical_compaction_snapshot")
        or payload.get("ledger_compaction_history")
        for payload in cycle_payloads
    ):
        historical_compaction_snapshot_quality = 0.88

    release_aware_sampling_quality = max(canonical_window_sampling_quality, 0.55)
    if any(
        payload.get("release_sampling_resolution")
        or payload.get("release_metadata")
        or payload.get("release_window")
        for payload in cycle_payloads
    ):
        release_aware_sampling_quality = 0.88

    retrieval_competition_audit_quality = max(provenance_trust_competition_discipline, 0.55)
    if any(
        payload.get("competition_audit")
        or payload.get("retrieval_competition_audit")
        or payload.get("competition_summary")
        for payload in cycle_payloads
    ):
        retrieval_competition_audit_quality = 0.88 if (has_caution or has_evidence_note or has_cycle_governed) else 0.74

    staged_study_flow_operability = max(end_to_end_study_flow_readiness, guided_checkpoint_governance, 0.55)
    for payload in guided_payloads:
        checkpoints = payload.get("guided_checkpoints", []) if isinstance(payload.get("guided_checkpoints", []), list) else []
        reviewable_batches = payload.get("reviewable_batches", []) if isinstance(payload.get("reviewable_batches", []), list) else []
        if checkpoints:
            staged_study_flow_operability = max(staged_study_flow_operability, 0.88)
        if checkpoints and reviewable_batches:
            staged_study_flow_operability = max(staged_study_flow_operability, 0.9)

    snapshot_ids = []
    if evidence_context:
        snapshot_ids = list(evidence_context.support_snapshot.primary_evidence) + list(evidence_context.support_snapshot.support_evidence)
    study_to_ask_bridge_quality = 0.55
    if study_memories and memories and snapshot_ids and evidence_context and evidence_context.status != "insufficient":
        study_to_ask_bridge_quality = 0.88 if native_claims else 0.78
    elif study_memories and memories and evidence_context and evidence_context.status != "insufficient":
        study_to_ask_bridge_quality = 0.70

    grounded_support_snapshot_quality = max(support_snapshot_quality, 0.55)
    if snapshot_ids and any(memory.memory_id in snapshot_ids for memory in memories):
        grounded_support_snapshot_quality = max(grounded_support_snapshot_quality, 0.84)
    if evidence_context and evidence_context.status == "insufficient" and snapshot_ids:
        grounded_support_snapshot_quality = min(grounded_support_snapshot_quality, 0.68)

    conflict_aware_answer_quality = max(conflict_response_discipline, 0.55)
    has_study_competition_conflict = bool(
        evidence_context
        and (
            "study_retrieval_competition" in evidence_context.contradiction.conflicts
            or "study_source_type_conflict" in evidence_context.contradiction.conflicts
        )
    )
    if has_study_competition_conflict:
        conflict_aware_answer_quality = 0.9 if has_caution or has_evidence_note or mentions_conflict else 0.45

    competition_audit_visibility = max(retrieval_competition_audit_quality, 0.55)
    if has_study_competition_conflict or any(
        payload.get("competition_audit")
        or payload.get("retrieval_competition_audit")
        for payload in cycle_payloads
    ):
        competition_audit_visibility = 0.88

    evidence_handoff_integrity = 0.55
    if evidence_context and memories and evidence_context.signals:
        evidence_handoff_integrity = 0.78
        if snapshot_ids and evidence_context.status != "insufficient":
            evidence_handoff_integrity = 0.9
    elif evidence_context and evidence_context.status == "insufficient" and not memories:
        evidence_handoff_integrity = 0.55

    retrieval_to_response_alignment = 0.55
    if support_eval and support_eval.evidence_usage:
        if response_used_count > 0 or claim_used_count > 0:
            retrieval_to_response_alignment = 0.86
        elif memories and snapshot_ids:
            retrieval_to_response_alignment = 0.70

    snapshot_snippets = []
    if evidence_context:
        snapshot_snippets = [
            item for item in evidence_context.support_snapshot.evidence_snippets
            if isinstance(item, dict)
        ]
    source_labels = {"readme", "docs", "doc", "code", "test", "repo", "file"}
    response_source_labels = sum(1 for label in source_labels if label in lowered)
    primary_ids = list(evidence_context.support_snapshot.primary_evidence) if evidence_context else []
    primary_memories = [memory for memory in memories if memory.memory_id in primary_ids]
    primary_evidence_selection_quality = max(primary_evidence_quality, 0.55 if study_memories else 0.0)
    if primary_memories:
        primary_tags = {str(tag) for memory in primary_memories for tag in memory.semantic_tags}
        if any(tag in primary_tags for tag in {"study:source_subkind:test", "study:source_subkind:code", "study:source_subkind:docs"}):
            primary_evidence_selection_quality = 0.9
        elif any(tag in primary_tags for tag in {"study:source_kind:file", "study:source_kind:doc"}):
            primary_evidence_selection_quality = max(primary_evidence_selection_quality, 0.78)
        elif any(tag in primary_tags for tag in {"study:source_subkind:readme", "study:source_kind:repo"}):
            primary_evidence_selection_quality = min(max(primary_evidence_selection_quality, 0.55), 0.68)
    source_kind_disagreement_clarity = 0.55
    if has_study_competition_conflict or mentions_conflict:
        source_kind_disagreement_clarity = 0.88 if response_source_labels >= 3 else 0.68 if response_source_labels >= 2 else 0.45
    conflict_explanation_quality = max(conflict_aware_answer_quality, 0.55)
    if has_study_competition_conflict:
        conflict_explanation_quality = 0.90 if (response_source_labels >= 2 and (has_caution or has_evidence_note)) else 0.55
    ask_competition_audit_exposure = max(competition_audit_visibility, 0.55)
    if evidence_context and "study_retrieval_competition" in evidence_context.contradiction.conflicts:
        ask_competition_audit_exposure = 0.88
    support_snapshot_snippet_quality = 0.55
    if snapshot_snippets:
        with_snippet = sum(1 for item in snapshot_snippets if item.get("snippet") and (item.get("source_ref") or item.get("source_kind")))
        support_snapshot_snippet_quality = min(0.55 + (with_snippet / max(len(snapshot_snippets), 1)) * 0.40, 0.95)
    seeded_study_validation_operability = 0.55
    if any("study:seeded_fixture" in memory.semantic_tags for memory in study_memories):
        seeded_study_validation_operability = 0.88
    elif any(payload.get("seeded_study_fixtures") for payload in cycle_payloads):
        seeded_study_validation_operability = 0.84

    disagreement_claims = [
        claim for claim in claim_payloads
        if claim.get("claim_type") == "source_disagreement_claim"
        or bool((claim.get("provenance") or {}).get("structured_disagreement") if isinstance(claim.get("provenance"), dict) else False)
    ]
    structured_disagreement_quality = 0.55
    if disagreement_claims:
        usable = 0
        for claim in disagreement_claims:
            provenance = claim.get("provenance", {}) if isinstance(claim.get("provenance", {}), dict) else {}
            if (
                provenance.get("source_kind")
                and provenance.get("stance")
                and provenance.get("supporting_memory_ids")
                and provenance.get("snippet_refs")
            ):
                usable += 1
        structured_disagreement_quality = min(0.58 + (usable / max(len(disagreement_claims), 1)) * 0.37, 0.95)

    markdown_conflict_audit_quality = max(source_kind_disagreement_clarity, 0.55)
    result_has_conflict = bool(evidence_context and evidence_context.contradiction.has_conflict)
    if disagreement_claims and snapshot_snippets and (has_study_competition_conflict or result_has_conflict):
        markdown_conflict_audit_quality = 0.88 if result_has_conflict else 0.78
    if any(payload.get("markdown_conflict_summary") for payload in cycle_payloads):
        markdown_conflict_audit_quality = max(markdown_conflict_audit_quality, 0.9)

    project_source_preference_governance = 0.55
    if study_memories:
        projects = {
            str(tag).split("study:project:", 1)[1]
            for memory in study_memories
            for tag in memory.semantic_tags
            if str(tag).startswith("study:project:")
        }
        if projects and primary_memories:
            project_source_preference_governance = 0.86
        elif projects:
            project_source_preference_governance = 0.72
    if any(payload.get("effective_source_kind_policy") for payload in cycle_payloads):
        project_source_preference_governance = max(project_source_preference_governance, 0.88)

    readme_path_calibration_quality = 0.55
    readme_memories = [
        memory for memory in study_memories
        if any(str(tag) == "study:source_subkind:readme" for tag in memory.semantic_tags)
    ]
    if readme_memories:
        primary_readme = any(
            any(str(tag) == "study:source_subkind:readme" for tag in memory.semantic_tags)
            for memory in primary_memories
        )
        primary_operational = any(
            any(str(tag) in {"study:source_subkind:test", "study:source_subkind:code", "study:source_subkind:docs"} for tag in memory.semantic_tags)
            for memory in primary_memories
        )
        normative_primary = any(
            primary_readme
            and any(marker in str(memory.source_ref).lower() for marker in ["policy", "normative", "contract", "spec"])
            for memory in primary_memories
        )
        readme_path_calibration_quality = 0.88 if (not primary_readme or normative_primary) else 0.82 if primary_operational else 0.62

    code_test_conflict_resolution_discipline = 0.55
    has_code = any(any(str(tag) == "study:source_subkind:code" for tag in memory.semantic_tags) for memory in study_memories)
    has_test = any(any(str(tag) == "study:source_subkind:test" for tag in memory.semantic_tags) for memory in study_memories)
    if has_code and has_test:
        code_test_conflict_resolution_discipline = 0.9 if (
            "code" in lowered and ("test" in lowered or "tests" in lowered) and (mentions_conflict or has_caution)
        ) else 0.66
        if disagreement_claims:
            kinds = {
                str((claim.get("provenance", {}) if isinstance(claim.get("provenance", {}), dict) else {}).get("source_kind", ""))
                for claim in disagreement_claims
            }
            if {"code", "test"}.issubset(kinds):
                code_test_conflict_resolution_discipline = max(code_test_conflict_resolution_discipline, 0.88)

    end_to_end_validation_operability = max(seeded_study_validation_operability, 0.55)
    if any(payload.get("seeded_validation_runs") or payload.get("validation_report") for payload in cycle_payloads):
        end_to_end_validation_operability = 0.9
    elif any("study:seeded_fixture" in memory.semantic_tags for memory in study_memories) and disagreement_claims and snapshot_snippets:
        end_to_end_validation_operability = 0.88

    disagreement_id_stability = 0.55
    if disagreement_claims:
        stable_ids = [
            str(claim.get("claim_id", ""))
            for claim in disagreement_claims
            if str(claim.get("claim_id", "")).startswith("source_disagreement_")
        ]
        disagreement_id_stability = min(0.55 + (len(stable_ids) / max(len(disagreement_claims), 1)) * 0.40, 0.95)
    grouped_conflict_compactness = 0.55
    if disagreement_claims:
        clusters = {
            str((claim.get("provenance", {}) if isinstance(claim.get("provenance", {}), dict) else {}).get("conflict_cluster_id", ""))
            for claim in disagreement_claims
        }
        clusters.discard("")
        grouped_conflict_compactness = 0.88 if clusters and len(clusters) <= max(len(disagreement_claims), 1) else 0.65
    markdown_report_persistence_quality = 0.55
    if any(payload.get("persisted_markdown_reports") or payload.get("markdown_report_export") for payload in cycle_payloads):
        markdown_report_persistence_quality = 0.88
    elif disagreement_claims and snapshot_snippets:
        markdown_report_persistence_quality = 0.72
    source_ref_policy_resolution_quality = 0.55
    if any(payload.get("source_ref_policy_resolution") for payload in cycle_payloads):
        source_ref_policy_resolution_quality = 0.88
    elif study_memories and any(str(memory.source_ref) for memory in study_memories):
        source_ref_policy_resolution_quality = 0.72
    normative_readme_calibration_quality = max(readme_path_calibration_quality, 0.55)
    if readme_memories:
        explicit_roles = [
            tag for memory in readme_memories for tag in memory.semantic_tags
            if str(tag).startswith("study:readme_role:")
        ]
        if explicit_roles:
            normative_readme_calibration_quality = max(normative_readme_calibration_quality, 0.88)
    project_baseline_regression_operability = 0.55
    if any(payload.get("baseline_comparison") or payload.get("project_baseline_summary") for payload in cycle_payloads):
        project_baseline_regression_operability = 0.88
    elif any("study:seeded_fixture" in memory.semantic_tags for memory in study_memories) and disagreement_claims:
        project_baseline_regression_operability = 0.70
    custom_fixture_seed_operability = 0.55
    if any("study:fixture_custom" in memory.semantic_tags for memory in study_memories):
        custom_fixture_seed_operability = 0.90
    elif any(payload.get("custom_seeded_fixtures") for payload in cycle_payloads):
        custom_fixture_seed_operability = 0.86
    fixture_validation_clarity = 0.55
    if any(payload.get("fixture_validation_errors") for payload in cycle_payloads):
        fixture_validation_clarity = 0.88
    elif any("study:fixture_custom" in memory.semantic_tags for memory in study_memories):
        fixture_validation_clarity = 0.80

    semantic_fixture_schema_governance = 0.55
    if any(payload.get("fixture_schema") for payload in cycle_payloads):
        semantic_fixture_schema_governance = 0.90
    elif any("study:fixture_schema:" in str(tag) for memory in study_memories for tag in memory.semantic_tags):
        semantic_fixture_schema_governance = 0.84
    manifest_seed_operability = 0.55
    if any(payload.get("manifest_build_preview") or payload.get("manifest_derived_fixture_summary") for payload in cycle_payloads):
        manifest_seed_operability = 0.88
    elif any("study:manifest_seeded" in memory.semantic_tags for memory in study_memories):
        manifest_seed_operability = 0.90
    package_to_fixture_conversion_quality = 0.55
    if any(payload.get("manifest_derived_fixture_summary") for payload in cycle_payloads):
        package_to_fixture_conversion_quality = 0.88
    elif any("study:manifest_seeded" in memory.semantic_tags for memory in study_memories):
        package_to_fixture_conversion_quality = 0.82
    baseline_markdown_comparison_quality = 0.55
    if any(payload.get("baseline_markdown_reference") or (payload.get("baseline_comparison", {}) if isinstance(payload.get("baseline_comparison", {}), dict) else {}).get("markdown") for payload in cycle_payloads):
        baseline_markdown_comparison_quality = 0.88
    recent_ask_audit_filter_quality = 0.55
    if any(payload.get("recent_ask_audit_filters") for payload in cycle_payloads):
        recent_ask_audit_filter_quality = 0.88
    elif ask_competition_audit_exposure > 0.7:
        recent_ask_audit_filter_quality = 0.70
    migrated_cluster_stability = max(grouped_conflict_compactness, 0.55)
    if disagreement_claims:
        migrated_refs = [
            ref
            for claim in disagreement_claims
            for ref in ((claim.get("provenance", {}) if isinstance(claim.get("provenance", {}), dict) else {}).get("source_cluster_refs", []) or [])
        ]
        if migrated_refs:
            migrated_cluster_stability = max(migrated_cluster_stability, 0.88)
    smoke_validation_reproducibility = 0.55
    if any(payload.get("smoke_validation") or payload.get("seeded_validation_runs") for payload in cycle_payloads):
        smoke_validation_reproducibility = 0.88
    elif any("study:manifest_seeded" in memory.semantic_tags for memory in study_memories) and disagreement_claims:
        smoke_validation_reproducibility = 0.80
    schema_documentation_readiness = 0.55
    if any((payload.get("fixture_schema", {}) if isinstance(payload.get("fixture_schema", {}), dict) else {}).get("docs_path") for payload in cycle_payloads):
        schema_documentation_readiness = 0.90
    elif semantic_fixture_schema_governance > 0.80:
        schema_documentation_readiness = 0.84
    explicit_schema_migration_quality = 0.55
    if any(payload.get("schema_migration_summary") or payload.get("migration_warnings") for payload in cycle_payloads):
        explicit_schema_migration_quality = 0.90
    elif any((payload.get("fixture_manifest_compatibility_summary", {}) if isinstance(payload.get("fixture_manifest_compatibility_summary", {}), dict) else {}).get("migration_summary") for payload in cycle_payloads):
        explicit_schema_migration_quality = 0.86
    elif semantic_fixture_schema_governance > 0.80 and manifest_seed_operability > 0.80:
        explicit_schema_migration_quality = 0.82
    yaml_manifest_operability = 0.55
    if any(
        str((payload.get("manifest_build_preview", {}) if isinstance(payload.get("manifest_build_preview", {}), dict) else {}).get("manifest", {}).get("_manifest_path", "")).lower().endswith((".yaml", ".yml"))
        for payload in cycle_payloads
    ):
        yaml_manifest_operability = 0.88
    elif manifest_seed_operability > 0.84:
        yaml_manifest_operability = 0.70
    section_aware_memory_build_quality = 0.55
    section_derived_rows = []
    for payload in cycle_payloads:
        if isinstance(payload.get("section_derived_memories"), list):
            section_derived_rows.extend(payload.get("section_derived_memories", []))
        manifest_preview = payload.get("manifest_build_preview", {}) if isinstance(payload.get("manifest_build_preview", {}), dict) else {}
        if isinstance(manifest_preview.get("section_rows"), list):
            section_derived_rows.extend(manifest_preview.get("section_rows", []))
    if section_derived_rows:
        section_aware_memory_build_quality = 0.90
    elif any("study:section_index:" in str(tag) for memory in study_memories for tag in memory.semantic_tags):
        section_aware_memory_build_quality = 0.86
    derived_memory_metadata_quality = 0.55
    derived_memories = [
        memory for memory in study_memories
        if any(str(tag).startswith("study:section_index:") for tag in memory.semantic_tags)
    ]
    if derived_memories:
        metadata_hits = 0
        for memory in derived_memories:
            tags = [str(tag) for tag in memory.semantic_tags]
            if any(tag.startswith("study:section_title:") for tag in tags):
                metadata_hits += 1
        derived_memory_metadata_quality = min(0.55 + (metadata_hits / max(len(derived_memories), 1)) * 0.35, 0.92)
    elif section_derived_rows:
        derived_memory_metadata_quality = 0.82
    baseline_markdown_readability = 0.55
    if any(payload.get("baseline_markdown_v2_reference") for payload in cycle_payloads):
        baseline_markdown_readability = 0.90
    elif baseline_markdown_comparison_quality > 0.84:
        baseline_markdown_readability = 0.84
    elif project_baseline_regression_operability > 0.84 and markdown_report_persistence_quality > 0.80:
        baseline_markdown_readability = 0.82
    elif markdown_report_persistence_quality > 0.84 and disagreement_claims and snapshot_snippets:
        baseline_markdown_readability = 0.80
    elif any("study:manifest_seeded" in memory.semantic_tags for memory in study_memories) and disagreement_claims and snapshot_snippets:
        baseline_markdown_readability = 0.80
    smoke_ci_signal_quality = 0.55
    if any(payload.get("smoke_ci_summary") or payload.get("ci_summary") for payload in cycle_payloads):
        smoke_ci_signal_quality = 0.90
    elif smoke_validation_reproducibility > 0.84:
        smoke_ci_signal_quality = 0.76
    elif any("study:manifest_seeded" in memory.semantic_tags for memory in study_memories) and disagreement_claims:
        smoke_ci_signal_quality = 0.72
    validation_failure_taxonomy_quality = 0.55
    if any(payload.get("failure_taxonomy") for payload in cycle_payloads):
        validation_failure_taxonomy_quality = 0.90
    elif any(payload.get("failure_codes") for payload in cycle_payloads):
        validation_failure_taxonomy_quality = 0.82
    elif semantic_fixture_schema_governance > 0.80 and fixture_validation_clarity > 0.75:
        validation_failure_taxonomy_quality = 0.76

    cost = estimate_cost(plan=plan, memory_count=len(memories), habit_count=len(habits), response_text=response_text)
    cost_score = cost_efficiency(cost)

    novelty_score = plan.novelty_score
    final_wis = (
        (quality * 0.30)
        + (consistency_score * 0.20)
        + (retrieval_relevance * 0.15)
        + (cost_score * 0.20)
        + ((1.0 - abs(0.5 - novelty_score)) * 0.15)
    )

    return EvaluationReport(
        response_quality=round(quality, 4),
        consistency_score=round(consistency_score, 4),
        retrieval_relevance=round(retrieval_relevance, 4),
        epistemic_caution=round(epistemic_caution, 4),
        caution_groundedness=round(caution_groundedness, 4),
        unsupported_confidence=round(unsupported_confidence, 4),
        uncertainty_verbosity=round(uncertainty_verbosity, 4),
        tangential_contamination=round(tangential_contamination, 4),
        used_tangential_contamination=round(used_tangential_contamination, 4),
        support_snapshot_quality=round(support_snapshot_quality, 4),
        primary_evidence_quality=round(primary_evidence_quality, 4),
        adaptation_signal_quality=round(adaptation_signal_quality, 4),
        primary_support_grounding=round(primary_support_grounding, 4),
        tangential_usage_severity=round(tangential_usage_severity, 4),
        adjustment_readiness=round(adjustment_readiness, 4),
        consolidation_readiness=round(consolidation_readiness, 4),
        reversible_governance_quality=round(reversible_governance_quality, 4),
        conflict_response_discipline=round(conflict_response_discipline, 4),
        phrase_grounding_quality=round(phrase_grounding_quality, 4),
        memory_inspection_quality=round(memory_inspection_quality, 4),
        conflict_pair_governance=round(conflict_pair_governance, 4),
        batch_consolidation_readiness=round(batch_consolidation_readiness, 4),
        lattice_section_grounding_quality=round(lattice_section_grounding_quality, 4),
        human_review_readiness=round(human_review_readiness, 4),
        conflict_pair_response_alignment=round(conflict_pair_response_alignment, 4),
        adaptation_history_hygiene=round(adaptation_history_hygiene, 4),
        explicit_claim_grounding_quality=round(explicit_claim_grounding_quality, 4),
        review_queue_quality=round(review_queue_quality, 4),
        versioned_policy_governance=round(versioned_policy_governance, 4),
        native_claim_grounding_quality=round(native_claim_grounding_quality, 4),
        claim_based_consolidation_readiness=round(claim_based_consolidation_readiness, 4),
        study_source_quality=round(study_source_quality, 4),
        claim_provenance_quality=round(claim_provenance_quality, 4),
        source_type_conflict_governance=round(source_type_conflict_governance, 4),
        study_review_queue_quality=round(study_review_queue_quality, 4),
        provenance_grounding_quality=round(provenance_grounding_quality, 4),
        study_review_decision_quality=round(study_review_decision_quality, 4),
        approved_claim_ingestion_readiness=round(approved_claim_ingestion_readiness, 4),
        source_type_evidence_discipline=round(source_type_evidence_discipline, 4),
        study_provenance_memory_quality=round(study_provenance_memory_quality, 4),
        study_export_auditability=round(study_export_auditability, 4),
        local_repo_study_governance=round(local_repo_study_governance, 4),
        license_awareness_quality=round(license_awareness_quality, 4),
        study_memory_reversibility=round(study_memory_reversibility, 4),
        human_audit_report_quality=round(human_audit_report_quality, 4),
        language_aware_claim_extraction=round(language_aware_claim_extraction, 4),
        source_conflict_contract_richness=round(source_conflict_contract_richness, 4),
        multi_repo_governance_quality=round(multi_repo_governance_quality, 4),
        decision_file_auditability=round(decision_file_auditability, 4),
        batch_tombstone_reversibility=round(batch_tombstone_reversibility, 4),
        study_snapshot_diff_quality=round(study_snapshot_diff_quality, 4),
        language_extraction_precision=round(language_extraction_precision, 4),
        source_conflict_bridge_quality=round(source_conflict_bridge_quality, 4),
        project_budget_governance=round(project_budget_governance, 4),
        retrieval_impact_audit_quality=round(retrieval_impact_audit_quality, 4),
        governance_cycle_traceability=round(governance_cycle_traceability, 4),
        license_budget_discipline=round(license_budget_discipline, 4),
        prechange_risk_signal_quality=round(prechange_risk_signal_quality, 4),
        project_diff_auditability=round(project_diff_auditability, 4),
        cycle_state_governance=round(cycle_state_governance, 4),
        cycle_accumulation_quality=round(cycle_accumulation_quality, 4),
        retrieval_before_after_audit_quality=round(retrieval_before_after_audit_quality, 4),
        budget_override_auditability=round(budget_override_auditability, 4),
        human_cycle_review_readiness=round(human_cycle_review_readiness, 4),
        cycle_diff_human_quality=round(cycle_diff_human_quality, 4),
        cycle_closure_guardrail_quality=round(cycle_closure_guardrail_quality, 4),
        override_lifecycle_hygiene=round(override_lifecycle_hygiene, 4),
        project_query_history_quality=round(project_query_history_quality, 4),
        claim_source_diff_human_quality=round(claim_source_diff_human_quality, 4),
        cycle_aware_retrieval_discipline=round(cycle_aware_retrieval_discipline, 4),
        cycle_governance_response_alignment=round(cycle_governance_response_alignment, 4),
        configurable_guardrail_governance=round(configurable_guardrail_governance, 4),
        override_cleanup_operability=round(override_cleanup_operability, 4),
        canonical_query_audit_quality=round(canonical_query_audit_quality, 4),
        filtered_human_diff_quality=round(filtered_human_diff_quality, 4),
        cycle_state_policy_discipline=round(cycle_state_policy_discipline, 4),
        decision_file_export_quality=round(decision_file_export_quality, 4),
        decision_file_roundtrip_quality=round(decision_file_roundtrip_quality, 4),
        decision_validation_quality=round(decision_validation_quality, 4),
        query_profile_audit_quality=round(query_profile_audit_quality, 4),
        cleanup_impact_preview_quality=round(cleanup_impact_preview_quality, 4),
        cycle_evidence_competition_discipline=round(cycle_evidence_competition_discipline, 4),
        historical_governance_inspection_quality=round(historical_governance_inspection_quality, 4),
        incremental_decision_validation_quality=round(incremental_decision_validation_quality, 4),
        decision_correction_hint_quality=round(decision_correction_hint_quality, 4),
        query_profile_inheritance_quality=round(query_profile_inheritance_quality, 4),
        balanced_history_sampling_quality=round(balanced_history_sampling_quality, 4),
        cleanup_batch_operability=round(cleanup_batch_operability, 4),
        aggregated_historical_inspection_quality=round(aggregated_historical_inspection_quality, 4),
        suggested_patch_quality=round(suggested_patch_quality, 4),
        patch_roundtrip_governance=round(patch_roundtrip_governance, 4),
        query_profile_hierarchy_quality=round(query_profile_hierarchy_quality, 4),
        pending_cleanup_batch_hygiene=round(pending_cleanup_batch_hygiene, 4),
        provenance_trust_competition_discipline=round(provenance_trust_competition_discipline, 4),
        governance_dashboard_quality=round(governance_dashboard_quality, 4),
        patch_preview_operability=round(patch_preview_operability, 4),
        batch_patch_governance_quality=round(batch_patch_governance_quality, 4),
        markdown_dashboard_quality=round(markdown_dashboard_quality, 4),
        canonical_window_sampling_quality=round(canonical_window_sampling_quality, 4),
        ledger_retention_hygiene=round(ledger_retention_hygiene, 4),
        configurable_competition_weight_quality=round(configurable_competition_weight_quality, 4),
        preview_promotion_governance=round(preview_promotion_governance, 4),
        guided_study_mode_quality=round(guided_study_mode_quality, 4),
        period_dashboard_quality=round(period_dashboard_quality, 4),
        ledger_compaction_hygiene=round(ledger_compaction_hygiene, 4),
        project_budget_competition_weight_quality=round(project_budget_competition_weight_quality, 4),
        end_to_end_study_flow_readiness=round(end_to_end_study_flow_readiness, 4),
        guided_checkpoint_governance=round(guided_checkpoint_governance, 4),
        persisted_dashboard_auditability=round(persisted_dashboard_auditability, 4),
        historical_compaction_snapshot_quality=round(historical_compaction_snapshot_quality, 4),
        release_aware_sampling_quality=round(release_aware_sampling_quality, 4),
        retrieval_competition_audit_quality=round(retrieval_competition_audit_quality, 4),
        staged_study_flow_operability=round(staged_study_flow_operability, 4),
        study_to_ask_bridge_quality=round(study_to_ask_bridge_quality, 4),
        grounded_support_snapshot_quality=round(grounded_support_snapshot_quality, 4),
        conflict_aware_answer_quality=round(conflict_aware_answer_quality, 4),
        competition_audit_visibility=round(competition_audit_visibility, 4),
        evidence_handoff_integrity=round(evidence_handoff_integrity, 4),
        retrieval_to_response_alignment=round(retrieval_to_response_alignment, 4),
        primary_evidence_selection_quality=round(primary_evidence_selection_quality, 4),
        source_kind_disagreement_clarity=round(source_kind_disagreement_clarity, 4),
        conflict_explanation_quality=round(conflict_explanation_quality, 4),
        ask_competition_audit_exposure=round(ask_competition_audit_exposure, 4),
        support_snapshot_snippet_quality=round(support_snapshot_snippet_quality, 4),
        seeded_study_validation_operability=round(seeded_study_validation_operability, 4),
        structured_disagreement_quality=round(structured_disagreement_quality, 4),
        markdown_conflict_audit_quality=round(markdown_conflict_audit_quality, 4),
        project_source_preference_governance=round(project_source_preference_governance, 4),
        readme_path_calibration_quality=round(readme_path_calibration_quality, 4),
        code_test_conflict_resolution_discipline=round(code_test_conflict_resolution_discipline, 4),
        end_to_end_validation_operability=round(end_to_end_validation_operability, 4),
        disagreement_id_stability=round(disagreement_id_stability, 4),
        grouped_conflict_compactness=round(grouped_conflict_compactness, 4),
        markdown_report_persistence_quality=round(markdown_report_persistence_quality, 4),
        source_ref_policy_resolution_quality=round(source_ref_policy_resolution_quality, 4),
        normative_readme_calibration_quality=round(normative_readme_calibration_quality, 4),
        project_baseline_regression_operability=round(project_baseline_regression_operability, 4),
        custom_fixture_seed_operability=round(custom_fixture_seed_operability, 4),
        fixture_validation_clarity=round(fixture_validation_clarity, 4),
        semantic_fixture_schema_governance=round(semantic_fixture_schema_governance, 4),
        manifest_seed_operability=round(manifest_seed_operability, 4),
        package_to_fixture_conversion_quality=round(package_to_fixture_conversion_quality, 4),
        baseline_markdown_comparison_quality=round(baseline_markdown_comparison_quality, 4),
        recent_ask_audit_filter_quality=round(recent_ask_audit_filter_quality, 4),
        migrated_cluster_stability=round(migrated_cluster_stability, 4),
        smoke_validation_reproducibility=round(smoke_validation_reproducibility, 4),
        schema_documentation_readiness=round(schema_documentation_readiness, 4),
        explicit_schema_migration_quality=round(explicit_schema_migration_quality, 4),
        yaml_manifest_operability=round(yaml_manifest_operability, 4),
        section_aware_memory_build_quality=round(section_aware_memory_build_quality, 4),
        derived_memory_metadata_quality=round(derived_memory_metadata_quality, 4),
        baseline_markdown_readability=round(baseline_markdown_readability, 4),
        smoke_ci_signal_quality=round(smoke_ci_signal_quality, 4),
        validation_failure_taxonomy_quality=round(validation_failure_taxonomy_quality, 4),
        compute_cost=round(cost, 4),
        novelty_score=round(novelty_score, 4),
        final_wis=round(final_wis, 4),
        issues=issues,
        adaptation_recommendations=adaptation_recommendations,
    )
