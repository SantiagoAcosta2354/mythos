from __future__ import annotations

from pathlib import Path
import tempfile

from mythos_core.runtime.session import MythosSession
from mythos_core.shared.json_io import read_json


PHASE6A_AVERAGE_WIS = 0.7082
PRACTICAL_REGRESSION_FLOOR = 0.66
CATEGORY_FLOORS = {
    "definition": 0.64,
    "comparison": 0.68,
    "mechanism": 0.64,
}
DEFAULT_CASE_FLOOR = 0.58
DEFAULT_RETRIEVAL_FLOOR = 0.20
DEFAULT_RESPONSE_FLOOR = 0.45
DEFAULT_CAUTION_FLOOR = 0.50
DEFAULT_CAUTION_GROUNDEDNESS_FLOOR = 0.45
DEFAULT_UNSUPPORTED_CONFIDENCE_CEILING = 0.60
DEFAULT_UNCERTAINTY_VERBOSITY_CEILING = 0.85
DEFAULT_TANGENTIAL_CONTAMINATION_CEILING = 1.0
DEFAULT_USED_TANGENTIAL_CEILING = 1.0
DEFAULT_SUPPORT_SNAPSHOT_FLOOR = 0.0
DEFAULT_PRIMARY_EVIDENCE_FLOOR = 0.0
DEFAULT_ADAPTATION_SIGNAL_FLOOR = 0.0
DEFAULT_ADJUSTMENT_READINESS_FLOOR = 0.0
DEFAULT_TANGENTIAL_SEVERITY_CEILING = 1.0
DEFAULT_CONSOLIDATION_READINESS_FLOOR = 0.0
DEFAULT_REVERSIBLE_GOVERNANCE_FLOOR = 0.0
DEFAULT_CONFLICT_RESPONSE_FLOOR = 0.0
DEFAULT_PHRASE_GROUNDING_FLOOR = 0.0
DEFAULT_MEMORY_INSPECTION_FLOOR = 0.0
DEFAULT_CONFLICT_PAIR_GOVERNANCE_FLOOR = 0.0
DEFAULT_BATCH_CONSOLIDATION_FLOOR = 0.0
DEFAULT_LATTICE_SECTION_GROUNDING_FLOOR = 0.0
DEFAULT_HUMAN_REVIEW_FLOOR = 0.0
DEFAULT_CONFLICT_PAIR_ALIGNMENT_FLOOR = 0.0
DEFAULT_ADAPTATION_HISTORY_HYGIENE_FLOOR = 0.0
DEFAULT_EXPLICIT_CLAIM_GROUNDING_FLOOR = 0.0
DEFAULT_REVIEW_QUEUE_FLOOR = 0.0
DEFAULT_VERSIONED_POLICY_FLOOR = 0.0
DEFAULT_NATIVE_CLAIM_GROUNDING_FLOOR = 0.0
DEFAULT_CLAIM_CONSOLIDATION_FLOOR = 0.0
DEFAULT_STUDY_SOURCE_FLOOR = 0.0
DEFAULT_CLAIM_PROVENANCE_FLOOR = 0.0
DEFAULT_SOURCE_TYPE_CONFLICT_FLOOR = 0.0
DEFAULT_STUDY_REVIEW_QUEUE_FLOOR = 0.0
DEFAULT_PROVENANCE_GROUNDING_FLOOR = 0.0
DEFAULT_STUDY_REVIEW_DECISION_FLOOR = 0.0
DEFAULT_APPROVED_CLAIM_INGESTION_FLOOR = 0.0
DEFAULT_SOURCE_TYPE_EVIDENCE_DISCIPLINE_FLOOR = 0.0
DEFAULT_STUDY_PROVENANCE_MEMORY_FLOOR = 0.0
DEFAULT_STUDY_EXPORT_AUDITABILITY_FLOOR = 0.0
DEFAULT_LOCAL_REPO_STUDY_GOVERNANCE_FLOOR = 0.0
DEFAULT_LICENSE_AWARENESS_FLOOR = 0.0
DEFAULT_STUDY_MEMORY_REVERSIBILITY_FLOOR = 0.0
DEFAULT_HUMAN_AUDIT_REPORT_FLOOR = 0.0
DEFAULT_LANGUAGE_AWARE_EXTRACTION_FLOOR = 0.0
DEFAULT_SOURCE_CONFLICT_CONTRACT_FLOOR = 0.0
DEFAULT_MULTI_REPO_GOVERNANCE_FLOOR = 0.0
DEFAULT_DECISION_FILE_AUDITABILITY_FLOOR = 0.0
DEFAULT_BATCH_TOMBSTONE_REVERSIBILITY_FLOOR = 0.0
DEFAULT_STUDY_SNAPSHOT_DIFF_FLOOR = 0.0
DEFAULT_LANGUAGE_EXTRACTION_PRECISION_FLOOR = 0.0
DEFAULT_SOURCE_CONFLICT_BRIDGE_FLOOR = 0.0
DEFAULT_PROJECT_BUDGET_GOVERNANCE_FLOOR = 0.0
DEFAULT_RETRIEVAL_IMPACT_AUDIT_FLOOR = 0.0
DEFAULT_GOVERNANCE_CYCLE_TRACEABILITY_FLOOR = 0.0
DEFAULT_LICENSE_BUDGET_DISCIPLINE_FLOOR = 0.0
DEFAULT_PRECHANGE_RISK_SIGNAL_FLOOR = 0.0
DEFAULT_PROJECT_DIFF_AUDITABILITY_FLOOR = 0.0
DEFAULT_CYCLE_STATE_GOVERNANCE_FLOOR = 0.0
DEFAULT_CYCLE_ACCUMULATION_FLOOR = 0.0
DEFAULT_RETRIEVAL_BEFORE_AFTER_FLOOR = 0.0
DEFAULT_BUDGET_OVERRIDE_AUDITABILITY_FLOOR = 0.0
DEFAULT_HUMAN_CYCLE_REVIEW_FLOOR = 0.0
DEFAULT_CYCLE_DIFF_HUMAN_FLOOR = 0.0
DEFAULT_CYCLE_CLOSURE_GUARDRAIL_FLOOR = 0.0
DEFAULT_OVERRIDE_LIFECYCLE_HYGIENE_FLOOR = 0.0
DEFAULT_PROJECT_QUERY_HISTORY_FLOOR = 0.0
DEFAULT_CLAIM_SOURCE_DIFF_HUMAN_FLOOR = 0.0
DEFAULT_CYCLE_AWARE_RETRIEVAL_FLOOR = 0.0
DEFAULT_CYCLE_GOVERNANCE_RESPONSE_FLOOR = 0.0
DEFAULT_CONFIGURABLE_GUARDRAIL_FLOOR = 0.0
DEFAULT_OVERRIDE_CLEANUP_OPERABILITY_FLOOR = 0.0
DEFAULT_CANONICAL_QUERY_AUDIT_FLOOR = 0.0
DEFAULT_FILTERED_HUMAN_DIFF_FLOOR = 0.0
DEFAULT_CYCLE_STATE_POLICY_FLOOR = 0.0
DEFAULT_DECISION_FILE_EXPORT_FLOOR = 0.0
DEFAULT_DECISION_FILE_ROUNDTRIP_FLOOR = 0.0
DEFAULT_DECISION_VALIDATION_FLOOR = 0.0
DEFAULT_QUERY_PROFILE_AUDIT_FLOOR = 0.0
DEFAULT_CLEANUP_IMPACT_PREVIEW_FLOOR = 0.0
DEFAULT_CYCLE_EVIDENCE_COMPETITION_FLOOR = 0.0
DEFAULT_HISTORICAL_GOVERNANCE_INSPECTION_FLOOR = 0.0
DEFAULT_INCREMENTAL_DECISION_VALIDATION_FLOOR = 0.0
DEFAULT_DECISION_CORRECTION_HINT_FLOOR = 0.0
DEFAULT_QUERY_PROFILE_INHERITANCE_FLOOR = 0.0
DEFAULT_BALANCED_HISTORY_SAMPLING_FLOOR = 0.0
DEFAULT_CLEANUP_BATCH_OPERABILITY_FLOOR = 0.0
DEFAULT_AGGREGATED_HISTORY_INSPECTION_FLOOR = 0.0
DEFAULT_SUGGESTED_PATCH_FLOOR = 0.0
DEFAULT_PATCH_ROUNDTRIP_FLOOR = 0.0
DEFAULT_QUERY_PROFILE_HIERARCHY_FLOOR = 0.0
DEFAULT_PENDING_CLEANUP_BATCH_HYGIENE_FLOOR = 0.0
DEFAULT_PROVENANCE_TRUST_COMPETITION_FLOOR = 0.0
DEFAULT_GOVERNANCE_DASHBOARD_FLOOR = 0.0
DEFAULT_PATCH_PREVIEW_OPERABILITY_FLOOR = 0.0
DEFAULT_BATCH_PATCH_GOVERNANCE_FLOOR = 0.0
DEFAULT_MARKDOWN_DASHBOARD_FLOOR = 0.0
DEFAULT_CANONICAL_WINDOW_SAMPLING_FLOOR = 0.0
DEFAULT_LEDGER_RETENTION_HYGIENE_FLOOR = 0.0
DEFAULT_CONFIGURABLE_COMPETITION_WEIGHT_FLOOR = 0.0
DEFAULT_PREVIEW_PROMOTION_GOVERNANCE_FLOOR = 0.0
DEFAULT_GUIDED_STUDY_MODE_FLOOR = 0.0
DEFAULT_PERIOD_DASHBOARD_FLOOR = 0.0
DEFAULT_LEDGER_COMPACTION_HYGIENE_FLOOR = 0.0
DEFAULT_PROJECT_BUDGET_COMPETITION_WEIGHT_FLOOR = 0.0
DEFAULT_END_TO_END_STUDY_FLOW_FLOOR = 0.0
DEFAULT_GUIDED_CHECKPOINT_GOVERNANCE_FLOOR = 0.0
DEFAULT_PERSISTED_DASHBOARD_AUDITABILITY_FLOOR = 0.0
DEFAULT_HISTORICAL_COMPACTION_SNAPSHOT_FLOOR = 0.0
DEFAULT_RELEASE_AWARE_SAMPLING_FLOOR = 0.0
DEFAULT_RETRIEVAL_COMPETITION_AUDIT_FLOOR = 0.0
DEFAULT_STAGED_STUDY_FLOW_OPERABILITY_FLOOR = 0.0
DEFAULT_STUDY_TO_ASK_BRIDGE_FLOOR = 0.0
DEFAULT_GROUNDED_SUPPORT_SNAPSHOT_FLOOR = 0.0
DEFAULT_CONFLICT_AWARE_ANSWER_FLOOR = 0.0
DEFAULT_COMPETITION_AUDIT_VISIBILITY_FLOOR = 0.0
DEFAULT_EVIDENCE_HANDOFF_INTEGRITY_FLOOR = 0.0
DEFAULT_RETRIEVAL_TO_RESPONSE_ALIGNMENT_FLOOR = 0.0
DEFAULT_PRIMARY_EVIDENCE_SELECTION_FLOOR = 0.0
DEFAULT_SOURCE_KIND_DISAGREEMENT_FLOOR = 0.0
DEFAULT_CONFLICT_EXPLANATION_FLOOR = 0.0
DEFAULT_ASK_COMPETITION_AUDIT_EXPOSURE_FLOOR = 0.0
DEFAULT_SUPPORT_SNAPSHOT_SNIPPET_FLOOR = 0.0
DEFAULT_SEEDED_STUDY_VALIDATION_FLOOR = 0.0
DEFAULT_STRUCTURED_DISAGREEMENT_FLOOR = 0.0
DEFAULT_MARKDOWN_CONFLICT_AUDIT_FLOOR = 0.0
DEFAULT_PROJECT_SOURCE_PREFERENCE_FLOOR = 0.0
DEFAULT_README_PATH_CALIBRATION_FLOOR = 0.0
DEFAULT_CODE_TEST_CONFLICT_RESOLUTION_FLOOR = 0.0
DEFAULT_END_TO_END_VALIDATION_OPERABILITY_FLOOR = 0.0
DEFAULT_DISAGREEMENT_ID_STABILITY_FLOOR = 0.0
DEFAULT_GROUPED_CONFLICT_COMPACTNESS_FLOOR = 0.0
DEFAULT_MARKDOWN_REPORT_PERSISTENCE_FLOOR = 0.0
DEFAULT_SOURCE_REF_POLICY_RESOLUTION_FLOOR = 0.0
DEFAULT_NORMATIVE_README_CALIBRATION_FLOOR = 0.0
DEFAULT_PROJECT_BASELINE_REGRESSION_FLOOR = 0.0
DEFAULT_CUSTOM_FIXTURE_SEED_FLOOR = 0.0
DEFAULT_FIXTURE_VALIDATION_CLARITY_FLOOR = 0.0
DEFAULT_SEMANTIC_FIXTURE_SCHEMA_FLOOR = 0.0
DEFAULT_MANIFEST_SEED_OPERABILITY_FLOOR = 0.0
DEFAULT_PACKAGE_TO_FIXTURE_CONVERSION_FLOOR = 0.0
DEFAULT_BASELINE_MARKDOWN_COMPARISON_FLOOR = 0.0
DEFAULT_RECENT_ASK_AUDIT_FILTER_FLOOR = 0.0
DEFAULT_MIGRATED_CLUSTER_STABILITY_FLOOR = 0.0
DEFAULT_SMOKE_VALIDATION_REPRODUCIBILITY_FLOOR = 0.0
DEFAULT_SCHEMA_DOCUMENTATION_READINESS_FLOOR = 0.0
DEFAULT_EXPLICIT_SCHEMA_MIGRATION_FLOOR = 0.0
DEFAULT_YAML_MANIFEST_OPERABILITY_FLOOR = 0.0
DEFAULT_SECTION_AWARE_MEMORY_BUILD_FLOOR = 0.0
DEFAULT_DERIVED_MEMORY_METADATA_FLOOR = 0.0
DEFAULT_BASELINE_MARKDOWN_READABILITY_FLOOR = 0.0
DEFAULT_SMOKE_CI_SIGNAL_FLOOR = 0.0
DEFAULT_VALIDATION_FAILURE_TAXONOMY_FLOOR = 0.0


def _fixture_path(root: Path) -> Path:
    root_fixture = root / "data" / "fixtures" / "seed_knowledge.json"
    if root_fixture.exists():
        return root_fixture
    return Path(__file__).resolve().parents[2] / "data" / "fixtures" / "seed_knowledge.json"


def load_benchmark_cases(root: Path) -> list[dict[str, object]]:
    payload = read_json(_fixture_path(root), default=[])
    if not isinstance(payload, list):
        return []
    return [case for case in payload if isinstance(case, dict) and "knowledge" in case and "query" in case]


def _category_summary(reports: list[dict[str, object]]) -> dict[str, dict[str, object]]:
    grouped: dict[str, list[dict[str, object]]] = {}
    for report in reports:
        grouped.setdefault(str(report["category"]), []).append(report)

    summary: dict[str, dict[str, object]] = {}
    for category, items in grouped.items():
        average_wis = round(sum(float(item["wis"]) for item in items) / len(items), 4)
        floor = CATEGORY_FLOORS.get(category, PRACTICAL_REGRESSION_FLOOR)
        summary[category] = {
            "count": len(items),
            "average_wis": average_wis,
            "floor": floor,
            "passed": average_wis >= floor,
        }
    return summary


def _regression_summary(
    average_wis: float,
    categories: dict[str, dict[str, object]],
    cases: list[dict[str, object]],
) -> dict[str, object]:
    global_passed = average_wis >= PRACTICAL_REGRESSION_FLOOR
    category_failures = [
        category for category, item in categories.items()
        if not bool(item["passed"])
    ]
    case_failures = [
        str(item["case_id"]) for item in cases
        if not bool(item["passed"])
    ]
    metric_failures = [
        {
            "case_id": str(item["case_id"]),
            "metrics": [
                metric
                for metric in [
                    "wis",
                    "retrieval_relevance",
                    "response_quality",
                    "epistemic_caution",
                    "caution_groundedness",
                    "unsupported_confidence",
                    "uncertainty_verbosity",
                    "tangential_contamination",
                    "used_tangential_contamination",
                    "support_snapshot_quality",
                    "primary_evidence_quality",
                    "adaptation_signal_quality",
                    "adjustment_readiness",
                    "tangential_usage_severity",
                    "consolidation_readiness",
                    "reversible_governance_quality",
                    "conflict_response_discipline",
                    "phrase_grounding_quality",
                    "memory_inspection_quality",
                    "conflict_pair_governance",
                    "batch_consolidation_readiness",
                    "lattice_section_grounding_quality",
                    "human_review_readiness",
                    "conflict_pair_response_alignment",
                    "adaptation_history_hygiene",
                    "explicit_claim_grounding_quality",
                    "review_queue_quality",
                    "versioned_policy_governance",
                    "native_claim_grounding_quality",
                    "claim_based_consolidation_readiness",
                    "study_source_quality",
                    "claim_provenance_quality",
                    "source_type_conflict_governance",
                    "study_review_queue_quality",
                    "provenance_grounding_quality",
                    "study_review_decision_quality",
                    "approved_claim_ingestion_readiness",
                    "source_type_evidence_discipline",
                    "study_provenance_memory_quality",
                    "study_export_auditability",
                    "local_repo_study_governance",
                    "license_awareness_quality",
                    "study_memory_reversibility",
                    "human_audit_report_quality",
                    "language_aware_claim_extraction",
                    "source_conflict_contract_richness",
                    "multi_repo_governance_quality",
                    "decision_file_auditability",
                    "batch_tombstone_reversibility",
                    "study_snapshot_diff_quality",
                    "language_extraction_precision",
                    "source_conflict_bridge_quality",
                    "project_budget_governance",
                    "retrieval_impact_audit_quality",
                    "governance_cycle_traceability",
                    "license_budget_discipline",
                    "prechange_risk_signal_quality",
                    "project_diff_auditability",
                    "cycle_state_governance",
                    "cycle_accumulation_quality",
                    "retrieval_before_after_audit_quality",
                    "budget_override_auditability",
                    "human_cycle_review_readiness",
                    "cycle_diff_human_quality",
                    "cycle_closure_guardrail_quality",
                    "override_lifecycle_hygiene",
                    "project_query_history_quality",
                    "claim_source_diff_human_quality",
                    "cycle_aware_retrieval_discipline",
                    "cycle_governance_response_alignment",
                    "configurable_guardrail_governance",
                    "override_cleanup_operability",
                    "canonical_query_audit_quality",
                    "filtered_human_diff_quality",
                    "cycle_state_policy_discipline",
                    "decision_file_export_quality",
                    "decision_file_roundtrip_quality",
                    "decision_validation_quality",
                    "query_profile_audit_quality",
                    "cleanup_impact_preview_quality",
                    "cycle_evidence_competition_discipline",
                    "historical_governance_inspection_quality",
                    "incremental_decision_validation_quality",
                    "decision_correction_hint_quality",
                    "query_profile_inheritance_quality",
                    "balanced_history_sampling_quality",
                    "cleanup_batch_operability",
                    "aggregated_historical_inspection_quality",
                    "suggested_patch_quality",
                    "patch_roundtrip_governance",
                    "query_profile_hierarchy_quality",
                    "pending_cleanup_batch_hygiene",
                    "provenance_trust_competition_discipline",
                    "governance_dashboard_quality",
                    "patch_preview_operability",
                    "batch_patch_governance_quality",
                    "markdown_dashboard_quality",
                    "canonical_window_sampling_quality",
                    "ledger_retention_hygiene",
                    "configurable_competition_weight_quality",
                    "preview_promotion_governance",
                    "guided_study_mode_quality",
                    "period_dashboard_quality",
                    "ledger_compaction_hygiene",
                    "project_budget_competition_weight_quality",
                    "end_to_end_study_flow_readiness",
                    "guided_checkpoint_governance",
                    "persisted_dashboard_auditability",
                    "historical_compaction_snapshot_quality",
                    "release_aware_sampling_quality",
                    "retrieval_competition_audit_quality",
                    "staged_study_flow_operability",
                    "study_to_ask_bridge_quality",
                    "grounded_support_snapshot_quality",
                    "conflict_aware_answer_quality",
                    "competition_audit_visibility",
                    "evidence_handoff_integrity",
                    "retrieval_to_response_alignment",
                    "primary_evidence_selection_quality",
                    "source_kind_disagreement_clarity",
                    "conflict_explanation_quality",
                    "ask_competition_audit_exposure",
                    "support_snapshot_snippet_quality",
                    "seeded_study_validation_operability",
                    "structured_disagreement_quality",
                    "markdown_conflict_audit_quality",
                    "project_source_preference_governance",
                    "readme_path_calibration_quality",
                    "code_test_conflict_resolution_discipline",
                    "end_to_end_validation_operability",
                    "disagreement_id_stability",
                    "grouped_conflict_compactness",
                    "markdown_report_persistence_quality",
                    "source_ref_policy_resolution_quality",
                    "normative_readme_calibration_quality",
                    "project_baseline_regression_operability",
                    "custom_fixture_seed_operability",
                    "fixture_validation_clarity",
                    "semantic_fixture_schema_governance",
                    "manifest_seed_operability",
                    "package_to_fixture_conversion_quality",
                    "baseline_markdown_comparison_quality",
                    "recent_ask_audit_filter_quality",
                    "migrated_cluster_stability",
                    "smoke_validation_reproducibility",
                    "schema_documentation_readiness",
                    "explicit_schema_migration_quality",
                    "yaml_manifest_operability",
                    "section_aware_memory_build_quality",
                    "derived_memory_metadata_quality",
                    "baseline_markdown_readability",
                    "smoke_ci_signal_quality",
                    "validation_failure_taxonomy_quality",
                ]
                if not bool(item["metric_passed"].get(metric, True))
            ],
        }
        for item in cases
        if not all(bool(value) for value in item["metric_passed"].values())
    ]
    return {
        "global": {
            "average_wis": average_wis,
            "floor": PRACTICAL_REGRESSION_FLOOR,
            "passed": global_passed,
        },
        "category_failures": category_failures,
        "case_failures": case_failures,
        "metric_failures": metric_failures,
        "passed": global_passed and not category_failures and not case_failures and not metric_failures,
    }


def run_internal_benchmarks(session: MythosSession, debug: bool = False) -> dict[str, object]:
    from mythos_core.runtime.pipeline import ingest_text, run_request
    from mythos_core.shared.logging import clear_events, recent_events

    cases = load_benchmark_cases(session.root)
    with tempfile.TemporaryDirectory(prefix="mythos_benchmark_") as tmp:
        bench_session = MythosSession(root=Path(tmp))
        reports = []
        for case in cases:
            if debug:
                clear_events()
            ingest_text(session=bench_session, text=str(case["knowledge"]), source_name=f"fixture:{case.get('id', 'case')}")
            result = run_request(session=bench_session, text=str(case["query"]), allow_learning=False, budget_hint="balanced")
            floor = float(case.get("floor", CATEGORY_FLOORS.get(str(case.get("category", "")), DEFAULT_CASE_FLOOR)))
            retrieval_floor = float(case.get("retrieval_floor", DEFAULT_RETRIEVAL_FLOOR))
            response_floor = float(case.get("response_floor", DEFAULT_RESPONSE_FLOOR))
            caution_floor = float(case.get("caution_floor", DEFAULT_CAUTION_FLOOR))
            caution_groundedness_floor = float(case.get("caution_groundedness_floor", DEFAULT_CAUTION_GROUNDEDNESS_FLOOR))
            unsupported_confidence_ceiling = float(case.get("unsupported_confidence_ceiling", DEFAULT_UNSUPPORTED_CONFIDENCE_CEILING))
            uncertainty_verbosity_ceiling = float(case.get("uncertainty_verbosity_ceiling", DEFAULT_UNCERTAINTY_VERBOSITY_CEILING))
            tangential_contamination_ceiling = float(case.get("tangential_contamination_ceiling", DEFAULT_TANGENTIAL_CONTAMINATION_CEILING))
            used_tangential_ceiling = float(case.get("used_tangential_ceiling", DEFAULT_USED_TANGENTIAL_CEILING))
            support_snapshot_floor = float(case.get("support_snapshot_floor", DEFAULT_SUPPORT_SNAPSHOT_FLOOR))
            primary_evidence_floor = float(case.get("primary_evidence_floor", DEFAULT_PRIMARY_EVIDENCE_FLOOR))
            adaptation_signal_floor = float(case.get("adaptation_signal_floor", DEFAULT_ADAPTATION_SIGNAL_FLOOR))
            adjustment_readiness_floor = float(case.get("adjustment_readiness_floor", DEFAULT_ADJUSTMENT_READINESS_FLOOR))
            tangential_usage_severity_ceiling = float(case.get("tangential_usage_severity_ceiling", DEFAULT_TANGENTIAL_SEVERITY_CEILING))
            consolidation_readiness_floor = float(case.get("consolidation_readiness_floor", DEFAULT_CONSOLIDATION_READINESS_FLOOR))
            reversible_governance_floor = float(case.get("reversible_governance_floor", DEFAULT_REVERSIBLE_GOVERNANCE_FLOOR))
            conflict_response_floor = float(case.get("conflict_response_floor", DEFAULT_CONFLICT_RESPONSE_FLOOR))
            phrase_grounding_floor = float(case.get("phrase_grounding_floor", DEFAULT_PHRASE_GROUNDING_FLOOR))
            memory_inspection_floor = float(case.get("memory_inspection_floor", DEFAULT_MEMORY_INSPECTION_FLOOR))
            conflict_pair_governance_floor = float(case.get("conflict_pair_governance_floor", DEFAULT_CONFLICT_PAIR_GOVERNANCE_FLOOR))
            batch_consolidation_floor = float(case.get("batch_consolidation_floor", DEFAULT_BATCH_CONSOLIDATION_FLOOR))
            lattice_section_grounding_floor = float(case.get("lattice_section_grounding_floor", DEFAULT_LATTICE_SECTION_GROUNDING_FLOOR))
            human_review_floor = float(case.get("human_review_floor", DEFAULT_HUMAN_REVIEW_FLOOR))
            conflict_pair_alignment_floor = float(case.get("conflict_pair_alignment_floor", DEFAULT_CONFLICT_PAIR_ALIGNMENT_FLOOR))
            adaptation_history_hygiene_floor = float(case.get("adaptation_history_hygiene_floor", DEFAULT_ADAPTATION_HISTORY_HYGIENE_FLOOR))
            explicit_claim_grounding_floor = float(case.get("explicit_claim_grounding_floor", DEFAULT_EXPLICIT_CLAIM_GROUNDING_FLOOR))
            review_queue_floor = float(case.get("review_queue_floor", DEFAULT_REVIEW_QUEUE_FLOOR))
            versioned_policy_floor = float(case.get("versioned_policy_floor", DEFAULT_VERSIONED_POLICY_FLOOR))
            native_claim_grounding_floor = float(case.get("native_claim_grounding_floor", DEFAULT_NATIVE_CLAIM_GROUNDING_FLOOR))
            claim_consolidation_floor = float(case.get("claim_consolidation_floor", DEFAULT_CLAIM_CONSOLIDATION_FLOOR))
            study_source_floor = float(case.get("study_source_floor", DEFAULT_STUDY_SOURCE_FLOOR))
            claim_provenance_floor = float(case.get("claim_provenance_floor", DEFAULT_CLAIM_PROVENANCE_FLOOR))
            source_type_conflict_floor = float(case.get("source_type_conflict_floor", DEFAULT_SOURCE_TYPE_CONFLICT_FLOOR))
            study_review_queue_floor = float(case.get("study_review_queue_floor", DEFAULT_STUDY_REVIEW_QUEUE_FLOOR))
            provenance_grounding_floor = float(case.get("provenance_grounding_floor", DEFAULT_PROVENANCE_GROUNDING_FLOOR))
            study_review_decision_floor = float(case.get("study_review_decision_floor", DEFAULT_STUDY_REVIEW_DECISION_FLOOR))
            approved_claim_ingestion_floor = float(case.get("approved_claim_ingestion_floor", DEFAULT_APPROVED_CLAIM_INGESTION_FLOOR))
            source_type_evidence_discipline_floor = float(case.get("source_type_evidence_discipline_floor", DEFAULT_SOURCE_TYPE_EVIDENCE_DISCIPLINE_FLOOR))
            study_provenance_memory_floor = float(case.get("study_provenance_memory_floor", DEFAULT_STUDY_PROVENANCE_MEMORY_FLOOR))
            study_export_auditability_floor = float(case.get("study_export_auditability_floor", DEFAULT_STUDY_EXPORT_AUDITABILITY_FLOOR))
            local_repo_study_governance_floor = float(case.get("local_repo_study_governance_floor", DEFAULT_LOCAL_REPO_STUDY_GOVERNANCE_FLOOR))
            license_awareness_floor = float(case.get("license_awareness_floor", DEFAULT_LICENSE_AWARENESS_FLOOR))
            study_memory_reversibility_floor = float(case.get("study_memory_reversibility_floor", DEFAULT_STUDY_MEMORY_REVERSIBILITY_FLOOR))
            human_audit_report_floor = float(case.get("human_audit_report_floor", DEFAULT_HUMAN_AUDIT_REPORT_FLOOR))
            language_aware_extraction_floor = float(case.get("language_aware_extraction_floor", DEFAULT_LANGUAGE_AWARE_EXTRACTION_FLOOR))
            source_conflict_contract_floor = float(case.get("source_conflict_contract_floor", DEFAULT_SOURCE_CONFLICT_CONTRACT_FLOOR))
            multi_repo_governance_floor = float(case.get("multi_repo_governance_floor", DEFAULT_MULTI_REPO_GOVERNANCE_FLOOR))
            decision_file_auditability_floor = float(case.get("decision_file_auditability_floor", DEFAULT_DECISION_FILE_AUDITABILITY_FLOOR))
            batch_tombstone_reversibility_floor = float(case.get("batch_tombstone_reversibility_floor", DEFAULT_BATCH_TOMBSTONE_REVERSIBILITY_FLOOR))
            study_snapshot_diff_floor = float(case.get("study_snapshot_diff_floor", DEFAULT_STUDY_SNAPSHOT_DIFF_FLOOR))
            language_extraction_precision_floor = float(case.get("language_extraction_precision_floor", DEFAULT_LANGUAGE_EXTRACTION_PRECISION_FLOOR))
            source_conflict_bridge_floor = float(case.get("source_conflict_bridge_floor", DEFAULT_SOURCE_CONFLICT_BRIDGE_FLOOR))
            project_budget_governance_floor = float(case.get("project_budget_governance_floor", DEFAULT_PROJECT_BUDGET_GOVERNANCE_FLOOR))
            retrieval_impact_audit_floor = float(case.get("retrieval_impact_audit_floor", DEFAULT_RETRIEVAL_IMPACT_AUDIT_FLOOR))
            governance_cycle_traceability_floor = float(case.get("governance_cycle_traceability_floor", DEFAULT_GOVERNANCE_CYCLE_TRACEABILITY_FLOOR))
            license_budget_discipline_floor = float(case.get("license_budget_discipline_floor", DEFAULT_LICENSE_BUDGET_DISCIPLINE_FLOOR))
            prechange_risk_signal_floor = float(case.get("prechange_risk_signal_floor", DEFAULT_PRECHANGE_RISK_SIGNAL_FLOOR))
            project_diff_auditability_floor = float(case.get("project_diff_auditability_floor", DEFAULT_PROJECT_DIFF_AUDITABILITY_FLOOR))
            cycle_state_governance_floor = float(case.get("cycle_state_governance_floor", DEFAULT_CYCLE_STATE_GOVERNANCE_FLOOR))
            cycle_accumulation_floor = float(case.get("cycle_accumulation_floor", DEFAULT_CYCLE_ACCUMULATION_FLOOR))
            retrieval_before_after_floor = float(case.get("retrieval_before_after_floor", DEFAULT_RETRIEVAL_BEFORE_AFTER_FLOOR))
            budget_override_auditability_floor = float(case.get("budget_override_auditability_floor", DEFAULT_BUDGET_OVERRIDE_AUDITABILITY_FLOOR))
            human_cycle_review_floor = float(case.get("human_cycle_review_floor", DEFAULT_HUMAN_CYCLE_REVIEW_FLOOR))
            cycle_diff_human_floor = float(case.get("cycle_diff_human_floor", DEFAULT_CYCLE_DIFF_HUMAN_FLOOR))
            cycle_closure_guardrail_floor = float(case.get("cycle_closure_guardrail_floor", DEFAULT_CYCLE_CLOSURE_GUARDRAIL_FLOOR))
            override_lifecycle_hygiene_floor = float(case.get("override_lifecycle_hygiene_floor", DEFAULT_OVERRIDE_LIFECYCLE_HYGIENE_FLOOR))
            project_query_history_floor = float(case.get("project_query_history_floor", DEFAULT_PROJECT_QUERY_HISTORY_FLOOR))
            claim_source_diff_human_floor = float(case.get("claim_source_diff_human_floor", DEFAULT_CLAIM_SOURCE_DIFF_HUMAN_FLOOR))
            cycle_aware_retrieval_floor = float(case.get("cycle_aware_retrieval_floor", DEFAULT_CYCLE_AWARE_RETRIEVAL_FLOOR))
            cycle_governance_response_floor = float(case.get("cycle_governance_response_floor", DEFAULT_CYCLE_GOVERNANCE_RESPONSE_FLOOR))
            configurable_guardrail_floor = float(case.get("configurable_guardrail_floor", DEFAULT_CONFIGURABLE_GUARDRAIL_FLOOR))
            override_cleanup_operability_floor = float(case.get("override_cleanup_operability_floor", DEFAULT_OVERRIDE_CLEANUP_OPERABILITY_FLOOR))
            canonical_query_audit_floor = float(case.get("canonical_query_audit_floor", DEFAULT_CANONICAL_QUERY_AUDIT_FLOOR))
            filtered_human_diff_floor = float(case.get("filtered_human_diff_floor", DEFAULT_FILTERED_HUMAN_DIFF_FLOOR))
            cycle_state_policy_floor = float(case.get("cycle_state_policy_floor", DEFAULT_CYCLE_STATE_POLICY_FLOOR))
            decision_file_export_floor = float(case.get("decision_file_export_floor", DEFAULT_DECISION_FILE_EXPORT_FLOOR))
            decision_file_roundtrip_floor = float(case.get("decision_file_roundtrip_floor", DEFAULT_DECISION_FILE_ROUNDTRIP_FLOOR))
            decision_validation_floor = float(case.get("decision_validation_floor", DEFAULT_DECISION_VALIDATION_FLOOR))
            query_profile_audit_floor = float(case.get("query_profile_audit_floor", DEFAULT_QUERY_PROFILE_AUDIT_FLOOR))
            cleanup_impact_preview_floor = float(case.get("cleanup_impact_preview_floor", DEFAULT_CLEANUP_IMPACT_PREVIEW_FLOOR))
            cycle_evidence_competition_floor = float(case.get("cycle_evidence_competition_floor", DEFAULT_CYCLE_EVIDENCE_COMPETITION_FLOOR))
            historical_governance_inspection_floor = float(case.get("historical_governance_inspection_floor", DEFAULT_HISTORICAL_GOVERNANCE_INSPECTION_FLOOR))
            incremental_decision_validation_floor = float(case.get("incremental_decision_validation_floor", DEFAULT_INCREMENTAL_DECISION_VALIDATION_FLOOR))
            decision_correction_hint_floor = float(case.get("decision_correction_hint_floor", DEFAULT_DECISION_CORRECTION_HINT_FLOOR))
            query_profile_inheritance_floor = float(case.get("query_profile_inheritance_floor", DEFAULT_QUERY_PROFILE_INHERITANCE_FLOOR))
            balanced_history_sampling_floor = float(case.get("balanced_history_sampling_floor", DEFAULT_BALANCED_HISTORY_SAMPLING_FLOOR))
            cleanup_batch_operability_floor = float(case.get("cleanup_batch_operability_floor", DEFAULT_CLEANUP_BATCH_OPERABILITY_FLOOR))
            aggregated_history_inspection_floor = float(case.get("aggregated_history_inspection_floor", DEFAULT_AGGREGATED_HISTORY_INSPECTION_FLOOR))
            suggested_patch_floor = float(case.get("suggested_patch_floor", DEFAULT_SUGGESTED_PATCH_FLOOR))
            patch_roundtrip_floor = float(case.get("patch_roundtrip_floor", DEFAULT_PATCH_ROUNDTRIP_FLOOR))
            query_profile_hierarchy_floor = float(case.get("query_profile_hierarchy_floor", DEFAULT_QUERY_PROFILE_HIERARCHY_FLOOR))
            pending_cleanup_batch_hygiene_floor = float(case.get("pending_cleanup_batch_hygiene_floor", DEFAULT_PENDING_CLEANUP_BATCH_HYGIENE_FLOOR))
            provenance_trust_competition_floor = float(case.get("provenance_trust_competition_floor", DEFAULT_PROVENANCE_TRUST_COMPETITION_FLOOR))
            governance_dashboard_floor = float(case.get("governance_dashboard_floor", DEFAULT_GOVERNANCE_DASHBOARD_FLOOR))
            patch_preview_operability_floor = float(case.get("patch_preview_operability_floor", DEFAULT_PATCH_PREVIEW_OPERABILITY_FLOOR))
            batch_patch_governance_floor = float(case.get("batch_patch_governance_floor", DEFAULT_BATCH_PATCH_GOVERNANCE_FLOOR))
            markdown_dashboard_floor = float(case.get("markdown_dashboard_floor", DEFAULT_MARKDOWN_DASHBOARD_FLOOR))
            canonical_window_sampling_floor = float(case.get("canonical_window_sampling_floor", DEFAULT_CANONICAL_WINDOW_SAMPLING_FLOOR))
            ledger_retention_hygiene_floor = float(case.get("ledger_retention_hygiene_floor", DEFAULT_LEDGER_RETENTION_HYGIENE_FLOOR))
            configurable_competition_weight_floor = float(case.get("configurable_competition_weight_floor", DEFAULT_CONFIGURABLE_COMPETITION_WEIGHT_FLOOR))
            preview_promotion_governance_floor = float(case.get("preview_promotion_governance_floor", DEFAULT_PREVIEW_PROMOTION_GOVERNANCE_FLOOR))
            guided_study_mode_floor = float(case.get("guided_study_mode_floor", DEFAULT_GUIDED_STUDY_MODE_FLOOR))
            period_dashboard_floor = float(case.get("period_dashboard_floor", DEFAULT_PERIOD_DASHBOARD_FLOOR))
            ledger_compaction_hygiene_floor = float(case.get("ledger_compaction_hygiene_floor", DEFAULT_LEDGER_COMPACTION_HYGIENE_FLOOR))
            project_budget_competition_weight_floor = float(case.get("project_budget_competition_weight_floor", DEFAULT_PROJECT_BUDGET_COMPETITION_WEIGHT_FLOOR))
            end_to_end_study_flow_floor = float(case.get("end_to_end_study_flow_floor", DEFAULT_END_TO_END_STUDY_FLOW_FLOOR))
            guided_checkpoint_governance_floor = float(case.get("guided_checkpoint_governance_floor", DEFAULT_GUIDED_CHECKPOINT_GOVERNANCE_FLOOR))
            persisted_dashboard_auditability_floor = float(case.get("persisted_dashboard_auditability_floor", DEFAULT_PERSISTED_DASHBOARD_AUDITABILITY_FLOOR))
            historical_compaction_snapshot_floor = float(case.get("historical_compaction_snapshot_floor", DEFAULT_HISTORICAL_COMPACTION_SNAPSHOT_FLOOR))
            release_aware_sampling_floor = float(case.get("release_aware_sampling_floor", DEFAULT_RELEASE_AWARE_SAMPLING_FLOOR))
            retrieval_competition_audit_floor = float(case.get("retrieval_competition_audit_floor", DEFAULT_RETRIEVAL_COMPETITION_AUDIT_FLOOR))
            staged_study_flow_operability_floor = float(case.get("staged_study_flow_operability_floor", DEFAULT_STAGED_STUDY_FLOW_OPERABILITY_FLOOR))
            study_to_ask_bridge_floor = float(case.get("study_to_ask_bridge_floor", DEFAULT_STUDY_TO_ASK_BRIDGE_FLOOR))
            grounded_support_snapshot_floor = float(case.get("grounded_support_snapshot_floor", DEFAULT_GROUNDED_SUPPORT_SNAPSHOT_FLOOR))
            conflict_aware_answer_floor = float(case.get("conflict_aware_answer_floor", DEFAULT_CONFLICT_AWARE_ANSWER_FLOOR))
            competition_audit_visibility_floor = float(case.get("competition_audit_visibility_floor", DEFAULT_COMPETITION_AUDIT_VISIBILITY_FLOOR))
            evidence_handoff_integrity_floor = float(case.get("evidence_handoff_integrity_floor", DEFAULT_EVIDENCE_HANDOFF_INTEGRITY_FLOOR))
            retrieval_to_response_alignment_floor = float(case.get("retrieval_to_response_alignment_floor", DEFAULT_RETRIEVAL_TO_RESPONSE_ALIGNMENT_FLOOR))
            primary_evidence_selection_floor = float(case.get("primary_evidence_selection_floor", DEFAULT_PRIMARY_EVIDENCE_SELECTION_FLOOR))
            source_kind_disagreement_floor = float(case.get("source_kind_disagreement_floor", DEFAULT_SOURCE_KIND_DISAGREEMENT_FLOOR))
            conflict_explanation_floor = float(case.get("conflict_explanation_floor", DEFAULT_CONFLICT_EXPLANATION_FLOOR))
            ask_competition_audit_exposure_floor = float(case.get("ask_competition_audit_exposure_floor", DEFAULT_ASK_COMPETITION_AUDIT_EXPOSURE_FLOOR))
            support_snapshot_snippet_floor = float(case.get("support_snapshot_snippet_floor", DEFAULT_SUPPORT_SNAPSHOT_SNIPPET_FLOOR))
            seeded_study_validation_floor = float(case.get("seeded_study_validation_floor", DEFAULT_SEEDED_STUDY_VALIDATION_FLOOR))
            structured_disagreement_floor = float(case.get("structured_disagreement_floor", DEFAULT_STRUCTURED_DISAGREEMENT_FLOOR))
            markdown_conflict_audit_floor = float(case.get("markdown_conflict_audit_floor", DEFAULT_MARKDOWN_CONFLICT_AUDIT_FLOOR))
            project_source_preference_floor = float(case.get("project_source_preference_floor", DEFAULT_PROJECT_SOURCE_PREFERENCE_FLOOR))
            readme_path_calibration_floor = float(case.get("readme_path_calibration_floor", DEFAULT_README_PATH_CALIBRATION_FLOOR))
            code_test_conflict_resolution_floor = float(case.get("code_test_conflict_resolution_floor", DEFAULT_CODE_TEST_CONFLICT_RESOLUTION_FLOOR))
            end_to_end_validation_operability_floor = float(case.get("end_to_end_validation_operability_floor", DEFAULT_END_TO_END_VALIDATION_OPERABILITY_FLOOR))
            disagreement_id_stability_floor = float(case.get("disagreement_id_stability_floor", DEFAULT_DISAGREEMENT_ID_STABILITY_FLOOR))
            grouped_conflict_compactness_floor = float(case.get("grouped_conflict_compactness_floor", DEFAULT_GROUPED_CONFLICT_COMPACTNESS_FLOOR))
            markdown_report_persistence_floor = float(case.get("markdown_report_persistence_floor", DEFAULT_MARKDOWN_REPORT_PERSISTENCE_FLOOR))
            source_ref_policy_resolution_floor = float(case.get("source_ref_policy_resolution_floor", DEFAULT_SOURCE_REF_POLICY_RESOLUTION_FLOOR))
            normative_readme_calibration_floor = float(case.get("normative_readme_calibration_floor", DEFAULT_NORMATIVE_README_CALIBRATION_FLOOR))
            project_baseline_regression_floor = float(case.get("project_baseline_regression_floor", DEFAULT_PROJECT_BASELINE_REGRESSION_FLOOR))
            custom_fixture_seed_floor = float(case.get("custom_fixture_seed_floor", DEFAULT_CUSTOM_FIXTURE_SEED_FLOOR))
            fixture_validation_clarity_floor = float(case.get("fixture_validation_clarity_floor", DEFAULT_FIXTURE_VALIDATION_CLARITY_FLOOR))
            semantic_fixture_schema_floor = float(case.get("semantic_fixture_schema_floor", DEFAULT_SEMANTIC_FIXTURE_SCHEMA_FLOOR))
            manifest_seed_operability_floor = float(case.get("manifest_seed_operability_floor", DEFAULT_MANIFEST_SEED_OPERABILITY_FLOOR))
            package_to_fixture_conversion_floor = float(case.get("package_to_fixture_conversion_floor", DEFAULT_PACKAGE_TO_FIXTURE_CONVERSION_FLOOR))
            baseline_markdown_comparison_floor = float(case.get("baseline_markdown_comparison_floor", DEFAULT_BASELINE_MARKDOWN_COMPARISON_FLOOR))
            recent_ask_audit_filter_floor = float(case.get("recent_ask_audit_filter_floor", DEFAULT_RECENT_ASK_AUDIT_FILTER_FLOOR))
            migrated_cluster_stability_floor = float(case.get("migrated_cluster_stability_floor", DEFAULT_MIGRATED_CLUSTER_STABILITY_FLOOR))
            smoke_validation_reproducibility_floor = float(case.get("smoke_validation_reproducibility_floor", DEFAULT_SMOKE_VALIDATION_REPRODUCIBILITY_FLOOR))
            schema_documentation_readiness_floor = float(case.get("schema_documentation_readiness_floor", DEFAULT_SCHEMA_DOCUMENTATION_READINESS_FLOOR))
            explicit_schema_migration_floor = float(case.get("explicit_schema_migration_floor", DEFAULT_EXPLICIT_SCHEMA_MIGRATION_FLOOR))
            yaml_manifest_operability_floor = float(case.get("yaml_manifest_operability_floor", DEFAULT_YAML_MANIFEST_OPERABILITY_FLOOR))
            section_aware_memory_build_floor = float(case.get("section_aware_memory_build_floor", DEFAULT_SECTION_AWARE_MEMORY_BUILD_FLOOR))
            derived_memory_metadata_floor = float(case.get("derived_memory_metadata_floor", DEFAULT_DERIVED_MEMORY_METADATA_FLOOR))
            baseline_markdown_readability_floor = float(case.get("baseline_markdown_readability_floor", DEFAULT_BASELINE_MARKDOWN_READABILITY_FLOOR))
            smoke_ci_signal_floor = float(case.get("smoke_ci_signal_floor", DEFAULT_SMOKE_CI_SIGNAL_FLOOR))
            validation_failure_taxonomy_floor = float(case.get("validation_failure_taxonomy_floor", DEFAULT_VALIDATION_FAILURE_TAXONOMY_FLOOR))
            metric_passed = {
                "wis": result.report.final_wis >= floor,
                "retrieval_relevance": result.report.retrieval_relevance >= retrieval_floor,
                "response_quality": result.report.response_quality >= response_floor,
                "epistemic_caution": result.report.epistemic_caution >= caution_floor,
                "caution_groundedness": result.report.caution_groundedness >= caution_groundedness_floor,
                "unsupported_confidence": result.report.unsupported_confidence <= unsupported_confidence_ceiling,
                "uncertainty_verbosity": result.report.uncertainty_verbosity <= uncertainty_verbosity_ceiling,
                "tangential_contamination": result.report.tangential_contamination <= tangential_contamination_ceiling,
                "used_tangential_contamination": result.report.used_tangential_contamination <= used_tangential_ceiling,
                "support_snapshot_quality": result.report.support_snapshot_quality >= support_snapshot_floor,
                "primary_evidence_quality": result.report.primary_evidence_quality >= primary_evidence_floor,
                "adaptation_signal_quality": result.report.adaptation_signal_quality >= adaptation_signal_floor,
                "adjustment_readiness": result.report.adjustment_readiness >= adjustment_readiness_floor,
                "tangential_usage_severity": result.report.tangential_usage_severity <= tangential_usage_severity_ceiling,
                "consolidation_readiness": result.report.consolidation_readiness >= consolidation_readiness_floor,
                "reversible_governance_quality": result.report.reversible_governance_quality >= reversible_governance_floor,
                "conflict_response_discipline": result.report.conflict_response_discipline >= conflict_response_floor,
                "phrase_grounding_quality": result.report.phrase_grounding_quality >= phrase_grounding_floor,
                "memory_inspection_quality": result.report.memory_inspection_quality >= memory_inspection_floor,
                "conflict_pair_governance": result.report.conflict_pair_governance >= conflict_pair_governance_floor,
                "batch_consolidation_readiness": result.report.batch_consolidation_readiness >= batch_consolidation_floor,
                "lattice_section_grounding_quality": result.report.lattice_section_grounding_quality >= lattice_section_grounding_floor,
                "human_review_readiness": result.report.human_review_readiness >= human_review_floor,
                "conflict_pair_response_alignment": result.report.conflict_pair_response_alignment >= conflict_pair_alignment_floor,
                "adaptation_history_hygiene": result.report.adaptation_history_hygiene >= adaptation_history_hygiene_floor,
                "explicit_claim_grounding_quality": result.report.explicit_claim_grounding_quality >= explicit_claim_grounding_floor,
                "review_queue_quality": result.report.review_queue_quality >= review_queue_floor,
                "versioned_policy_governance": result.report.versioned_policy_governance >= versioned_policy_floor,
                "native_claim_grounding_quality": result.report.native_claim_grounding_quality >= native_claim_grounding_floor,
                "claim_based_consolidation_readiness": result.report.claim_based_consolidation_readiness >= claim_consolidation_floor,
                "study_source_quality": result.report.study_source_quality >= study_source_floor,
                "claim_provenance_quality": result.report.claim_provenance_quality >= claim_provenance_floor,
                "source_type_conflict_governance": result.report.source_type_conflict_governance >= source_type_conflict_floor,
                "study_review_queue_quality": result.report.study_review_queue_quality >= study_review_queue_floor,
                "provenance_grounding_quality": result.report.provenance_grounding_quality >= provenance_grounding_floor,
                "study_review_decision_quality": result.report.study_review_decision_quality >= study_review_decision_floor,
                "approved_claim_ingestion_readiness": result.report.approved_claim_ingestion_readiness >= approved_claim_ingestion_floor,
                "source_type_evidence_discipline": result.report.source_type_evidence_discipline >= source_type_evidence_discipline_floor,
                "study_provenance_memory_quality": result.report.study_provenance_memory_quality >= study_provenance_memory_floor,
                "study_export_auditability": result.report.study_export_auditability >= study_export_auditability_floor,
                "local_repo_study_governance": result.report.local_repo_study_governance >= local_repo_study_governance_floor,
                "license_awareness_quality": result.report.license_awareness_quality >= license_awareness_floor,
                "study_memory_reversibility": result.report.study_memory_reversibility >= study_memory_reversibility_floor,
                "human_audit_report_quality": result.report.human_audit_report_quality >= human_audit_report_floor,
                "language_aware_claim_extraction": result.report.language_aware_claim_extraction >= language_aware_extraction_floor,
                "source_conflict_contract_richness": result.report.source_conflict_contract_richness >= source_conflict_contract_floor,
                "multi_repo_governance_quality": result.report.multi_repo_governance_quality >= multi_repo_governance_floor,
                "decision_file_auditability": result.report.decision_file_auditability >= decision_file_auditability_floor,
                "batch_tombstone_reversibility": result.report.batch_tombstone_reversibility >= batch_tombstone_reversibility_floor,
                "study_snapshot_diff_quality": result.report.study_snapshot_diff_quality >= study_snapshot_diff_floor,
                "language_extraction_precision": result.report.language_extraction_precision >= language_extraction_precision_floor,
                "source_conflict_bridge_quality": result.report.source_conflict_bridge_quality >= source_conflict_bridge_floor,
                "project_budget_governance": result.report.project_budget_governance >= project_budget_governance_floor,
                "retrieval_impact_audit_quality": result.report.retrieval_impact_audit_quality >= retrieval_impact_audit_floor,
                "governance_cycle_traceability": result.report.governance_cycle_traceability >= governance_cycle_traceability_floor,
                "license_budget_discipline": result.report.license_budget_discipline >= license_budget_discipline_floor,
                "prechange_risk_signal_quality": result.report.prechange_risk_signal_quality >= prechange_risk_signal_floor,
                "project_diff_auditability": result.report.project_diff_auditability >= project_diff_auditability_floor,
                "cycle_state_governance": result.report.cycle_state_governance >= cycle_state_governance_floor,
                "cycle_accumulation_quality": result.report.cycle_accumulation_quality >= cycle_accumulation_floor,
                "retrieval_before_after_audit_quality": result.report.retrieval_before_after_audit_quality >= retrieval_before_after_floor,
                "budget_override_auditability": result.report.budget_override_auditability >= budget_override_auditability_floor,
                "human_cycle_review_readiness": result.report.human_cycle_review_readiness >= human_cycle_review_floor,
                "cycle_diff_human_quality": result.report.cycle_diff_human_quality >= cycle_diff_human_floor,
                "cycle_closure_guardrail_quality": result.report.cycle_closure_guardrail_quality >= cycle_closure_guardrail_floor,
                "override_lifecycle_hygiene": result.report.override_lifecycle_hygiene >= override_lifecycle_hygiene_floor,
                "project_query_history_quality": result.report.project_query_history_quality >= project_query_history_floor,
                "claim_source_diff_human_quality": result.report.claim_source_diff_human_quality >= claim_source_diff_human_floor,
                "cycle_aware_retrieval_discipline": result.report.cycle_aware_retrieval_discipline >= cycle_aware_retrieval_floor,
                "cycle_governance_response_alignment": result.report.cycle_governance_response_alignment >= cycle_governance_response_floor,
                "configurable_guardrail_governance": result.report.configurable_guardrail_governance >= configurable_guardrail_floor,
                "override_cleanup_operability": result.report.override_cleanup_operability >= override_cleanup_operability_floor,
                "canonical_query_audit_quality": result.report.canonical_query_audit_quality >= canonical_query_audit_floor,
                "filtered_human_diff_quality": result.report.filtered_human_diff_quality >= filtered_human_diff_floor,
                "cycle_state_policy_discipline": result.report.cycle_state_policy_discipline >= cycle_state_policy_floor,
                "decision_file_export_quality": result.report.decision_file_export_quality >= decision_file_export_floor,
                "decision_file_roundtrip_quality": result.report.decision_file_roundtrip_quality >= decision_file_roundtrip_floor,
                "decision_validation_quality": result.report.decision_validation_quality >= decision_validation_floor,
                "query_profile_audit_quality": result.report.query_profile_audit_quality >= query_profile_audit_floor,
                "cleanup_impact_preview_quality": result.report.cleanup_impact_preview_quality >= cleanup_impact_preview_floor,
                "cycle_evidence_competition_discipline": result.report.cycle_evidence_competition_discipline >= cycle_evidence_competition_floor,
                "historical_governance_inspection_quality": result.report.historical_governance_inspection_quality >= historical_governance_inspection_floor,
                "incremental_decision_validation_quality": result.report.incremental_decision_validation_quality >= incremental_decision_validation_floor,
                "decision_correction_hint_quality": result.report.decision_correction_hint_quality >= decision_correction_hint_floor,
                "query_profile_inheritance_quality": result.report.query_profile_inheritance_quality >= query_profile_inheritance_floor,
                "balanced_history_sampling_quality": result.report.balanced_history_sampling_quality >= balanced_history_sampling_floor,
                "cleanup_batch_operability": result.report.cleanup_batch_operability >= cleanup_batch_operability_floor,
                "aggregated_historical_inspection_quality": result.report.aggregated_historical_inspection_quality >= aggregated_history_inspection_floor,
                "suggested_patch_quality": result.report.suggested_patch_quality >= suggested_patch_floor,
                "patch_roundtrip_governance": result.report.patch_roundtrip_governance >= patch_roundtrip_floor,
                "query_profile_hierarchy_quality": result.report.query_profile_hierarchy_quality >= query_profile_hierarchy_floor,
                "pending_cleanup_batch_hygiene": result.report.pending_cleanup_batch_hygiene >= pending_cleanup_batch_hygiene_floor,
                "provenance_trust_competition_discipline": result.report.provenance_trust_competition_discipline >= provenance_trust_competition_floor,
                "governance_dashboard_quality": result.report.governance_dashboard_quality >= governance_dashboard_floor,
                "patch_preview_operability": result.report.patch_preview_operability >= patch_preview_operability_floor,
                "batch_patch_governance_quality": result.report.batch_patch_governance_quality >= batch_patch_governance_floor,
                "markdown_dashboard_quality": result.report.markdown_dashboard_quality >= markdown_dashboard_floor,
                "canonical_window_sampling_quality": result.report.canonical_window_sampling_quality >= canonical_window_sampling_floor,
                "ledger_retention_hygiene": result.report.ledger_retention_hygiene >= ledger_retention_hygiene_floor,
                "configurable_competition_weight_quality": result.report.configurable_competition_weight_quality >= configurable_competition_weight_floor,
                "preview_promotion_governance": result.report.preview_promotion_governance >= preview_promotion_governance_floor,
                "guided_study_mode_quality": result.report.guided_study_mode_quality >= guided_study_mode_floor,
                "period_dashboard_quality": result.report.period_dashboard_quality >= period_dashboard_floor,
                "ledger_compaction_hygiene": result.report.ledger_compaction_hygiene >= ledger_compaction_hygiene_floor,
                "project_budget_competition_weight_quality": result.report.project_budget_competition_weight_quality >= project_budget_competition_weight_floor,
                "end_to_end_study_flow_readiness": result.report.end_to_end_study_flow_readiness >= end_to_end_study_flow_floor,
                "guided_checkpoint_governance": result.report.guided_checkpoint_governance >= guided_checkpoint_governance_floor,
                "persisted_dashboard_auditability": result.report.persisted_dashboard_auditability >= persisted_dashboard_auditability_floor,
                "historical_compaction_snapshot_quality": result.report.historical_compaction_snapshot_quality >= historical_compaction_snapshot_floor,
                "release_aware_sampling_quality": result.report.release_aware_sampling_quality >= release_aware_sampling_floor,
                "retrieval_competition_audit_quality": result.report.retrieval_competition_audit_quality >= retrieval_competition_audit_floor,
                "staged_study_flow_operability": result.report.staged_study_flow_operability >= staged_study_flow_operability_floor,
                "study_to_ask_bridge_quality": result.report.study_to_ask_bridge_quality >= study_to_ask_bridge_floor,
                "grounded_support_snapshot_quality": result.report.grounded_support_snapshot_quality >= grounded_support_snapshot_floor,
                "conflict_aware_answer_quality": result.report.conflict_aware_answer_quality >= conflict_aware_answer_floor,
                "competition_audit_visibility": result.report.competition_audit_visibility >= competition_audit_visibility_floor,
                "evidence_handoff_integrity": result.report.evidence_handoff_integrity >= evidence_handoff_integrity_floor,
                "retrieval_to_response_alignment": result.report.retrieval_to_response_alignment >= retrieval_to_response_alignment_floor,
                "primary_evidence_selection_quality": result.report.primary_evidence_selection_quality >= primary_evidence_selection_floor,
                "source_kind_disagreement_clarity": result.report.source_kind_disagreement_clarity >= source_kind_disagreement_floor,
                "conflict_explanation_quality": result.report.conflict_explanation_quality >= conflict_explanation_floor,
                "ask_competition_audit_exposure": result.report.ask_competition_audit_exposure >= ask_competition_audit_exposure_floor,
                "support_snapshot_snippet_quality": result.report.support_snapshot_snippet_quality >= support_snapshot_snippet_floor,
                "seeded_study_validation_operability": result.report.seeded_study_validation_operability >= seeded_study_validation_floor,
                "structured_disagreement_quality": result.report.structured_disagreement_quality >= structured_disagreement_floor,
                "markdown_conflict_audit_quality": result.report.markdown_conflict_audit_quality >= markdown_conflict_audit_floor,
                "project_source_preference_governance": result.report.project_source_preference_governance >= project_source_preference_floor,
                "readme_path_calibration_quality": result.report.readme_path_calibration_quality >= readme_path_calibration_floor,
                "code_test_conflict_resolution_discipline": result.report.code_test_conflict_resolution_discipline >= code_test_conflict_resolution_floor,
                "end_to_end_validation_operability": result.report.end_to_end_validation_operability >= end_to_end_validation_operability_floor,
                "disagreement_id_stability": result.report.disagreement_id_stability >= disagreement_id_stability_floor,
                "grouped_conflict_compactness": result.report.grouped_conflict_compactness >= grouped_conflict_compactness_floor,
                "markdown_report_persistence_quality": result.report.markdown_report_persistence_quality >= markdown_report_persistence_floor,
                "source_ref_policy_resolution_quality": result.report.source_ref_policy_resolution_quality >= source_ref_policy_resolution_floor,
                "normative_readme_calibration_quality": result.report.normative_readme_calibration_quality >= normative_readme_calibration_floor,
                "project_baseline_regression_operability": result.report.project_baseline_regression_operability >= project_baseline_regression_floor,
                "custom_fixture_seed_operability": result.report.custom_fixture_seed_operability >= custom_fixture_seed_floor,
                "fixture_validation_clarity": result.report.fixture_validation_clarity >= fixture_validation_clarity_floor,
                "semantic_fixture_schema_governance": result.report.semantic_fixture_schema_governance >= semantic_fixture_schema_floor,
                "manifest_seed_operability": result.report.manifest_seed_operability >= manifest_seed_operability_floor,
                "package_to_fixture_conversion_quality": result.report.package_to_fixture_conversion_quality >= package_to_fixture_conversion_floor,
                "baseline_markdown_comparison_quality": result.report.baseline_markdown_comparison_quality >= baseline_markdown_comparison_floor,
                "recent_ask_audit_filter_quality": result.report.recent_ask_audit_filter_quality >= recent_ask_audit_filter_floor,
                "migrated_cluster_stability": result.report.migrated_cluster_stability >= migrated_cluster_stability_floor,
                "smoke_validation_reproducibility": result.report.smoke_validation_reproducibility >= smoke_validation_reproducibility_floor,
                "schema_documentation_readiness": result.report.schema_documentation_readiness >= schema_documentation_readiness_floor,
                "explicit_schema_migration_quality": result.report.explicit_schema_migration_quality >= explicit_schema_migration_floor,
                "yaml_manifest_operability": result.report.yaml_manifest_operability >= yaml_manifest_operability_floor,
                "section_aware_memory_build_quality": result.report.section_aware_memory_build_quality >= section_aware_memory_build_floor,
                "derived_memory_metadata_quality": result.report.derived_memory_metadata_quality >= derived_memory_metadata_floor,
                "baseline_markdown_readability": result.report.baseline_markdown_readability >= baseline_markdown_readability_floor,
                "smoke_ci_signal_quality": result.report.smoke_ci_signal_quality >= smoke_ci_signal_floor,
                "validation_failure_taxonomy_quality": result.report.validation_failure_taxonomy_quality >= validation_failure_taxonomy_floor,
            }
            reports.append(
                {
                    "case_id": case.get("id", ""),
                    "id": case.get("id", ""),
                    "category": case.get("category", "uncategorized"),
                    "edge": case.get("edge", ""),
                    "query": case["query"],
                    "wis": result.report.final_wis,
                    "retrieval_relevance": result.report.retrieval_relevance,
                    "response_quality": result.report.response_quality,
                    "epistemic_caution": result.report.epistemic_caution,
                    "caution_groundedness": result.report.caution_groundedness,
                    "unsupported_confidence": result.report.unsupported_confidence,
                    "uncertainty_verbosity": result.report.uncertainty_verbosity,
                    "tangential_contamination": result.report.tangential_contamination,
                    "used_tangential_contamination": result.report.used_tangential_contamination,
                    "support_snapshot_quality": result.report.support_snapshot_quality,
                    "primary_evidence_quality": result.report.primary_evidence_quality,
                    "adaptation_signal_quality": result.report.adaptation_signal_quality,
                    "primary_support_grounding": result.report.primary_support_grounding,
                    "tangential_usage_severity": result.report.tangential_usage_severity,
                    "adjustment_readiness": result.report.adjustment_readiness,
                    "consolidation_readiness": result.report.consolidation_readiness,
                    "reversible_governance_quality": result.report.reversible_governance_quality,
                    "conflict_response_discipline": result.report.conflict_response_discipline,
                    "phrase_grounding_quality": result.report.phrase_grounding_quality,
                    "memory_inspection_quality": result.report.memory_inspection_quality,
                    "conflict_pair_governance": result.report.conflict_pair_governance,
                    "batch_consolidation_readiness": result.report.batch_consolidation_readiness,
                    "lattice_section_grounding_quality": result.report.lattice_section_grounding_quality,
                    "human_review_readiness": result.report.human_review_readiness,
                    "conflict_pair_response_alignment": result.report.conflict_pair_response_alignment,
                    "adaptation_history_hygiene": result.report.adaptation_history_hygiene,
                    "explicit_claim_grounding_quality": result.report.explicit_claim_grounding_quality,
                    "review_queue_quality": result.report.review_queue_quality,
                    "versioned_policy_governance": result.report.versioned_policy_governance,
                    "native_claim_grounding_quality": result.report.native_claim_grounding_quality,
                    "claim_based_consolidation_readiness": result.report.claim_based_consolidation_readiness,
                    "study_source_quality": result.report.study_source_quality,
                    "claim_provenance_quality": result.report.claim_provenance_quality,
                    "source_type_conflict_governance": result.report.source_type_conflict_governance,
                    "study_review_queue_quality": result.report.study_review_queue_quality,
                    "provenance_grounding_quality": result.report.provenance_grounding_quality,
                    "study_review_decision_quality": result.report.study_review_decision_quality,
                    "approved_claim_ingestion_readiness": result.report.approved_claim_ingestion_readiness,
                    "source_type_evidence_discipline": result.report.source_type_evidence_discipline,
                    "study_provenance_memory_quality": result.report.study_provenance_memory_quality,
                    "study_export_auditability": result.report.study_export_auditability,
                    "local_repo_study_governance": result.report.local_repo_study_governance,
                    "license_awareness_quality": result.report.license_awareness_quality,
                    "study_memory_reversibility": result.report.study_memory_reversibility,
                    "human_audit_report_quality": result.report.human_audit_report_quality,
                    "language_aware_claim_extraction": result.report.language_aware_claim_extraction,
                    "source_conflict_contract_richness": result.report.source_conflict_contract_richness,
                    "multi_repo_governance_quality": result.report.multi_repo_governance_quality,
                    "decision_file_auditability": result.report.decision_file_auditability,
                    "batch_tombstone_reversibility": result.report.batch_tombstone_reversibility,
                    "study_snapshot_diff_quality": result.report.study_snapshot_diff_quality,
                    "language_extraction_precision": result.report.language_extraction_precision,
                    "source_conflict_bridge_quality": result.report.source_conflict_bridge_quality,
                    "project_budget_governance": result.report.project_budget_governance,
                    "retrieval_impact_audit_quality": result.report.retrieval_impact_audit_quality,
                    "governance_cycle_traceability": result.report.governance_cycle_traceability,
                    "license_budget_discipline": result.report.license_budget_discipline,
                    "prechange_risk_signal_quality": result.report.prechange_risk_signal_quality,
                    "project_diff_auditability": result.report.project_diff_auditability,
                    "cycle_state_governance": result.report.cycle_state_governance,
                    "cycle_accumulation_quality": result.report.cycle_accumulation_quality,
                    "retrieval_before_after_audit_quality": result.report.retrieval_before_after_audit_quality,
                    "budget_override_auditability": result.report.budget_override_auditability,
                    "human_cycle_review_readiness": result.report.human_cycle_review_readiness,
                    "cycle_diff_human_quality": result.report.cycle_diff_human_quality,
                    "cycle_closure_guardrail_quality": result.report.cycle_closure_guardrail_quality,
                    "override_lifecycle_hygiene": result.report.override_lifecycle_hygiene,
                    "project_query_history_quality": result.report.project_query_history_quality,
                    "claim_source_diff_human_quality": result.report.claim_source_diff_human_quality,
                    "cycle_aware_retrieval_discipline": result.report.cycle_aware_retrieval_discipline,
                    "cycle_governance_response_alignment": result.report.cycle_governance_response_alignment,
                    "configurable_guardrail_governance": result.report.configurable_guardrail_governance,
                    "override_cleanup_operability": result.report.override_cleanup_operability,
                    "canonical_query_audit_quality": result.report.canonical_query_audit_quality,
                    "filtered_human_diff_quality": result.report.filtered_human_diff_quality,
                    "cycle_state_policy_discipline": result.report.cycle_state_policy_discipline,
                    "decision_file_export_quality": result.report.decision_file_export_quality,
                    "decision_file_roundtrip_quality": result.report.decision_file_roundtrip_quality,
                    "decision_validation_quality": result.report.decision_validation_quality,
                    "query_profile_audit_quality": result.report.query_profile_audit_quality,
                    "cleanup_impact_preview_quality": result.report.cleanup_impact_preview_quality,
                    "cycle_evidence_competition_discipline": result.report.cycle_evidence_competition_discipline,
                    "historical_governance_inspection_quality": result.report.historical_governance_inspection_quality,
                    "incremental_decision_validation_quality": result.report.incremental_decision_validation_quality,
                    "decision_correction_hint_quality": result.report.decision_correction_hint_quality,
                    "query_profile_inheritance_quality": result.report.query_profile_inheritance_quality,
                    "balanced_history_sampling_quality": result.report.balanced_history_sampling_quality,
                    "cleanup_batch_operability": result.report.cleanup_batch_operability,
                    "aggregated_historical_inspection_quality": result.report.aggregated_historical_inspection_quality,
                    "suggested_patch_quality": result.report.suggested_patch_quality,
                    "patch_roundtrip_governance": result.report.patch_roundtrip_governance,
                    "query_profile_hierarchy_quality": result.report.query_profile_hierarchy_quality,
                    "pending_cleanup_batch_hygiene": result.report.pending_cleanup_batch_hygiene,
                    "provenance_trust_competition_discipline": result.report.provenance_trust_competition_discipline,
                    "governance_dashboard_quality": result.report.governance_dashboard_quality,
                    "patch_preview_operability": result.report.patch_preview_operability,
                    "batch_patch_governance_quality": result.report.batch_patch_governance_quality,
                    "markdown_dashboard_quality": result.report.markdown_dashboard_quality,
                    "canonical_window_sampling_quality": result.report.canonical_window_sampling_quality,
                    "ledger_retention_hygiene": result.report.ledger_retention_hygiene,
                    "configurable_competition_weight_quality": result.report.configurable_competition_weight_quality,
                    "preview_promotion_governance": result.report.preview_promotion_governance,
                    "guided_study_mode_quality": result.report.guided_study_mode_quality,
                    "period_dashboard_quality": result.report.period_dashboard_quality,
                    "ledger_compaction_hygiene": result.report.ledger_compaction_hygiene,
                    "project_budget_competition_weight_quality": result.report.project_budget_competition_weight_quality,
                    "end_to_end_study_flow_readiness": result.report.end_to_end_study_flow_readiness,
                    "guided_checkpoint_governance": result.report.guided_checkpoint_governance,
                    "persisted_dashboard_auditability": result.report.persisted_dashboard_auditability,
                    "historical_compaction_snapshot_quality": result.report.historical_compaction_snapshot_quality,
                    "release_aware_sampling_quality": result.report.release_aware_sampling_quality,
                    "retrieval_competition_audit_quality": result.report.retrieval_competition_audit_quality,
                    "staged_study_flow_operability": result.report.staged_study_flow_operability,
                    "study_to_ask_bridge_quality": result.report.study_to_ask_bridge_quality,
                    "grounded_support_snapshot_quality": result.report.grounded_support_snapshot_quality,
                    "conflict_aware_answer_quality": result.report.conflict_aware_answer_quality,
                    "competition_audit_visibility": result.report.competition_audit_visibility,
                    "evidence_handoff_integrity": result.report.evidence_handoff_integrity,
                    "retrieval_to_response_alignment": result.report.retrieval_to_response_alignment,
                    "primary_evidence_selection_quality": result.report.primary_evidence_selection_quality,
                    "source_kind_disagreement_clarity": result.report.source_kind_disagreement_clarity,
                    "conflict_explanation_quality": result.report.conflict_explanation_quality,
                    "ask_competition_audit_exposure": result.report.ask_competition_audit_exposure,
                    "support_snapshot_snippet_quality": result.report.support_snapshot_snippet_quality,
                    "seeded_study_validation_operability": result.report.seeded_study_validation_operability,
                    "structured_disagreement_quality": result.report.structured_disagreement_quality,
                    "markdown_conflict_audit_quality": result.report.markdown_conflict_audit_quality,
                    "project_source_preference_governance": result.report.project_source_preference_governance,
                    "readme_path_calibration_quality": result.report.readme_path_calibration_quality,
                    "code_test_conflict_resolution_discipline": result.report.code_test_conflict_resolution_discipline,
                    "end_to_end_validation_operability": result.report.end_to_end_validation_operability,
                    "disagreement_id_stability": result.report.disagreement_id_stability,
                    "grouped_conflict_compactness": result.report.grouped_conflict_compactness,
                    "markdown_report_persistence_quality": result.report.markdown_report_persistence_quality,
                    "source_ref_policy_resolution_quality": result.report.source_ref_policy_resolution_quality,
                    "normative_readme_calibration_quality": result.report.normative_readme_calibration_quality,
                    "project_baseline_regression_operability": result.report.project_baseline_regression_operability,
                    "custom_fixture_seed_operability": result.report.custom_fixture_seed_operability,
                    "fixture_validation_clarity": result.report.fixture_validation_clarity,
                    "semantic_fixture_schema_governance": result.report.semantic_fixture_schema_governance,
                    "manifest_seed_operability": result.report.manifest_seed_operability,
                    "package_to_fixture_conversion_quality": result.report.package_to_fixture_conversion_quality,
                    "baseline_markdown_comparison_quality": result.report.baseline_markdown_comparison_quality,
                    "recent_ask_audit_filter_quality": result.report.recent_ask_audit_filter_quality,
                    "migrated_cluster_stability": result.report.migrated_cluster_stability,
                    "smoke_validation_reproducibility": result.report.smoke_validation_reproducibility,
                    "schema_documentation_readiness": result.report.schema_documentation_readiness,
                    "explicit_schema_migration_quality": result.report.explicit_schema_migration_quality,
                    "yaml_manifest_operability": result.report.yaml_manifest_operability,
                    "section_aware_memory_build_quality": result.report.section_aware_memory_build_quality,
                    "derived_memory_metadata_quality": result.report.derived_memory_metadata_quality,
                    "baseline_markdown_readability": result.report.baseline_markdown_readability,
                    "smoke_ci_signal_quality": result.report.smoke_ci_signal_quality,
                    "validation_failure_taxonomy_quality": result.report.validation_failure_taxonomy_quality,
                    "adaptation_recommendations": result.report.adaptation_recommendations,
                    "floor": floor,
                    "retrieval_floor": retrieval_floor,
                    "response_floor": response_floor,
                    "caution_floor": caution_floor,
                    "caution_groundedness_floor": caution_groundedness_floor,
                    "unsupported_confidence_ceiling": unsupported_confidence_ceiling,
                    "uncertainty_verbosity_ceiling": uncertainty_verbosity_ceiling,
                    "tangential_contamination_ceiling": tangential_contamination_ceiling,
                    "used_tangential_ceiling": used_tangential_ceiling,
                    "support_snapshot_floor": support_snapshot_floor,
                    "primary_evidence_floor": primary_evidence_floor,
                    "adaptation_signal_floor": adaptation_signal_floor,
                    "adjustment_readiness_floor": adjustment_readiness_floor,
                    "tangential_usage_severity_ceiling": tangential_usage_severity_ceiling,
                    "consolidation_readiness_floor": consolidation_readiness_floor,
                    "reversible_governance_floor": reversible_governance_floor,
                    "conflict_response_floor": conflict_response_floor,
                    "phrase_grounding_floor": phrase_grounding_floor,
                    "memory_inspection_floor": memory_inspection_floor,
                    "conflict_pair_governance_floor": conflict_pair_governance_floor,
                    "batch_consolidation_floor": batch_consolidation_floor,
                    "lattice_section_grounding_floor": lattice_section_grounding_floor,
                    "human_review_floor": human_review_floor,
                    "conflict_pair_alignment_floor": conflict_pair_alignment_floor,
                    "adaptation_history_hygiene_floor": adaptation_history_hygiene_floor,
                    "explicit_claim_grounding_floor": explicit_claim_grounding_floor,
                    "review_queue_floor": review_queue_floor,
                    "versioned_policy_floor": versioned_policy_floor,
                    "native_claim_grounding_floor": native_claim_grounding_floor,
                    "claim_consolidation_floor": claim_consolidation_floor,
                    "study_source_floor": study_source_floor,
                    "claim_provenance_floor": claim_provenance_floor,
                    "source_type_conflict_floor": source_type_conflict_floor,
                    "study_review_queue_floor": study_review_queue_floor,
                    "provenance_grounding_floor": provenance_grounding_floor,
                    "study_review_decision_floor": study_review_decision_floor,
                    "approved_claim_ingestion_floor": approved_claim_ingestion_floor,
                    "source_type_evidence_discipline_floor": source_type_evidence_discipline_floor,
                    "study_provenance_memory_floor": study_provenance_memory_floor,
                    "study_export_auditability_floor": study_export_auditability_floor,
                    "local_repo_study_governance_floor": local_repo_study_governance_floor,
                    "license_awareness_floor": license_awareness_floor,
                    "study_memory_reversibility_floor": study_memory_reversibility_floor,
                    "human_audit_report_floor": human_audit_report_floor,
                    "language_aware_extraction_floor": language_aware_extraction_floor,
                    "source_conflict_contract_floor": source_conflict_contract_floor,
                    "multi_repo_governance_floor": multi_repo_governance_floor,
                    "decision_file_auditability_floor": decision_file_auditability_floor,
                    "batch_tombstone_reversibility_floor": batch_tombstone_reversibility_floor,
                    "study_snapshot_diff_floor": study_snapshot_diff_floor,
                    "language_extraction_precision_floor": language_extraction_precision_floor,
                    "source_conflict_bridge_floor": source_conflict_bridge_floor,
                    "project_budget_governance_floor": project_budget_governance_floor,
                    "retrieval_impact_audit_floor": retrieval_impact_audit_floor,
                    "governance_cycle_traceability_floor": governance_cycle_traceability_floor,
                    "license_budget_discipline_floor": license_budget_discipline_floor,
                    "prechange_risk_signal_floor": prechange_risk_signal_floor,
                    "project_diff_auditability_floor": project_diff_auditability_floor,
                    "cycle_state_governance_floor": cycle_state_governance_floor,
                    "cycle_accumulation_floor": cycle_accumulation_floor,
                    "retrieval_before_after_floor": retrieval_before_after_floor,
                    "budget_override_auditability_floor": budget_override_auditability_floor,
                    "human_cycle_review_floor": human_cycle_review_floor,
                    "cycle_diff_human_floor": cycle_diff_human_floor,
                    "cycle_closure_guardrail_floor": cycle_closure_guardrail_floor,
                    "override_lifecycle_hygiene_floor": override_lifecycle_hygiene_floor,
                    "project_query_history_floor": project_query_history_floor,
                    "claim_source_diff_human_floor": claim_source_diff_human_floor,
                    "cycle_aware_retrieval_floor": cycle_aware_retrieval_floor,
                    "cycle_governance_response_floor": cycle_governance_response_floor,
                    "configurable_guardrail_floor": configurable_guardrail_floor,
                    "override_cleanup_operability_floor": override_cleanup_operability_floor,
                    "canonical_query_audit_floor": canonical_query_audit_floor,
                    "filtered_human_diff_floor": filtered_human_diff_floor,
                    "cycle_state_policy_floor": cycle_state_policy_floor,
                    "decision_file_export_floor": decision_file_export_floor,
                    "decision_file_roundtrip_floor": decision_file_roundtrip_floor,
                    "decision_validation_floor": decision_validation_floor,
                    "query_profile_audit_floor": query_profile_audit_floor,
                    "cleanup_impact_preview_floor": cleanup_impact_preview_floor,
                    "cycle_evidence_competition_floor": cycle_evidence_competition_floor,
                    "historical_governance_inspection_floor": historical_governance_inspection_floor,
                    "incremental_decision_validation_floor": incremental_decision_validation_floor,
                    "decision_correction_hint_floor": decision_correction_hint_floor,
                    "query_profile_inheritance_floor": query_profile_inheritance_floor,
                    "balanced_history_sampling_floor": balanced_history_sampling_floor,
                    "cleanup_batch_operability_floor": cleanup_batch_operability_floor,
                    "aggregated_history_inspection_floor": aggregated_history_inspection_floor,
                    "suggested_patch_floor": suggested_patch_floor,
                    "patch_roundtrip_floor": patch_roundtrip_floor,
                    "query_profile_hierarchy_floor": query_profile_hierarchy_floor,
                    "pending_cleanup_batch_hygiene_floor": pending_cleanup_batch_hygiene_floor,
                    "provenance_trust_competition_floor": provenance_trust_competition_floor,
                    "governance_dashboard_floor": governance_dashboard_floor,
                    "patch_preview_operability_floor": patch_preview_operability_floor,
                    "batch_patch_governance_floor": batch_patch_governance_floor,
                    "markdown_dashboard_floor": markdown_dashboard_floor,
                    "canonical_window_sampling_floor": canonical_window_sampling_floor,
                    "ledger_retention_hygiene_floor": ledger_retention_hygiene_floor,
                    "configurable_competition_weight_floor": configurable_competition_weight_floor,
                    "preview_promotion_governance_floor": preview_promotion_governance_floor,
                    "guided_study_mode_floor": guided_study_mode_floor,
                    "period_dashboard_floor": period_dashboard_floor,
                    "ledger_compaction_hygiene_floor": ledger_compaction_hygiene_floor,
                    "project_budget_competition_weight_floor": project_budget_competition_weight_floor,
                    "end_to_end_study_flow_floor": end_to_end_study_flow_floor,
                    "guided_checkpoint_governance_floor": guided_checkpoint_governance_floor,
                    "persisted_dashboard_auditability_floor": persisted_dashboard_auditability_floor,
                    "historical_compaction_snapshot_floor": historical_compaction_snapshot_floor,
                    "release_aware_sampling_floor": release_aware_sampling_floor,
                    "retrieval_competition_audit_floor": retrieval_competition_audit_floor,
                    "staged_study_flow_operability_floor": staged_study_flow_operability_floor,
                    "study_to_ask_bridge_floor": study_to_ask_bridge_floor,
                    "grounded_support_snapshot_floor": grounded_support_snapshot_floor,
                    "conflict_aware_answer_floor": conflict_aware_answer_floor,
                    "competition_audit_visibility_floor": competition_audit_visibility_floor,
                    "evidence_handoff_integrity_floor": evidence_handoff_integrity_floor,
                    "retrieval_to_response_alignment_floor": retrieval_to_response_alignment_floor,
                    "primary_evidence_selection_floor": primary_evidence_selection_floor,
                    "source_kind_disagreement_floor": source_kind_disagreement_floor,
                    "conflict_explanation_floor": conflict_explanation_floor,
                    "ask_competition_audit_exposure_floor": ask_competition_audit_exposure_floor,
                    "support_snapshot_snippet_floor": support_snapshot_snippet_floor,
                    "seeded_study_validation_floor": seeded_study_validation_floor,
                    "structured_disagreement_floor": structured_disagreement_floor,
                    "markdown_conflict_audit_floor": markdown_conflict_audit_floor,
                    "project_source_preference_floor": project_source_preference_floor,
                    "readme_path_calibration_floor": readme_path_calibration_floor,
                    "code_test_conflict_resolution_floor": code_test_conflict_resolution_floor,
                    "end_to_end_validation_operability_floor": end_to_end_validation_operability_floor,
                    "disagreement_id_stability_floor": disagreement_id_stability_floor,
                    "grouped_conflict_compactness_floor": grouped_conflict_compactness_floor,
                    "markdown_report_persistence_floor": markdown_report_persistence_floor,
                    "source_ref_policy_resolution_floor": source_ref_policy_resolution_floor,
                    "normative_readme_calibration_floor": normative_readme_calibration_floor,
                    "project_baseline_regression_floor": project_baseline_regression_floor,
                    "custom_fixture_seed_floor": custom_fixture_seed_floor,
                    "fixture_validation_clarity_floor": fixture_validation_clarity_floor,
                    "semantic_fixture_schema_floor": semantic_fixture_schema_floor,
                    "manifest_seed_operability_floor": manifest_seed_operability_floor,
                    "package_to_fixture_conversion_floor": package_to_fixture_conversion_floor,
                    "baseline_markdown_comparison_floor": baseline_markdown_comparison_floor,
                    "recent_ask_audit_filter_floor": recent_ask_audit_filter_floor,
                    "migrated_cluster_stability_floor": migrated_cluster_stability_floor,
                    "smoke_validation_reproducibility_floor": smoke_validation_reproducibility_floor,
                    "schema_documentation_readiness_floor": schema_documentation_readiness_floor,
                    "explicit_schema_migration_floor": explicit_schema_migration_floor,
                    "yaml_manifest_operability_floor": yaml_manifest_operability_floor,
                    "section_aware_memory_build_floor": section_aware_memory_build_floor,
                    "derived_memory_metadata_floor": derived_memory_metadata_floor,
                    "baseline_markdown_readability_floor": baseline_markdown_readability_floor,
                    "smoke_ci_signal_floor": smoke_ci_signal_floor,
                    "validation_failure_taxonomy_floor": validation_failure_taxonomy_floor,
                    "metric_passed": metric_passed,
                    "passed": all(metric_passed.values()),
                    "issues": result.report.issues,
                    "debug": {
                        "aion": bench_session.aion.last_trace,
                        "rift": [event.details for event in recent_events("rift")],
                        "evidence": [event.details for event in recent_events("lattice")],
                    } if debug else {},
                }
            )

    average_wis = round(sum(item["wis"] for item in reports) / len(reports), 4)
    categories = _category_summary(reports)
    regression = _regression_summary(average_wis, categories, reports)
    return {
        "benchmarks": reports,
        "average_wis": average_wis,
        "categories": categories,
        "regressions": regression,
        "phase6a_baseline_wis": PHASE6A_AVERAGE_WIS,
        "regression_floor": PRACTICAL_REGRESSION_FLOOR,
        "passed_regression_floor": bool(regression["passed"]),
    }
