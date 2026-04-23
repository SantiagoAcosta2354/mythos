import json
import shutil
import tempfile
import unittest
from pathlib import Path

from mythos_core.prism.evaluator import evaluate_response
from mythos_core.runtime.pipeline import run_request
from mythos_core.runtime.session import MythosSession
from mythos_core.shared.types import CognitivePlan, ContradictionInfo, EvidenceContext, EvidenceSignal, LatticeClaim, SupportSnapshot


def _copy_fixture_tree(src: Path, dst: Path) -> None:
    if src.is_dir():
        shutil.copytree(src, dst, dirs_exist_ok=True)
    else:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)


def _append_jsonl(path: Path, row: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")


class TestPhase17ARoundtripGovernance(unittest.TestCase):
    def _build_root(self) -> Path:
        root = Path(tempfile.mkdtemp())
        (root / "data" / "fixtures").mkdir(parents=True, exist_ok=True)
        fixture_root = Path(__file__).resolve().parents[1] / "data" / "fixtures"
        for name in [
            "study_policy.json",
            "project_budgets.json",
            "study_query_sets.json",
            "cycle_policy_phase17a.json",
            "study_decision_file_valid_phase17a.json",
            "study_decision_file_invalid_phase17a.json",
            "local_repo_allowlist.json",
            "local_repo_manifest.json",
        ]:
            _copy_fixture_tree(fixture_root / name, root / "data" / "fixtures" / name)
        _copy_fixture_tree(fixture_root / "local_repo_sample", root / "data" / "fixtures" / "local_repo_sample")
        _copy_fixture_tree(fixture_root / "local_repo_sample_extra", root / "data" / "fixtures" / "local_repo_sample_extra")
        return root

    def _seed_queue(self, session: MythosSession) -> None:
        _append_jsonl(
            session.study_engine.review_queue_path,
            {
                "event_type": "study_review_queue",
                "queue_token": "queue_phase17a_fixture",
                "cycle_id": "cycle_phase17a_fixture",
                "items": [
                    {
                        "review_id": "claim_phase17a_001",
                        "item_type": "claim",
                        "claim_id": "claim_phase17a_001",
                        "source_id": "src_phase17a",
                        "source_kind": "file",
                        "project_name": "local-router",
                        "priority": "high",
                        "status": "suggested",
                    },
                    {
                        "review_id": "claim_phase17a_002",
                        "item_type": "claim",
                        "claim_id": "claim_phase17a_002",
                        "source_id": "src_phase17a",
                        "source_kind": "file",
                        "project_name": "local-router",
                        "priority": "normal",
                        "status": "suggested",
                    },
                ],
                "pending": 2,
            },
        )

    def test_decision_file_roundtrip_validates_and_applies(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            self._seed_queue(session)
            decision_file = root / "data" / "fixtures" / "study_decision_file_valid_phase17a.json"
            validation = session.study_engine.validate_decision_file(decision_file, cycle_id="cycle_phase17a_fixture")
            self.assertTrue(validation["valid"])
            self.assertEqual(validation["item_count"], 2)

            preview = session.study_engine.apply_decision_file(
                decision_file,
                cycle_id="cycle_phase17a_fixture",
                reviewer="phase17a-reviewer",
                dry_run=True,
            )
            self.assertEqual(preview["applied"], 0)
            self.assertTrue(preview["valid"])

            applied = session.study_engine.apply_decision_file(
                decision_file,
                cycle_id="cycle_phase17a_fixture",
                reviewer="phase17a-reviewer",
                reason="phase17a apply fixture",
                dry_run=False,
            )
            self.assertEqual(applied["applied"], 2)
            inspected = session.study_engine.inspect(
                include_history_window=True,
                history_kinds=["decision_file_apply"],
                cycle_id="cycle_phase17a_fixture",
            )
            self.assertEqual(inspected["governance_history_window"]["count"], 1)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_decision_file_validation_reports_item_errors(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            self._seed_queue(session)
            decision_file = root / "data" / "fixtures" / "study_decision_file_invalid_phase17a.json"
            validation = session.study_engine.validate_decision_file(decision_file, cycle_id="cycle_phase17a_fixture")
            self.assertFalse(validation["valid"])
            errors = {row["error"] for row in validation["errors"]}
            self.assertIn("duplicate_review_id", errors)
            self.assertIn("conflicting_decisions", errors)
            self.assertIn("unknown_review_id", errors)
            self.assertIn("missing_reviewer", errors)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_query_profiles_and_history_sampling_run_without_writing(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            _append_jsonl(
                root / "data" / "runtime" / "study_project_query_history.jsonl",
                {
                    "event_type": "study_project_retrieval_query",
                    "run_id": "query_history_phase17a",
                    "timestamp": 9999999999.0,
                    "project_name": "local-router",
                    "cycle_id": "cycle_phase17a_queries",
                    "query": "sampled router governance query",
                    "action": "tombstone",
                    "action_type": "retrieval_before_after",
                    "recorded_by": "phase17a",
                },
            )
            query_sets = session.study_engine.load_query_sets(
                project="local-router",
                purpose="cycle_audit",
                profile="local_router_safety",
                domain="systems",
            )
            self.assertGreaterEqual(query_sets["query_count"], 2)
            result = session.study_engine.retrieval_impact_audit(
                memory_store=session.memory_store,
                project="local-router",
                cycle_id="cycle_phase17a_queries",
                query_set=True,
                query_purpose="cycle_audit",
                query_profile="local_router_safety",
                domain="systems",
                sample_history=True,
                sample_limit=1,
                dry_run=True,
            )
            self.assertEqual(result["profile"], "local_router_safety")
            self.assertEqual(len(result["sampled_queries"]), 1)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_assisted_cleanup_reports_impact_preview(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            cycle_id = "cycle_phase17a_cleanup"
            session.study_engine.apply_budget_override(
                cycle_id=cycle_id,
                project_name="local-router",
                overrides={"max_claims_per_cycle": 4},
                reason="expired phase17a fixture",
                requester="phase17a",
                ttl_hours=-2,
                dry_run=False,
            )
            preview = session.study_engine.cleanup_budget_overrides(
                cycle_id=cycle_id,
                project_name="local-router",
                min_age_hours=1,
                dry_run=True,
            )
            self.assertEqual(preview["planned"], 1)
            self.assertEqual(preview["impact_preview"]["affected_projects"], ["local-router"])
            applied = session.study_engine.cleanup_budget_overrides(
                cycle_id=cycle_id,
                project_name="local-router",
                min_age_hours=1,
                reason="assisted cleanup",
                requester="phase17a",
                dry_run=False,
            )
            self.assertEqual(applied["applied"], 1)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_cycle_evidence_competition_policy_marks_response_cautious(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            closed_cycle = "cycle_phase17a_closed"
            archived_cycle = "cycle_phase17a_archived"
            for cycle, state in [(closed_cycle, "closed"), (archived_cycle, "archived")]:
                session.study_engine.cycle_transition(cycle, "open", reason="start", reviewer="phase17a", dry_run=False)
                session.study_engine.cycle_transition(cycle, state, reason=f"mark {state}", reviewer="phase17a", dry_run=False)
            closed = session.memory_store.store(
                "Router governance fallback uses closed cycle evidence for stable routing behavior.",
                memory_type="study_claim",
                source_ref="study:src17:file:docs:closed.md#claim=claim_closed",
                gravity_score=0.74,
                confidence=0.84,
            )
            closed.semantic_tags.extend(["study:approved", "study:project:local-router", f"study:cycle:{closed_cycle}"])
            session.memory_store.update(closed)
            archived = session.memory_store.store(
                "Router governance fallback has archived cycle evidence for older routing behavior.",
                memory_type="study_claim",
                source_ref="study:src17:file:docs:archived.md#claim=claim_archived",
                gravity_score=0.73,
                confidence=0.80,
            )
            archived.semantic_tags.extend(["study:approved", "study:project:local-router", f"study:cycle:{archived_cycle}"])
            session.memory_store.update(archived)
            ungoverned = session.memory_store.store(
                "Router governance fallback also has ungoverned study evidence that should be compared cautiously.",
                memory_type="study_claim",
                source_ref="study:src17:file:docs:ungoverned.md#claim=claim_ungoverned",
                gravity_score=0.72,
                confidence=0.78,
            )
            ungoverned.semantic_tags.extend(["study:approved", "study:project:local-router"])
            session.memory_store.update(ungoverned)

            result = run_request(session, "How does router governance fallback behave?", allow_learning=False, persist=False)
            self.assertGreaterEqual(result.report.cycle_evidence_competition_discipline, 0.5)
            self.assertGreaterEqual(result.report.cycle_governance_response_alignment, 0.5)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_grouped_diff_export_and_history_window(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            _append_jsonl(
                session.study_engine.review_decisions_path,
                {
                    "queue_token": "queue_left",
                    "cycle_id": "cycle_phase17a_left",
                    "review_id": "claim_phase17a_001",
                    "decision": "rejected",
                    "comment": "old comment",
                    "reviewer": "phase17a-reviewer",
                    "priority": "high",
                    "project_name": "local-router",
                    "source_kind": "file",
                },
            )
            _append_jsonl(
                session.study_engine.review_decisions_path,
                {
                    "queue_token": "queue_right",
                    "cycle_id": "cycle_phase17a_right",
                    "review_id": "claim_phase17a_001",
                    "decision": "approved",
                    "comment": "new comment",
                    "reviewer": "phase17a-reviewer",
                    "priority": "high",
                    "project_name": "local-router",
                    "source_kind": "file",
                },
            )
            diff = session.study_engine.compare_cycles(
                "cycle_phase17a_left",
                "cycle_phase17a_right",
                reviewer="phase17a-reviewer",
                priority="high",
                grouped=True,
                export_markdown=True,
                dry_run=True,
            )
            self.assertIn("Grouped Claim/Source Diff", diff["grouped_human_diff"]["markdown"])
            self.assertEqual(diff["grouped_human_diff"]["grouped"]["by_reviewer"]["phase17a-reviewer"], 1)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_prism_phase17a_metrics(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            closed = session.memory_store.store(
                "Decision file roundtrip, query profiles, cleanup preview, and history windows support phase17a governance.",
                memory_type="study_claim",
                source_ref="study:src17:file:docs:roundtrip.md#claim=claim17",
                gravity_score=0.7,
                confidence=0.82,
            )
            closed.semantic_tags.extend(["study:approved", "study:project:local-router", "study:cycle_state:closed"])
            archived = session.memory_store.store(
                "Archived cycle evidence competes with closed cycle evidence and requires cautious synthesis.",
                memory_type="study_claim",
                source_ref="study:src17:file:docs:archived.md#claim=claim17b",
                gravity_score=0.68,
                confidence=0.78,
            )
            archived.semantic_tags.extend(["study:approved", "study:project:local-router", "study:cycle_state:archived"])
            claim = LatticeClaim(
                "definition",
                "Decision file roundtrip and query profiles support phase17a governance.",
                "definition",
                [closed.memory_id, archived.memory_id],
                0.8,
                claim_id="claim17",
                source_id="src17",
                source_kind="file",
                source_subkind="docs",
                path_ref="docs/roundtrip.md",
                provenance={
                    "decision_file_roundtrip": {"applied": 2},
                    "decision_file_validation": {"valid": True},
                    "query_profile": "local_router_safety",
                    "cleanup_impact_preview": {"planned_cleaned": 1},
                    "governance_history_window": {"count": 2},
                },
            )
            ctx = EvidenceContext(
                status="conflict",
                confidence=0.6,
                signals=[EvidenceSignal(closed.memory_id, "central", 0.8, 0.8, 0.7, 0.8)],
                contradiction=ContradictionInfo(has_conflict=True, conflicts=["study_cycle_competing_governance"]),
                support_snapshot=SupportSnapshot(primary_evidence=[closed.memory_id], support_evidence=[archived.memory_id]),
            )
            report = evaluate_response(
                "How does phase17a governance work?",
                "Respuesta cauta con evidencia gobernada: decision file roundtrip, query profiles, cleanup preview, and history windows support phase17a governance.",
                CognitivePlan("memory_augmented", 2, "semantic", "basic", "augmented", 100, 100, False),
                [closed, archived],
                [],
                evidence_context=ctx,
                native_claims=[claim],
            )
            self.assertGreaterEqual(report.decision_file_roundtrip_quality, 0.8)
            self.assertGreaterEqual(report.decision_validation_quality, 0.8)
            self.assertGreaterEqual(report.query_profile_audit_quality, 0.8)
            self.assertGreaterEqual(report.cleanup_impact_preview_quality, 0.8)
            self.assertGreaterEqual(report.cycle_evidence_competition_discipline, 0.8)
            self.assertGreaterEqual(report.historical_governance_inspection_quality, 0.8)
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
