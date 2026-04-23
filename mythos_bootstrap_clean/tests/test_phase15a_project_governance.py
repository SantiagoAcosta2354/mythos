
import json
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


class TestPhase15AProjectGovernance(unittest.TestCase):
    def _build_root(self) -> Path:
        root = Path(tempfile.mkdtemp())
        (root / "data" / "fixtures").mkdir(parents=True, exist_ok=True)
        fixture_root = Path(__file__).resolve().parents[1] / "data" / "fixtures"
        for name in [
            "study_policy.json",
            "project_budgets.json",
            "local_repo_allowlist.json",
            "local_repo_manifest.json",
            "study_review_decisions_phase14b.json",
        ]:
            _copy_fixture_tree(fixture_root / name, root / "data" / "fixtures" / name)
        _copy_fixture_tree(fixture_root / "local_repo_sample", root / "data" / "fixtures" / "local_repo_sample")
        _copy_fixture_tree(fixture_root / "local_repo_sample_extra", root / "data" / "fixtures" / "local_repo_sample_extra")
        return root

    def test_intake_adds_cycle_and_budget_summary(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            result = session.study_engine.intake(
                repo_manifest=root / "data" / "fixtures" / "local_repo_manifest.json",
                allowlist_file=root / "data" / "fixtures" / "local_repo_allowlist.json",
                dry_run=True,
                review_queue=True,
                cycle_id="cycle_test_001",
            )
            self.assertEqual(result["cycle"]["cycle_id"], "cycle_test_001")
            self.assertIn("budget_summary", result)
            self.assertIn("local-router", result["budget_summary"]["projects"])
            self.assertLessEqual(
                result["budget_summary"]["projects"]["local-router"]["usage"]["claims"],
                result["budget_summary"]["projects"]["local-router"]["budget"]["max_claims_per_cycle"],
            )
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_budget_enforcement_limits_ingestion(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            intake = session.study_engine.intake(
                repo_manifest=root / "data" / "fixtures" / "local_repo_manifest.json",
                allowlist_file=root / "data" / "fixtures" / "local_repo_allowlist.json",
                dry_run=False,
                review_queue=True,
                cycle_id="cycle_ingest_budget",
            )
            token = intake["review_queue"]["queue_token"]
            session.study_engine.decide_review_queue(queue_token=token, approve_all=True, dry_run=False)
            ingested = session.study_engine.ingest_approved_claims(session.memory_store, queue_token=token, dry_run=False)
            by_project = ingested["project_usage"]
            self.assertLessEqual(by_project.get("local-router", 0), 1)
            self.assertLessEqual(by_project.get("local-router-extra", 0), 1)
            self.assertTrue(ingested["cycle_id"].startswith("study_cycle_"))
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_project_inspect_and_cycles_exist(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            intake = session.study_engine.intake(
                repo_manifest=root / "data" / "fixtures" / "local_repo_manifest.json",
                allowlist_file=root / "data" / "fixtures" / "local_repo_allowlist.json",
                dry_run=False,
                review_queue=True,
                cycle_id="cycle_project_inspect",
            )
            payload = session.study_engine.inspect(
                include_cycles=True,
                include_sources=True,
                project="local-router",
                memory_store=session.memory_store,
            )
            self.assertIn("cycles", payload)
            self.assertIn("project_summary", payload)
            self.assertEqual(payload["project_summary"]["project_name"], "local-router")
            self.assertEqual(payload["project_summary"]["last_cycle_id"], "cycle_project_inspect")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_retrieval_impact_and_risk_preview(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            intake = session.study_engine.intake(
                repo_manifest=root / "data" / "fixtures" / "local_repo_manifest.json",
                allowlist_file=root / "data" / "fixtures" / "local_repo_allowlist.json",
                dry_run=False,
                review_queue=True,
            )
            token = intake["review_queue"]["queue_token"]
            session.study_engine.decide_review_queue(queue_token=token, approve_all=True, dry_run=False)
            session.study_engine.ingest_approved_claims(session.memory_store, queue_token=token, dry_run=False)
            audit = session.study_engine.inspect(
                include_retrieval_impact=True,
                include_memories=True,
                project="local-router",
                memory_store=session.memory_store,
            )
            self.assertIn("retrieval_impact", audit)
            self.assertGreaterEqual(audit["summary"]["active"], 1)
            tombstone = session.study_engine.tombstone_study_memory(
                session.memory_store,
                project="local-router",
                dry_run=True,
            )
            self.assertIn("risk_preview", tombstone)
            self.assertGreaterEqual(tombstone["risk_preview"]["memories_affected"], 1)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_cycle_report_exports(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            intake = session.study_engine.intake(
                repo_manifest=root / "data" / "fixtures" / "local_repo_manifest.json",
                allowlist_file=root / "data" / "fixtures" / "local_repo_allowlist.json",
                dry_run=False,
                review_queue=True,
                cycle_id="cycle_report_demo",
            )
            report = session.study_engine.export_cycle_report("cycle_report_demo", dry_run=True)
            self.assertIn("# MYTHOS Study Cycle Report", report["report"])
            self.assertIn("cycle_report_demo", report["report"])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_snapshot_and_cycle_diff_include_project_context(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            first = session.study_engine.intake(
                repo_manifest=root / "data" / "fixtures" / "local_repo_manifest.json",
                allowlist_file=root / "data" / "fixtures" / "local_repo_allowlist.json",
                dry_run=False,
                review_queue=True,
                cycle_id="cycle_diff_a",
            )
            first_snapshot = session.study_engine.export_snapshot(
                queue_token=first["review_queue"]["queue_token"],
                cycle_id="cycle_diff_a",
                dry_run=False,
            )
            second = session.study_engine.intake(
                repo_manifest=root / "data" / "fixtures" / "local_repo_manifest.json",
                allowlist_file=root / "data" / "fixtures" / "local_repo_allowlist.json",
                dry_run=False,
                review_queue=True,
                cycle_id="cycle_diff_b",
            )
            second_snapshot = session.study_engine.export_snapshot(
                queue_token=second["review_queue"]["queue_token"],
                cycle_id="cycle_diff_b",
                dry_run=False,
            )
            snapshot_diff = session.study_engine.compare_snapshots(
                first_snapshot["index"]["snapshot_id"],
                second_snapshot["index"]["snapshot_id"],
            )
            cycle_diff = session.study_engine.compare_cycles("cycle_diff_a", "cycle_diff_b")
            self.assertTrue(snapshot_diff["auditability"]["has_cycle_context"])
            self.assertTrue(cycle_diff["found"])
            self.assertIn("event_count_delta", cycle_diff["diff"])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_prism_phase15a_metrics(self) -> None:
        memory = type("M", (), {})
        # Use a real session memory item for tags/source_ref support
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            item = session.memory_store.store(
                "Curated study memory remains governed by project budgets and cycle ids.",
                memory_type="study_claim",
                source_ref="study:src_local:file:config:config/router.json#claim=claim_cycle",
                gravity_score=0.7,
                confidence=0.8,
            )
            item.semantic_tags.extend([
                "study:approved",
                "study:project:local-router",
                "study:claim:claim_cycle",
                "study:source_kind:file",
                "study:source_subkind:config",
            ])
            session.memory_store.update(item)
            claim = LatticeClaim(
                "definition",
                "Curated study memory remains governed by project budgets and cycle ids.",
                "definition",
                [item.memory_id],
                0.8,
                claim_id="claim_cycle_1",
                source_id="src_local",
                source_kind="file",
                source_subkind="config",
                path_ref="config/router.json",
                provenance={
                    "cycle_id": "cycle_metric_demo",
                    "project_budget": {"project_name": "local-router"},
                    "risk_preview": {"risk_level": "medium"},
                    "license": "MIT",
                    "license_status": "known",
                    "local_repo_path": str(root / "data" / "fixtures" / "local_repo_sample"),
                },
            )
            ctx = EvidenceContext(
                status="strong",
                confidence=0.8,
                signals=[EvidenceSignal(item.memory_id, "central", 0.8, 0.8, 0.7, 0.8)],
                support_snapshot=SupportSnapshot(primary_evidence=[item.memory_id]),
            )
            report = evaluate_response(
                "How is study memory governed?",
                "Respuesta sintetizada desde memoria activa: Curated study memory remains governed by project budgets and cycle ids.",
                CognitivePlan("memory_augmented", 2, "semantic", "basic", "augmented", 100, 100, False),
                [item],
                [],
                evidence_context=ctx,
                native_claims=[claim],
            )
            self.assertGreaterEqual(report.project_budget_governance, 0.7)
            self.assertGreaterEqual(report.retrieval_impact_audit_quality, 0.7)
            self.assertGreaterEqual(report.governance_cycle_traceability, 0.7)
            self.assertGreaterEqual(report.license_budget_discipline, 0.7)
            self.assertGreaterEqual(report.prechange_risk_signal_quality, 0.7)
            self.assertGreaterEqual(report.project_diff_auditability, 0.7)
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
