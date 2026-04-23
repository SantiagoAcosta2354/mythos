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


class TestPhase16ACycleGuardrails(unittest.TestCase):
    def _build_root(self) -> Path:
        root = Path(tempfile.mkdtemp())
        (root / "data" / "fixtures").mkdir(parents=True, exist_ok=True)
        fixture_root = Path(__file__).resolve().parents[1] / "data" / "fixtures"
        for name in [
            "study_policy.json",
            "project_budgets.json",
            "cycle_guardrails_phase16a.json",
            "local_repo_allowlist.json",
            "local_repo_manifest.json",
            "study_review_decisions_phase14b.json",
        ]:
            _copy_fixture_tree(fixture_root / name, root / "data" / "fixtures" / name)
        _copy_fixture_tree(fixture_root / "local_repo_sample", root / "data" / "fixtures" / "local_repo_sample")
        _copy_fixture_tree(fixture_root / "local_repo_sample_extra", root / "data" / "fixtures" / "local_repo_sample_extra")
        return root

    def _intake_review_ingest(self, session: MythosSession, cycle_id: str) -> str:
        intake = session.study_engine.intake(
            repo_manifest=session.root / "data" / "fixtures" / "local_repo_manifest.json",
            allowlist_file=session.root / "data" / "fixtures" / "local_repo_allowlist.json",
            dry_run=False,
            review_queue=True,
            cycle_id=cycle_id,
        )
        token = intake["review_queue"]["queue_token"]
        session.study_engine.review_cycle(cycle_id, approve_all=True, dry_run=False)
        session.study_engine.ingest_approved_claims(
            session.memory_store,
            queue_token=token,
            dry_run=False,
            cycle_id=cycle_id,
        )
        return token

    def test_close_guardrail_blocks_pending_and_bypass_is_audited(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            cycle_id = "cycle_phase16a_pending"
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
                reason="attempt close with pending review",
                reviewer="tester",
                dry_run=True,
            )
            self.assertTrue(blocked["blocked_by_guardrails"])
            self.assertIn("pending_reviews", blocked["guardrails"]["blocked_checks"])

            bypassed = session.study_engine.cycle_transition(
                cycle_id,
                "closed",
                reason="operator accepted pending review risk",
                reviewer="tester",
                dry_run=False,
                bypass_guardrails=True,
                guardrail_reason="phase16a test bypass",
            )
            self.assertTrue(bypassed["applied"])
            self.assertTrue(bypassed["guardrails"]["bypassed"])
            inspected = session.study_engine.inspect(include_guardrails=True, include_cycle_summary=True, cycle_id=cycle_id)
            self.assertIn("closure_guardrails", inspected)
            self.assertGreaterEqual(inspected["cycle_summary"]["counters"]["guardrail_events"], 1)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_expired_override_cleanup_is_visible_and_audited(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            cycle_id = "cycle_phase16a_override"
            session.study_engine.apply_budget_override(
                cycle_id=cycle_id,
                project_name="local-router",
                overrides={"max_claims_per_cycle": 3},
                reason="short lived",
                requester="tester",
                ttl_hours=-0.01,
                dry_run=False,
            )
            inspected = session.study_engine.inspect(
                include_override_lifecycle=True,
                include_cycle_summary=True,
                cycle_id=cycle_id,
            )
            self.assertEqual(inspected["override_lifecycle"][0]["lifecycle_status"], "expired")
            preview = session.study_engine.cleanup_budget_overrides(cycle_id=cycle_id, reason="cleanup preview", requester="tester", dry_run=True)
            self.assertEqual(preview["planned"], 1)
            applied = session.study_engine.cleanup_budget_overrides(cycle_id=cycle_id, reason="cleanup apply", requester="tester", dry_run=False)
            self.assertEqual(applied["applied"], 1)
            inspected_after = session.study_engine.inspect(include_override_lifecycle=True, cycle_id=cycle_id)
            self.assertTrue(any(row["lifecycle_status"] == "cleaned" for row in inspected_after["override_lifecycle"]))
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_project_query_history_records_operator_and_cycle(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            cycle_id = "cycle_phase16a_query"
            self._intake_review_ingest(session, cycle_id)
            audit = session.study_engine.retrieval_impact_audit(
                session.memory_store,
                project="local-router",
                query="router fallback behavior",
                cycle_id=cycle_id,
                before_after=True,
                action="tombstone",
                record_query=True,
                recorded_by="fixture-reviewer",
                dry_run=False,
            )
            self.assertIn("query_record", audit)
            inspected = session.study_engine.inspect(include_query_history=True, include_cycle_summary=True, cycle_id=cycle_id)
            self.assertEqual(inspected["project_query_history"][0]["recorded_by"], "fixture-reviewer")
            self.assertEqual(inspected["project_query_history"][0]["action_type"], "retrieval_before_after")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_cycle_diff_includes_human_claim_source_memory_sections(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            self._intake_review_ingest(session, "cycle_phase16a_left")
            self._intake_review_ingest(session, "cycle_phase16a_right")
            session.study_engine.tombstone_study_memory(
                session.memory_store,
                project="local-router",
                cycle_id="cycle_phase16a_right",
                reason="diff tombstone",
                dry_run=False,
            )
            diff = session.study_engine.compare_cycles("cycle_phase16a_left", "cycle_phase16a_right")
            self.assertIn("human_diff", diff)
            self.assertIn("## Claim And Source Human Diff", diff["report"])
            self.assertIn("memory_changes", diff["human_diff"])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_cycle_aware_retrieval_marks_closed_cycle_evidence(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            cycle_id = "cycle_phase16a_closed"
            item = session.memory_store.store(
                "Router fallback behavior is governed by a closed study cycle.",
                memory_type="study_claim",
                source_ref="study:src_phase16a:file:docs:router.md#claim=claim_phase16a_closed",
                gravity_score=0.7,
                confidence=0.84,
            )
            item.semantic_tags.extend(["study:approved", "study:project:local-router", f"study:cycle:{cycle_id}"])
            session.memory_store.update(item)
            session.study_engine.cycle_transition(cycle_id, "open", reason="start", reviewer="tester", dry_run=False)
            session.study_engine.cycle_transition(cycle_id, "closed", reason="clean close", reviewer="tester", dry_run=False)
            result = run_request(session, "What is router fallback behavior?", allow_learning=False, persist=False)
            used = {tag for memory in result.memories for tag in memory.semantic_tags}
            self.assertIn("study:cycle_state:closed", used)
            self.assertGreaterEqual(result.report.cycle_aware_retrieval_discipline, 0.8)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_prism_phase16a_metrics(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            item = session.memory_store.store(
                "Cycle guardrails and query history support governed study responses.",
                memory_type="study_claim",
                source_ref="study:src_phase16a:file:docs:cycle.md#claim=claim_phase16a_metric",
                gravity_score=0.7,
                confidence=0.8,
            )
            item.semantic_tags.extend([
                "study:approved",
                "study:project:local-router",
                "study:claim:claim_phase16a_metric",
                "study:cycle:cycle_metric_16a",
                "study:cycle_state:closed",
            ])
            claim = LatticeClaim(
                "definition",
                "Cycle guardrails and query history support governed study responses.",
                "definition",
                [item.memory_id],
                0.8,
                claim_id="claim_phase16a_metric",
                source_id="src_phase16a",
                source_kind="file",
                source_subkind="docs",
                path_ref="docs/cycle.md",
                provenance={
                    "cycle_id": "cycle_metric_16a",
                    "cycle_state": "closed",
                    "closure_guardrails": {"passed": True},
                    "override_lifecycle": [{"lifecycle_status": "cleaned"}],
                    "project_query_history": [{"recorded_by": "tester"}],
                    "claim_source_diff": {"claims_added": ["claim_phase16a_metric"]},
                    "before_after_audit": {"active_count_delta": -1},
                    "cycle_diff_report": "# MYTHOS Study Cycle Diff",
                },
            )
            ctx = EvidenceContext(
                status="strong",
                confidence=0.8,
                signals=[EvidenceSignal(item.memory_id, "central", 0.8, 0.8, 0.7, 0.8)],
                support_snapshot=SupportSnapshot(primary_evidence=[item.memory_id]),
            )
            report = evaluate_response(
                "What are cycle guardrails?",
                "Respuesta sintetizada desde memoria activa: Cycle guardrails and query history support governed study responses.",
                CognitivePlan("memory_augmented", 2, "semantic", "basic", "augmented", 100, 100, False),
                [item],
                [],
                evidence_context=ctx,
                native_claims=[claim],
            )
            self.assertGreaterEqual(report.cycle_closure_guardrail_quality, 0.8)
            self.assertGreaterEqual(report.override_lifecycle_hygiene, 0.8)
            self.assertGreaterEqual(report.project_query_history_quality, 0.8)
            self.assertGreaterEqual(report.claim_source_diff_human_quality, 0.8)
            self.assertGreaterEqual(report.cycle_aware_retrieval_discipline, 0.8)
            self.assertGreaterEqual(report.cycle_governance_response_alignment, 0.7)
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
