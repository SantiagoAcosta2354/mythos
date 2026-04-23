import json
import shutil
import tempfile
import unittest
from pathlib import Path

from mythos_core.prism.evaluator import evaluate_response
from mythos_core.runtime.pipeline import run_request
from mythos_core.runtime.session import MythosSession
from mythos_core.shared.types import CognitivePlan, EvidenceContext, EvidenceSignal, LatticeClaim, SupportSnapshot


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


class TestPhase16BOperableCycleGovernance(unittest.TestCase):
    def _build_root(self) -> Path:
        root = Path(tempfile.mkdtemp())
        (root / "data" / "fixtures").mkdir(parents=True, exist_ok=True)
        fixture_root = Path(__file__).resolve().parents[1] / "data" / "fixtures"
        for name in [
            "study_policy.json",
            "project_budgets.json",
            "cycle_policy_phase16b.json",
            "study_query_sets.json",
            "local_repo_allowlist.json",
            "local_repo_manifest.json",
        ]:
            _copy_fixture_tree(fixture_root / name, root / "data" / "fixtures" / name)
        _copy_fixture_tree(fixture_root / "local_repo_sample", root / "data" / "fixtures" / "local_repo_sample")
        _copy_fixture_tree(fixture_root / "local_repo_sample_extra", root / "data" / "fixtures" / "local_repo_sample_extra")
        return root

    def test_configurable_closure_policy_requires_reason_and_audits_bypass(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            cycle_id = "cycle_phase16b_blocked"
            session.study_engine.intake(
                repo_manifest=root / "data" / "fixtures" / "local_repo_manifest.json",
                allowlist_file=root / "data" / "fixtures" / "local_repo_allowlist.json",
                dry_run=False,
                review_queue=True,
                cycle_id=cycle_id,
            )
            blocked = session.study_engine.cycle_transition(
                cycle_id,
                "closed",
                reason="short",
                reviewer="phase16b-reviewer",
                dry_run=True,
            )
            self.assertTrue(blocked["blocked_by_guardrails"])
            self.assertIn("pending_reviews", blocked["guardrails"]["blocked_checks"])

            bypassed = session.study_engine.cycle_transition(
                cycle_id,
                "closed",
                reason="closing with explicit operator acceptance",
                reviewer="phase16b-reviewer",
                dry_run=False,
                bypass_guardrails=True,
                guardrail_reason="phase16b pending review bypass",
            )
            self.assertTrue(bypassed["applied"])
            self.assertTrue(bypassed["guardrails"]["bypassed"])
            inspected = session.study_engine.inspect(include_bypass_history=True, include_cycle_summary=True, cycle_id=cycle_id)
            self.assertGreaterEqual(len(inspected["bypass_history"]), 1)
            self.assertIn("require_bypass_if_pending_reviews", inspected["cycle_summary"]["guardrail_policy"])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_programmable_override_cleanup_filters_by_age(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            cycle_id = "cycle_phase16b_cleanup"
            session.study_engine.apply_budget_override(
                cycle_id=cycle_id,
                project_name="local-router",
                overrides={"max_claims_per_cycle": 4},
                reason="expired fixture override",
                requester="phase16b",
                ttl_hours=-2,
                dry_run=False,
            )
            skipped = session.study_engine.cleanup_budget_overrides(cycle_id=cycle_id, min_age_hours=3, dry_run=True)
            self.assertEqual(skipped["planned"], 0)
            preview = session.study_engine.cleanup_budget_overrides(cycle_id=cycle_id, project_name="local-router", min_age_hours=1, dry_run=True)
            self.assertEqual(preview["planned"], 1)
            applied = session.study_engine.cleanup_budget_overrides(
                cycle_id=cycle_id,
                project_name="local-router",
                reason="scheduled cleanup",
                requester="phase16b",
                min_age_hours=1,
                dry_run=False,
            )
            self.assertEqual(applied["applied"], 1)
            inspected = session.study_engine.inspect(include_cleanup_preview=True, include_override_lifecycle=True, cycle_id=cycle_id)
            self.assertTrue(any(row.get("lifecycle_status") == "cleaned" for row in inspected["override_lifecycle"]))
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_canonical_query_sets_run_without_writing_by_default(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            query_sets = session.study_engine.load_query_sets(project="local-router")
            self.assertIn("before_after_tombstone", query_sets["purposes"])
            result = session.study_engine.retrieval_impact_audit(
                memory_store=session.memory_store,
                project="local-router",
                cycle_id="cycle_phase16b_queries",
                query_set=True,
                query_purpose="before_after_tombstone",
                dry_run=True,
            )
            self.assertEqual(result["purpose"], "before_after_tombstone")
            self.assertGreaterEqual(result["query_count"], 1)
            inspected = session.study_engine.inspect(include_query_sets=True, project="local-router")
            self.assertIn("canonical_query_sets", inspected)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_filtered_human_diff_and_decision_file_export(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            queue = {
                "event_type": "study_review_queue",
                "queue_token": "queue_phase16b",
                "cycle_id": "cycle_phase16b_right",
                "items": [
                    {
                        "review_id": "claim_001",
                        "item_type": "claim",
                        "claim_id": "claim_phase16b",
                        "source_id": "src_phase16b",
                        "source_kind": "file",
                        "project_name": "local-router",
                        "priority": "high",
                        "status": "suggested",
                    }
                ],
                "pending": 1,
            }
            _append_jsonl(session.study_engine.review_queue_path, queue)
            _append_jsonl(
                session.study_engine.review_decisions_path,
                {
                    "queue_token": "queue_left",
                    "cycle_id": "cycle_phase16b_left",
                    "review_id": "claim_001",
                    "decision": "rejected",
                    "comment": "old comment",
                    "reviewer": "phase16b-reviewer",
                    "priority": "high",
                    "project_name": "local-router",
                    "source_kind": "file",
                },
            )
            _append_jsonl(
                session.study_engine.review_decisions_path,
                {
                    "queue_token": "queue_phase16b",
                    "cycle_id": "cycle_phase16b_right",
                    "review_id": "claim_001",
                    "decision": "approved",
                    "comment": "new comment",
                    "reviewer": "phase16b-reviewer",
                    "priority": "high",
                    "project_name": "local-router",
                    "source_kind": "file",
                },
            )
            diff = session.study_engine.compare_cycles(
                "cycle_phase16b_left",
                "cycle_phase16b_right",
                reviewer="phase16b-reviewer",
                priority="high",
                project="local-router",
                source_kind="file",
            )
            self.assertEqual(diff["human_diff"]["summary"]["decision_changes"], 1)
            self.assertIn("Active Filters", diff["report"])

            preview = session.study_engine.export_cycle_decision_file("cycle_phase16b_right", reviewer="phase16b-reviewer", dry_run=True)
            self.assertEqual(len(preview["decision_file"]["items"]), 1)
            applied = session.study_engine.export_cycle_decision_file("cycle_phase16b_right", reviewer="phase16b-reviewer", dry_run=False)
            self.assertTrue(Path(applied["path"]).exists())
            inspected = session.study_engine.inspect(include_decision_files=True, cycle_id="cycle_phase16b_right")
            self.assertGreaterEqual(len(inspected["generated_decision_files"]), 1)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_archived_cycle_evidence_triggers_cautious_policy(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            cycle_id = "cycle_phase16b_archived"
            item = session.memory_store.store(
                "Router fallback behavior is archived study evidence for operational review.",
                memory_type="study_claim",
                source_ref="study:src_phase16b:file:docs:router.md#claim=claim_phase16b_archived",
                gravity_score=0.72,
                confidence=0.84,
            )
            item.semantic_tags.extend(["study:approved", "study:project:local-router", f"study:cycle:{cycle_id}"])
            session.memory_store.update(item)
            session.study_engine.cycle_transition(cycle_id, "open", reason="start archived cycle", reviewer="tester", dry_run=False)
            session.study_engine.cycle_transition(cycle_id, "archived", reason="archive completed cycle", reviewer="tester", dry_run=False)
            result = run_request(session, "What is router fallback behavior?", allow_learning=False, persist=False)
            tags = {tag for memory in result.memories for tag in memory.semantic_tags}
            self.assertIn("study:cycle_state:archived", tags)
            self.assertGreaterEqual(result.report.cycle_state_policy_discipline, 0.5)
            self.assertGreaterEqual(result.report.cycle_aware_retrieval_discipline, 0.5)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_prism_phase16b_metrics(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            item = session.memory_store.store(
                "Configurable guardrails, canonical query sets, filtered diffs, and decision file exports support operable cycle governance.",
                memory_type="study_claim",
                source_ref="study:src_phase16b:file:docs:cycle.md#claim=claim_phase16b_metric",
                gravity_score=0.7,
                confidence=0.8,
            )
            item.semantic_tags.extend([
                "study:approved",
                "study:project:local-router",
                "study:claim:claim_phase16b_metric",
                "study:cycle:cycle_metric_16b",
                "study:cycle_state:closed",
            ])
            claim = LatticeClaim(
                "definition",
                "Configurable guardrails and decision file exports support operable cycle governance.",
                "definition",
                [item.memory_id],
                0.8,
                claim_id="claim_phase16b_metric",
                source_id="src_phase16b",
                source_kind="file",
                source_subkind="docs",
                path_ref="docs/cycle.md",
                provenance={
                    "cycle_id": "cycle_metric_16b",
                    "cycle_state": "closed",
                    "guardrail_policy": {"require_bypass_if_pending_reviews": True},
                    "override_cleanup_preview": {"planned": 1},
                    "canonical_query_sets": {"local-router": ["retrieval_impact"]},
                    "claim_source_diff": {"filters": {"reviewer": "phase16b-reviewer"}, "summary": {"decision_changes": 1}},
                    "decision_file_export": {"item_count": 1},
                },
            )
            ctx = EvidenceContext(
                status="strong",
                confidence=0.8,
                signals=[EvidenceSignal(item.memory_id, "central", 0.8, 0.8, 0.7, 0.8)],
                support_snapshot=SupportSnapshot(primary_evidence=[item.memory_id]),
            )
            report = evaluate_response(
                "What is operable cycle governance?",
                "Respuesta sintetizada desde memoria activa: configurable guardrails and decision file exports support operable cycle governance.",
                CognitivePlan("memory_augmented", 2, "semantic", "basic", "augmented", 100, 100, False),
                [item],
                [],
                evidence_context=ctx,
                native_claims=[claim],
            )
            self.assertGreaterEqual(report.configurable_guardrail_governance, 0.8)
            self.assertGreaterEqual(report.override_cleanup_operability, 0.8)
            self.assertGreaterEqual(report.canonical_query_audit_quality, 0.8)
            self.assertGreaterEqual(report.filtered_human_diff_quality, 0.8)
            self.assertGreaterEqual(report.cycle_state_policy_discipline, 0.8)
            self.assertGreaterEqual(report.decision_file_export_quality, 0.8)
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
