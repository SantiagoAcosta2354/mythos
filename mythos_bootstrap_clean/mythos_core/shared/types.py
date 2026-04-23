from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class CognitiveRequest:
    request_id: str
    text: str
    context_window: list[str] = field(default_factory=list)
    priority: float = 0.5
    allow_learning: bool = False
    budget_hint: str = "balanced"
    timestamp: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class CognitivePlan:
    route: str
    depth: int
    memory_mode: str
    habit_mode: str
    lattice_mode: str
    budget_tokens: int
    budget_cpu_ms: int
    should_learn: bool
    novelty_score: float = 0.0
    complexity_score: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class MemoryItem:
    memory_id: str
    content: str
    memory_type: str
    semantic_tags: list[str]
    gravity_score: float
    confidence: float
    created_at: float
    last_access_at: float
    source_ref: str | None = None
    access_count: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class EvidenceSignal:
    memory_id: str
    role: str
    raw_score: float
    score: float
    coverage: float
    target_coverage: float
    out_of_base_suspicion: float = 0.0
    intent_alignment: float = 0.0
    semantic_match: float = 0.0
    rejection_reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class EvidenceCalibration:
    intent: str
    domain_family: str
    central_coverage_floor: float
    central_target_floor: float
    support_coverage_floor: float
    support_target_floor: float
    out_of_base_threshold: float
    weak_retrieval_score: float
    tangential_penalty: float
    distractor_penalty: float
    max_tangential_share: float
    confidence_floor: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class SupportSnapshot:
    primary_evidence: list[str] = field(default_factory=list)
    support_evidence: list[str] = field(default_factory=list)
    rejected_evidence: list[dict[str, str]] = field(default_factory=list)
    evidence_snippets: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class LatticeClaim:
    claim_type: str
    text: str
    section: str = ""
    memory_ids: list[str] = field(default_factory=list)
    confidence: float = 0.0
    source: str = "native_lattice"
    claim_id: str = ""
    source_id: str = ""
    source_kind: str = ""
    source_subkind: str = ""
    project_name: str = ""
    path_ref: str = ""
    section_ref: str = ""
    provenance: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class SupportEvaluation:
    primary_evidence_quality: str = "unknown"
    support_evidence_quality: str = "unknown"
    support_snapshot_quality: float = 0.0
    tangential_present: bool = False
    tangential_used: bool = False
    section_grounding: dict[str, float] = field(default_factory=dict)
    phrase_grounding: list[dict[str, Any]] = field(default_factory=list)
    lattice_section_grounding: dict[str, dict[str, Any]] = field(default_factory=dict)
    explicit_claim_grounding: list[dict[str, Any]] = field(default_factory=list)
    native_claim_grounding: list[dict[str, Any]] = field(default_factory=list)
    evidence_usage: dict[str, Any] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class AdaptationSignal:
    action: str
    reason: str
    score: float
    memory_id: str | None = None
    memory_id_a: str | None = None
    memory_id_b: str | None = None
    query: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ContradictionInfo:
    has_conflict: bool = False
    conflict_strength: float = 0.0
    conflicts: list[str] = field(default_factory=list)
    conflict_pairs: list[dict[str, str]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ConflictPairRecord:
    conflict_pair_id: str
    memory_id_a: str
    memory_id_b: str
    support_count: int = 0
    occurrences: int = 0
    last_seen: float = 0.0
    status: str = "watch"
    domain_family: str = "general"
    intent: str = "generic"
    reasons: list[str] = field(default_factory=list)
    related_domains: list[str] = field(default_factory=list)
    related_intents: list[str] = field(default_factory=list)
    relevance_hints: list[str] = field(default_factory=list)
    last_query_family: str = ""
    recency_status: str = "active"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class EvidenceContext:
    status: str
    confidence: float
    signals: list[EvidenceSignal] = field(default_factory=list)
    contradiction: ContradictionInfo = field(default_factory=ContradictionInfo)
    out_of_base_suspicion: float = 0.0
    notes: list[str] = field(default_factory=list)
    intent: str = "generic"
    domain_family: str = "general"
    calibration: EvidenceCalibration | None = None
    support_snapshot: SupportSnapshot = field(default_factory=SupportSnapshot)

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "confidence": self.confidence,
            "signals": [signal.to_dict() for signal in self.signals],
            "contradiction": self.contradiction.to_dict(),
            "out_of_base_suspicion": self.out_of_base_suspicion,
            "notes": self.notes,
            "intent": self.intent,
            "domain_family": self.domain_family,
            "calibration": self.calibration.to_dict() if self.calibration else None,
            "support_snapshot": self.support_snapshot.to_dict(),
        }


@dataclass
class GlyphChunk:
    chunk_id: str
    raw_text_ref: str
    literal_hash: str
    semantic_signature: list[str]
    pattern_signature: list[str]
    concept_edges: list[tuple[str, str, str]]
    compression_level: int
    content: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class HabitPattern:
    habit_id: str
    habit_type: str
    trigger_signature: list[str]
    execution_template: str
    confidence: float
    savings_score: float
    risk_score: float
    validated: bool = False
    support_count: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class EvaluationReport:
    response_quality: float
    consistency_score: float
    retrieval_relevance: float
    epistemic_caution: float
    caution_groundedness: float
    unsupported_confidence: float
    uncertainty_verbosity: float
    tangential_contamination: float
    used_tangential_contamination: float
    support_snapshot_quality: float
    primary_evidence_quality: float
    adaptation_signal_quality: float
    primary_support_grounding: float
    tangential_usage_severity: float
    adjustment_readiness: float
    consolidation_readiness: float
    reversible_governance_quality: float
    conflict_response_discipline: float
    phrase_grounding_quality: float
    memory_inspection_quality: float
    conflict_pair_governance: float
    batch_consolidation_readiness: float
    lattice_section_grounding_quality: float
    human_review_readiness: float
    conflict_pair_response_alignment: float
    adaptation_history_hygiene: float
    explicit_claim_grounding_quality: float
    review_queue_quality: float
    versioned_policy_governance: float
    native_claim_grounding_quality: float
    claim_based_consolidation_readiness: float
    study_source_quality: float
    claim_provenance_quality: float
    source_type_conflict_governance: float
    study_review_queue_quality: float
    provenance_grounding_quality: float
    study_review_decision_quality: float
    approved_claim_ingestion_readiness: float
    source_type_evidence_discipline: float
    study_provenance_memory_quality: float
    study_export_auditability: float
    local_repo_study_governance: float
    license_awareness_quality: float
    study_memory_reversibility: float
    human_audit_report_quality: float
    language_aware_claim_extraction: float
    source_conflict_contract_richness: float
    multi_repo_governance_quality: float
    decision_file_auditability: float
    batch_tombstone_reversibility: float
    study_snapshot_diff_quality: float
    language_extraction_precision: float
    source_conflict_bridge_quality: float
    project_budget_governance: float
    retrieval_impact_audit_quality: float
    governance_cycle_traceability: float
    license_budget_discipline: float
    prechange_risk_signal_quality: float
    project_diff_auditability: float
    cycle_state_governance: float
    cycle_accumulation_quality: float
    retrieval_before_after_audit_quality: float
    budget_override_auditability: float
    human_cycle_review_readiness: float
    cycle_diff_human_quality: float
    cycle_closure_guardrail_quality: float
    override_lifecycle_hygiene: float
    project_query_history_quality: float
    claim_source_diff_human_quality: float
    cycle_aware_retrieval_discipline: float
    cycle_governance_response_alignment: float
    configurable_guardrail_governance: float
    override_cleanup_operability: float
    canonical_query_audit_quality: float
    filtered_human_diff_quality: float
    cycle_state_policy_discipline: float
    decision_file_export_quality: float
    decision_file_roundtrip_quality: float
    decision_validation_quality: float
    query_profile_audit_quality: float
    cleanup_impact_preview_quality: float
    cycle_evidence_competition_discipline: float
    historical_governance_inspection_quality: float
    incremental_decision_validation_quality: float
    decision_correction_hint_quality: float
    query_profile_inheritance_quality: float
    balanced_history_sampling_quality: float
    cleanup_batch_operability: float
    aggregated_historical_inspection_quality: float
    suggested_patch_quality: float
    patch_roundtrip_governance: float
    query_profile_hierarchy_quality: float
    pending_cleanup_batch_hygiene: float
    provenance_trust_competition_discipline: float
    governance_dashboard_quality: float
    patch_preview_operability: float
    batch_patch_governance_quality: float
    markdown_dashboard_quality: float
    canonical_window_sampling_quality: float
    ledger_retention_hygiene: float
    configurable_competition_weight_quality: float
    preview_promotion_governance: float
    guided_study_mode_quality: float
    period_dashboard_quality: float
    ledger_compaction_hygiene: float
    project_budget_competition_weight_quality: float
    end_to_end_study_flow_readiness: float
    guided_checkpoint_governance: float
    persisted_dashboard_auditability: float
    historical_compaction_snapshot_quality: float
    release_aware_sampling_quality: float
    retrieval_competition_audit_quality: float
    staged_study_flow_operability: float
    study_to_ask_bridge_quality: float
    grounded_support_snapshot_quality: float
    conflict_aware_answer_quality: float
    competition_audit_visibility: float
    evidence_handoff_integrity: float
    retrieval_to_response_alignment: float
    primary_evidence_selection_quality: float
    source_kind_disagreement_clarity: float
    conflict_explanation_quality: float
    ask_competition_audit_exposure: float
    support_snapshot_snippet_quality: float
    seeded_study_validation_operability: float
    structured_disagreement_quality: float
    markdown_conflict_audit_quality: float
    project_source_preference_governance: float
    readme_path_calibration_quality: float
    code_test_conflict_resolution_discipline: float
    end_to_end_validation_operability: float
    disagreement_id_stability: float
    grouped_conflict_compactness: float
    markdown_report_persistence_quality: float
    source_ref_policy_resolution_quality: float
    normative_readme_calibration_quality: float
    project_baseline_regression_operability: float
    custom_fixture_seed_operability: float
    fixture_validation_clarity: float
    semantic_fixture_schema_governance: float
    manifest_seed_operability: float
    package_to_fixture_conversion_quality: float
    baseline_markdown_comparison_quality: float
    recent_ask_audit_filter_quality: float
    migrated_cluster_stability: float
    smoke_validation_reproducibility: float
    schema_documentation_readiness: float
    explicit_schema_migration_quality: float
    yaml_manifest_operability: float
    section_aware_memory_build_quality: float
    derived_memory_metadata_quality: float
    baseline_markdown_readability: float
    smoke_ci_signal_quality: float
    validation_failure_taxonomy_quality: float
    compute_cost: float
    novelty_score: float
    final_wis: float
    issues: list[str] = field(default_factory=list)
    adaptation_recommendations: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class UpdateDecision:
    action: str
    reason: str
    patch_signature: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class HardwareProfile:
    cpu_count: int
    total_ram_mb: int
    available_ram_mb: int
    disk_free_mb: int
    platform: str
    python_version: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class InferenceResult:
    response_text: str
    plan: CognitivePlan
    report: EvaluationReport
    memories: list[MemoryItem]
    habits: list[HabitPattern]
    lattice_claims: list[LatticeClaim] = field(default_factory=list)
    retrieval_competition_audit: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "response_text": self.response_text,
            "plan": self.plan.to_dict(),
            "report": self.report.to_dict(),
            "memories": [m.to_dict() for m in self.memories],
            "habits": [h.to_dict() for h in self.habits],
            "lattice_claims": [claim.to_dict() for claim in self.lattice_claims],
            "retrieval_competition_audit": self.retrieval_competition_audit,
        }


@dataclass
class StudySource:
    source_id: str
    source_kind: str
    source_subkind: str = ""
    project_name: str = ""
    path_ref: str = ""
    section_ref: str = ""
    language: str = ""
    domain: str = "general"
    trust_hints: list[str] = field(default_factory=list)
    license: str = ""
    freshness_hints: list[str] = field(default_factory=list)
    content: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class StudyClaim:
    claim_id: str
    claim_type: str
    text: str
    source_id: str
    source_kind: str
    source_subkind: str = ""
    project_name: str = ""
    path_ref: str = ""
    section_ref: str = ""
    language: str = ""
    domain: str = "general"
    trust_score: float = 0.0
    reliability: str = "unknown"
    review_required: bool = False
    evidence_role: str = "available"
    conflict_flags: list[str] = field(default_factory=list)
    source_quality: float = 0.0
    review_status: str = "suggested"
    decision: str = ""
    approved_at: float = 0.0
    ingested_memory_id: str = ""
    provenance: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class StudyConflictRecord:
    conflict_id: str
    claim_id_a: str
    claim_id_b: str
    source_id_a: str
    source_id_b: str
    conflict_type: str
    source_types: list[str] = field(default_factory=list)
    reason: str = ""
    status: str = "watch"
    domain: str = "general"
    severity: str = "medium"
    active: bool = True
    confidence_hint: float = 0.5
    preferred_source_hint: str = ""
    affected_claim_ids: list[str] = field(default_factory=list)
    affected_memory_ids: list[str] = field(default_factory=list)
    policy_hint: str = ""
    global_conflict_ids: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class StudyReviewDecision:
    queue_token: str
    review_id: str
    item_type: str
    decision: str
    reason: str = ""
    run_id: str = ""
    timestamp: float = 0.0
    source_id: str = ""
    claim_id: str = ""
    conflict_id: str = ""
    comment: str = ""
    reviewer: str = ""
    priority: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class StudyIngestionRecord:
    run_id: str
    queue_token: str
    review_id: str
    claim_id: str
    memory_id: str
    source_id: str
    source_kind: str
    source_subkind: str = ""
    project_name: str = ""
    path_ref: str = ""
    section_ref: str = ""
    status: str = "ingested"
    timestamp: float = 0.0
    provenance: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
