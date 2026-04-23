import json
import shutil
import tempfile
import time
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


class TestPhase18BStudyModePolish(unittest.TestCase):
    def _build_root(self) -> Path:
        root = Path(tempfile.mkdtemp())
        (root / "data" / "fixtures").mkdir(parents=True, exist_ok=True)
        fixture_root = Path(__file__).resolve().parents[1] / "data" / "fixtures"
        for name in [
            "study_policy.json",
            "project_budgets.json",
            "study_query_sets.json",
            "study_decision_file_invalid_phase18a.json",
            "study_mode_phase18b.json",
            "competition_weights_phase18b.json",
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
                "queue_token": "study_review_phase18b_fixture",
                "cycle_id": "cycle_phase18b_fixture",
                "items": [
                    {
                        "review_id": "review_phase18b_claim_1",
                        "item_type": "claim",
                        "claim_id": "claim_phase18b_1",
                        "source_id": "src_phase18b",
                        "source_kind": "file",
                        "project_name": "local-router",
                        "priority": "high",
                        "status": "suggested",
                    },
                    {
                        "review_id": "review_phase18b_claim_2",
                        "item_type": "claim",
                        "claim_id": "claim_phase18b_2",
                        "source_id": "src_phase18b",
                        "source_kind": "test",
                        "project_name": "local-router",
                        "priority": "normal",
                        "status": "suggested",
                    },
                ],
                "pending": 2,
            },
        )

    def _decision_file_missing_meta(self, root: Path) -> Path:
        decision_file = root / "data" / "fixtures" / "decision_file_phase18b_missing_meta.json"
        decision_file.write_text(
            json.dumps(
                {
                    "cycle_id": "cycle_phase18b_fixture",
                    "queue_tokens": ["study_review_phase18b_fixture"],
                    "items": [
                        {"review_id": "review_phase18b_claim_1", "decision": "approved"},
                        {"review_id": "review_phase18b_claim_2", "decision": "rejected"},
                    ],
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        return decision_file

    def test_patch_preview_export_and_batch_patch_status(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            self._seed_queue(session)
            decision_file = self._decision_file_missing_meta(root)

            preview = session.study_engine.export_decision_patch_preview(
                decision_file,
                cycle_id="cycle_phase18b_fixture",
                reviewer="phase18b-reviewer",
                dry_run=True,
            )
            self.assertFalse(preview["applied"])
            self.assertTrue(preview["revalidation"]["valid"])
            self.assertGreaterEqual(preview["items_corrected"], 2)
            self.assertNotEqual(str(decision_file), preview["preview_path"])

            written = session.study_engine.export_decision_patch_preview(
                decision_file,
                cycle_id="cycle_phase18b_fixture",
                reviewer="phase18b-reviewer",
                dry_run=False,
            )
            self.assertTrue(Path(written["preview_path"]).exists())

            batch = session.study_engine.apply_suggested_decision_patches(
                decision_file,
                cycle_id="cycle_phase18b_fixture",
                reviewer="phase18b-reviewer",
                dry_run=True,
            )
            self.assertTrue(batch["valid_after_patch"])
            self.assertEqual(batch["items_still_invalid"], 0)
            self.assertEqual(batch["apply_result"]["planned"], 2)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_batch_patch_reports_remaining_errors_for_hard_file(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            self._seed_queue(session)
            invalid_file = root / "data" / "fixtures" / "study_decision_file_invalid_phase18a.json"
            result = session.study_engine.apply_suggested_decision_patches(
                invalid_file,
                cycle_id="cycle_phase18b_fixture",
                reviewer="phase18b-reviewer",
                dry_run=True,
            )
            self.assertGreater(result["items_corrected"], 0)
            self.assertIn("remaining_errors_by_item", result)
            self.assertIn("items_still_invalid", result)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_markdown_dashboard_and_ledger_retention_preview(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            now = time.time()
            for index in range(3):
                _append_jsonl(
                    root / "data" / "runtime" / "study_decision_patch_preview_index.jsonl",
                    {
                        "event_type": "study_decision_patch_preview",
                        "cycle_id": "cycle_phase18b_dashboard",
                        "project_name": "local-router",
                        "timestamp": now - index,
                        "patch_preview": {"path": f"preview_{index}.json"},
                    },
                )
            dashboard = session.study_engine.governance_dashboard(
                cycle_id="cycle_phase18b_dashboard",
                project="local-router",
                markdown=True,
                dry_run=True,
            )
            self.assertIn("Study Mode Governance Dashboard", dashboard["markdown"])
            self.assertIn("Patch Activity", dashboard["markdown"])

            retention = session.study_engine.cleanup_operational_ledgers(
                ledgers=["patch_previews"],
                retain=1,
                dry_run=True,
            )
            self.assertEqual(retention["planned_removed"], 2)
            inspected = session.study_engine.inspect(
                include_markdown_dashboard=True,
                include_retention_preview=True,
                cycle_id="cycle_phase18b_dashboard",
                project="local-router",
                retention_retain=1,
            )
            self.assertIn("markdown_dashboard", inspected)
            self.assertIn("ledger_retention_preview", inspected)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_canonical_windows_and_explicit_sampling_quotas(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            query_sets = session.study_engine.load_query_sets(
                project="local-router",
                purpose="cycle_audit",
                profile="router_study_mode",
                domain="systems",
                team="core-study",
                environment="local",
                canonical_window="release_window",
                quotas={"max_per_environment": 1, "max_per_window": 3},
            )
            self.assertIn(query_sets["phase"], {"phase18b", "phase19b"})
            self.assertEqual(query_sets["canonical_window_resolution"]["source"], "project")
            self.assertLessEqual(query_sets["quota_audit_18b"]["counters"]["environment"].get("local", 0), 1)

            result = session.study_engine.retrieval_impact_audit(
                memory_store=session.memory_store,
                project="local-router",
                query_set=True,
                query_purpose="cycle_audit",
                query_profile="router_study_mode",
                domain="systems",
                team="core-study",
                environment="local",
                canonical_window="last_7d",
                query_quotas={"max_per_environment": 2, "max_per_window": 4},
                dry_run=True,
            )
            self.assertIn(result["phase"], {"phase18b", "phase19b"})
            self.assertEqual(result["canonical_window_resolution"]["selected"], "last_7d")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_configurable_competition_weights_affect_real_retrieval(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            weights = session.study_engine.competition_weights()
            self.assertIn("source_kind", weights["weights"])
            session.study_engine.cycle_transition("cycle_phase18b_closed", "open", reason="start", reviewer="phase18b", dry_run=False)
            session.study_engine.cycle_transition("cycle_phase18b_closed", "closed", reason="closed", reviewer="phase18b", dry_run=False)
            closed = session.memory_store.store(
                "Router fallback relies on closed trusted governance evidence for study mode routing.",
                memory_type="study_claim",
                source_ref="study:src18b:file:docs:closed.md#claim=closed",
                gravity_score=0.72,
                confidence=0.84,
            )
            closed.semantic_tags.extend([
                "study:approved",
                "study:project:local-router",
                "study:cycle:cycle_phase18b_closed",
                "study:trust:high",
                "study:governance_maturity:closed",
                "study:source_kind:test",
            ])
            session.memory_store.update(closed)
            ungoverned = session.memory_store.store(
                "Router fallback has ungoverned low trust operational evidence with a high semantic score.",
                memory_type="study_claim",
                source_ref="study:src18b:file:docs:ungoverned.md#claim=ungoverned",
                gravity_score=0.95,
                confidence=0.72,
            )
            ungoverned.semantic_tags.extend(["study:approved", "study:project:local-router", "study:trust:low", "study:provenance:unknown"])
            session.memory_store.update(ungoverned)
            result = run_request(session, "How should router fallback use governance evidence?", allow_learning=False, persist=False)
            self.assertGreaterEqual(result.report.configurable_competition_weight_quality, 0.5)
            self.assertGreaterEqual(result.report.provenance_trust_competition_discipline, 0.5)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_prism_phase18b_metrics(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            memory = session.memory_store.store(
                "Phase18b Study Mode exports patch previews, batch patch reports, Markdown dashboards, canonical windows, retention previews, and configurable competition weights.",
                memory_type="study_claim",
                source_ref="study:src18b:file:docs:phase18b.md#claim=phase18b",
                gravity_score=0.76,
                confidence=0.86,
            )
            memory.semantic_tags.extend(["study:approved", "study:project:local-router", "study:cycle_state:closed", "study:trust:high"])
            session.memory_store.update(memory)
            claim = LatticeClaim(
                "definition",
                "Phase18b Study Mode uses patch previews, batch patch apply reports, markdown dashboards, canonical windows, retention previews, and competition weights.",
                "definition",
                [memory.memory_id],
                0.82,
                claim_id="claim18b",
                source_id="src18b",
                source_kind="file",
                source_subkind="docs",
                path_ref="docs/phase18b.md",
                provenance={
                    "patch_preview": {"path": "preview.json", "applied": False},
                    "batch_patch_status": {"planned": 2, "remaining_invalid_items": []},
                    "markdown_dashboard": "## Study Mode Governance Dashboard",
                    "canonical_window_resolution": {"selected": "last_7d", "seconds": 604800},
                    "ledger_retention_preview": {"planned_removed": 2, "applied": 0},
                    "competition_weights": {"cycle_state": {"closed": 0.018}},
                },
            )
            context = EvidenceContext(
                status="conflict",
                confidence=0.62,
                signals=[EvidenceSignal(memory.memory_id, "central", 0.8, 0.8, 0.7, 0.8)],
                contradiction=ContradictionInfo(has_conflict=True, conflicts=["study_cycle_provenance_trust_competition"]),
                support_snapshot=SupportSnapshot(primary_evidence=[memory.memory_id]),
            )
            report = evaluate_response(
                "What is Study Mode phase18b?",
                "Study Mode phase18b is cautious and auditable: patch previews, batch patch status, markdown dashboards, canonical windows, retention previews, and configurable competition weights keep governed evidence reviewable.",
                CognitivePlan("memory_augmented", 2, "semantic", "basic", "augmented", 100, 100, False),
                [memory],
                [],
                evidence_context=context,
                native_claims=[claim],
            )
            self.assertGreaterEqual(report.patch_preview_operability, 0.8)
            self.assertGreaterEqual(report.batch_patch_governance_quality, 0.8)
            self.assertGreaterEqual(report.markdown_dashboard_quality, 0.8)
            self.assertGreaterEqual(report.canonical_window_sampling_quality, 0.8)
            self.assertGreaterEqual(report.ledger_retention_hygiene, 0.8)
            self.assertGreaterEqual(report.configurable_competition_weight_quality, 0.8)
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
