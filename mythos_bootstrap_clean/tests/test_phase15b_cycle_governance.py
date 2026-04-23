import shutil
import tempfile
import unittest
from pathlib import Path

from mythos_core.prism.evaluator import evaluate_response
from mythos_core.runtime.session import MythosSession
from mythos_core.shared.types import CognitivePlan, EvidenceContext, EvidenceSignal, LatticeClaim, SupportSnapshot


def _copy_fixture_tree(src: Path, dst: Path) -> None:
    if src.is_dir():
        shutil.copytree(src, dst, dirs_exist_ok=True)
    else:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)


class TestPhase15BCycleGovernance(unittest.TestCase):
    def _build_root(self) -> Path:
        root = Path(tempfile.mkdtemp())
        (root / "data" / "fixtures").mkdir(parents=True, exist_ok=True)
        fixture_root = Path(__file__).resolve().parents[1] / "data" / "fixtures"
        for name in [
            "study_policy.json",
            "project_budgets.json",
            "cycle_overrides_phase15b.json",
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

    def test_cycle_state_transitions_are_audited(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            opened = session.study_engine.cycle_transition("cycle_state_demo", "open", reason="start", reviewer="tester", dry_run=False)
            reviewed = session.study_engine.cycle_transition("cycle_state_demo", "reviewed", reason="reviewed", reviewer="tester", dry_run=False)
            closed = session.study_engine.cycle_transition("cycle_state_demo", "closed", reason="close", reviewer="tester", dry_run=False)
            reopened = session.study_engine.cycle_transition("cycle_state_demo", "open", reason="reopen", reviewer="tester", dry_run=False)
            self.assertTrue(opened["applied"])
            self.assertEqual(reviewed["state_to"], "reviewed")
            self.assertEqual(closed["state_to"], "closed")
            self.assertEqual(reopened["summary"]["state"], "open")
            self.assertGreaterEqual(reopened["summary"]["counters"]["state_transitions"], 4)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_cycle_accumulates_operations_and_before_after(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            cycle_id = "cycle_accum_demo"
            token = self._intake_review_ingest(session, cycle_id)
            audit = session.study_engine.retrieval_impact_audit(
                session.memory_store,
                project="local-router",
                query="router",
                cycle_id=cycle_id,
                before_after=True,
                action="tombstone",
                record_query=True,
                dry_run=False,
            )
            self.assertIn("before", audit)
            session.study_engine.tombstone_study_memory(session.memory_store, project="local-router", cycle_id=cycle_id, dry_run=False)
            session.study_engine.tombstone_study_memory(session.memory_store, project="local-router", cycle_id=cycle_id, restore=True, dry_run=False)
            session.study_engine.export_snapshot(queue_token=token, cycle_id=cycle_id, dry_run=False)
            session.study_engine.export_cycle_report(cycle_id, dry_run=False)
            summary = session.study_engine.cycle_summary(cycle_id, memory_store=session.memory_store)
            self.assertGreaterEqual(summary["counters"]["intake"], 1)
            self.assertGreaterEqual(summary["counters"]["review_decisions"], 1)
            self.assertGreaterEqual(summary["counters"]["ingestions"], 1)
            self.assertGreaterEqual(summary["counters"]["tombstones"], 1)
            self.assertGreaterEqual(summary["counters"]["restores"], 1)
            self.assertGreaterEqual(summary["counters"]["snapshots"], 1)
            self.assertGreaterEqual(summary["counters"]["reports"], 1)
            self.assertGreaterEqual(summary["counters"]["retrieval_audits"], 1)
            self.assertTrue(summary["before_after_audits"])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_budget_override_is_audited_and_enforced_for_cycle(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            cycle_id = "cycle_override_demo"
            override = session.study_engine.apply_budget_override(
                cycle_id=cycle_id,
                project_name="local-router",
                overrides={"max_claims_per_cycle": 3},
                reason="temporary test override",
                requester="tester",
                dry_run=False,
            )
            self.assertTrue(override["applied"])
            intake = session.study_engine.intake(
                repo_manifest=root / "data" / "fixtures" / "local_repo_manifest.json",
                allowlist_file=root / "data" / "fixtures" / "local_repo_allowlist.json",
                dry_run=True,
                review_queue=True,
                cycle_id=cycle_id,
            )
            budget = intake["budget_summary"]["projects"]["local-router"]["budget"]
            self.assertEqual(budget["max_claims_per_cycle"], 3)
            inspected = session.study_engine.inspect(include_overrides=True, include_cycle_summary=True, cycle_id=cycle_id)
            self.assertEqual(inspected["budget_overrides"][0]["requester"], "tester")
            self.assertEqual(inspected["cycle_summary"]["counters"]["budget_overrides"], 1)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_cycle_diff_report_is_human_readable(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            self._intake_review_ingest(session, "cycle_diff_left")
            self._intake_review_ingest(session, "cycle_diff_right")
            session.study_engine.apply_budget_override(
                "cycle_diff_right",
                "local-router",
                {"max_tombstones_per_cycle": 3},
                reason="diff example",
                requester="tester",
                dry_run=False,
            )
            diff = session.study_engine.compare_cycles("cycle_diff_left", "cycle_diff_right")
            self.assertTrue(diff["found"])
            self.assertIn("# MYTHOS Study Cycle Diff", diff["report"])
            self.assertIn("## Budget Usage Delta", diff["report"])
            self.assertIn("## Memory And Review Changes", diff["report"])
            self.assertIn("risk_delta", diff["diff"])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_inspect_cycle_vnext_includes_overrides_queries_and_before_after(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            cycle_id = "cycle_inspect_vnext"
            self._intake_review_ingest(session, cycle_id)
            session.study_engine.apply_budget_override(
                cycle_id,
                "local-router",
                {"max_claims_per_cycle": 3},
                reason="inspect override",
                requester="tester",
                dry_run=False,
            )
            session.study_engine.retrieval_impact_audit(
                session.memory_store,
                project="local-router",
                query="router",
                cycle_id=cycle_id,
                before_after=True,
                action="tombstone",
                record_query=True,
                dry_run=False,
            )
            inspected = session.study_engine.inspect(
                include_cycle_summary=True,
                include_overrides=True,
                include_query_history=True,
                include_before_after=True,
                cycle_id=cycle_id,
                memory_store=session.memory_store,
            )
            self.assertIn("cycle_summary", inspected)
            self.assertTrue(inspected["budget_overrides"])
            self.assertTrue(inspected["query_history"])
            self.assertTrue(inspected["before_after_audits"])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_prism_phase15b_metrics(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            item = session.memory_store.store(
                "Cycle governed study memory supports before after audit and budget overrides.",
                memory_type="study_claim",
                source_ref="study:src_cycle:file:config:config/router.json#claim=claim_cycle_15b",
                gravity_score=0.7,
                confidence=0.8,
            )
            item.semantic_tags.extend([
                "study:approved",
                "study:project:local-router",
                "study:claim:claim_cycle_15b",
                "study:cycle:cycle_metric_15b",
            ])
            session.memory_store.update(item)
            claim = LatticeClaim(
                "definition",
                "Cycle governed study memory supports before after audit and budget overrides.",
                "definition",
                [item.memory_id],
                0.8,
                claim_id="claim_cycle_15b",
                source_id="src_cycle",
                source_kind="file",
                source_subkind="config",
                path_ref="config/router.json",
                provenance={
                    "cycle_id": "cycle_metric_15b",
                    "cycle_state": "closed",
                    "cycle_summary": {"ingestions": 1, "reports": 1},
                    "before_after_audit": {"active_count_delta": -1},
                    "budget_override": {"max_claims_per_cycle": 3},
                    "cycle_review": {"pending": 0},
                    "cycle_diff_report": "# MYTHOS Study Cycle Diff",
                    "project_budget": {"project_name": "local-router"},
                    "risk_preview": {"risk_level": "medium"},
                },
            )
            ctx = EvidenceContext(
                status="strong",
                confidence=0.8,
                signals=[EvidenceSignal(item.memory_id, "central", 0.8, 0.8, 0.7, 0.8)],
                support_snapshot=SupportSnapshot(primary_evidence=[item.memory_id]),
            )
            report = evaluate_response(
                "How are study cycles governed?",
                "Respuesta sintetizada desde memoria activa: Cycle governed study memory supports before after audit and budget overrides.",
                CognitivePlan("memory_augmented", 2, "semantic", "basic", "augmented", 100, 100, False),
                [item],
                [],
                evidence_context=ctx,
                native_claims=[claim],
            )
            self.assertGreaterEqual(report.cycle_state_governance, 0.8)
            self.assertGreaterEqual(report.cycle_accumulation_quality, 0.8)
            self.assertGreaterEqual(report.retrieval_before_after_audit_quality, 0.8)
            self.assertGreaterEqual(report.budget_override_auditability, 0.8)
            self.assertGreaterEqual(report.human_cycle_review_readiness, 0.8)
            self.assertGreaterEqual(report.cycle_diff_human_quality, 0.8)
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
