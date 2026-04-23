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


class TestPhase18AStudyMode(unittest.TestCase):
    def _build_root(self) -> Path:
        root = Path(tempfile.mkdtemp())
        (root / "data" / "fixtures").mkdir(parents=True, exist_ok=True)
        fixture_root = Path(__file__).resolve().parents[1] / "data" / "fixtures"
        for name in [
            "study_policy.json",
            "project_budgets.json",
            "study_query_sets.json",
            "cycle_policy_phase18a.json",
            "study_decision_file_invalid_phase18a.json",
            "cleanup_batches_phase18a.json",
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
                "queue_token": "study_review_phase18a_fixture",
                "cycle_id": "cycle_phase18a_fixture",
                "items": [
                    {
                        "review_id": "review_phase18a_claim_1",
                        "item_type": "claim",
                        "claim_id": "claim_phase18a_1",
                        "source_id": "src_phase18a",
                        "source_kind": "file",
                        "project_name": "local-router",
                        "priority": "high",
                        "status": "suggested",
                    },
                    {
                        "review_id": "review_phase18a_claim_2",
                        "item_type": "claim",
                        "claim_id": "claim_phase18a_2",
                        "source_id": "src_phase18a",
                        "source_kind": "file",
                        "project_name": "local-router",
                        "priority": "normal",
                        "status": "suggested",
                    },
                ],
                "pending": 2,
            },
        )

    def test_suggested_patches_and_revalidation_preview(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            self._seed_queue(session)
            invalid_file = root / "data" / "fixtures" / "study_decision_file_invalid_phase18a.json"
            suggestion = session.study_engine.suggest_decision_file_patches(
                invalid_file,
                cycle_id="cycle_phase18a_fixture",
                revalidate=True,
                dry_run=True,
            )
            self.assertGreaterEqual(suggestion["patch_count"], 3)
            actions = {row["suggested_action"] for row in suggestion["suggested_patches"]}
            self.assertIn("replace_review_id", actions)
            self.assertIn("add_reviewer", actions)
            self.assertTrue(all("suggested_fix" in row for row in suggestion["suggested_patches"]))

            simple_file = root / "data" / "fixtures" / "study_decision_file_missing_meta_phase18a.json"
            simple_file.write_text(
                json.dumps(
                    {
                        "cycle_id": "cycle_phase18a_fixture",
                        "queue_tokens": ["study_review_phase18a_fixture"],
                        "items": [{"review_id": "review_phase18a_claim_2", "decision": "rejected"}],
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            fixed_preview = session.study_engine.suggest_decision_file_patches(
                simple_file,
                cycle_id="cycle_phase18a_fixture",
                revalidate=True,
                dry_run=True,
            )
            self.assertTrue(fixed_preview["revalidation"]["valid"])
            validation = session.study_engine.validate_decision_file(simple_file, cycle_id="cycle_phase18a_fixture")
            self.assertIn("suggested_patches", validation)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_query_profile_hierarchy_and_quotas(self) -> None:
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
                quotas={"max_per_team": 1},
            )
            self.assertTrue(str(query_sets["phase"]).startswith("phase"))
            self.assertIn("team", query_sets["hierarchy_levels"])
            self.assertEqual(query_sets["query_profile_resolution"]["profile"], "router_study_mode")
            self.assertLessEqual(query_sets["quota_audit"]["counters"]["team"].get("core-study", 0), 1)

            result = session.study_engine.retrieval_impact_audit(
                memory_store=session.memory_store,
                project="local-router",
                query_set=True,
                query_purpose="cycle_audit",
                query_profile="router_study_mode",
                domain="systems",
                team="core-study",
                environment="local",
                query_quotas={"max_per_team": 1},
                dry_run=True,
            )
            self.assertTrue(str(result["phase"]).startswith("phase"))
            self.assertIn("quota_audit", result)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_cleanup_batch_expiry_lifecycle_and_dashboard(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            batch_path = root / "data" / "runtime" / "study_override_cleanup_batches.jsonl"
            _append_jsonl(
                batch_path,
                {
                    "event_type": "study_override_cleanup_batch",
                    "phase": "phase18a",
                    "batch_id": "cleanup_batch_phase18a_old",
                    "confirm_token": "confirm18a",
                    "timestamp": time.time() - 7200,
                    "status": "confirmed",
                    "targets": [
                        {
                            "override_id": "override_phase18a_old",
                            "cycle_id": "cycle_phase18a_cleanup",
                            "project_name": "local-router",
                            "expires_at": time.time() - 7200,
                        }
                    ],
                    "planned": 1,
                },
            )
            preview = session.study_engine.cleanup_budget_overrides(
                cycle_id="cycle_phase18a_cleanup",
                project_name="local-router",
                expire_batches=True,
                cleanup_batch_age_hours=1,
                dry_run=True,
            )
            self.assertEqual(preview["planned"], 1)
            applied = session.study_engine.cleanup_budget_overrides(
                cycle_id="cycle_phase18a_cleanup",
                project_name="local-router",
                expire_batches=True,
                clean_expired_batches=True,
                cleanup_batch_age_hours=1,
                requester="phase18a",
                dry_run=False,
            )
            self.assertEqual(applied["applied"], 1)
            inspected = session.study_engine.inspect(
                include_cleanup_batch_lifecycle=True,
                include_governance_dashboard=True,
                cycle_id="cycle_phase18a_cleanup",
                project="local-router",
                cleanup_batch_age_hours=1,
            )
            self.assertIn("cleanup_batch_lifecycle", inspected)
            self.assertIn("governance_dashboard", inspected)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_study_mode_grouped_diff_is_compact(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            for cycle, decision, comment in [
                ("cycle_phase18a_left", "rejected", "old compact comment"),
                ("cycle_phase18a_right", "approved", "new compact comment"),
            ]:
                _append_jsonl(
                    session.study_engine.review_decisions_path,
                    {
                        "queue_token": f"queue_{cycle}",
                        "cycle_id": cycle,
                        "review_id": "review_phase18a_claim_1",
                        "decision": decision,
                        "comment": comment,
                        "reviewer": "phase18a-reviewer",
                        "priority": "high",
                        "project_name": "local-router",
                        "source_kind": "file",
                        "source_id": "src_phase18a",
                    },
                )
            diff = session.study_engine.compare_cycles(
                "cycle_phase18a_left",
                "cycle_phase18a_right",
                reviewer="phase18a-reviewer",
                priority="high",
                grouped=True,
                export_markdown=True,
                dry_run=True,
            )
            markdown = diff["grouped_human_diff"]["study_mode_markdown"]
            self.assertIn("Study Mode Grouped Diff", markdown)
            self.assertIn("| Group | Key | Count |", markdown)
            self.assertIn("phase18a-reviewer", markdown)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_provenance_trust_competition_marks_response_cautious(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            session.study_engine.cycle_transition("cycle_phase18a_closed", "open", reason="start", reviewer="phase18a", dry_run=False)
            session.study_engine.cycle_transition("cycle_phase18a_closed", "closed", reason="close", reviewer="phase18a", dry_run=False)
            closed = session.memory_store.store(
                "Router fallback uses trusted closed-cycle evidence for governed routing decisions.",
                memory_type="study_claim",
                source_ref="study:src18a:file:docs:closed.md#claim=closed",
                gravity_score=0.76,
                confidence=0.88,
            )
            closed.semantic_tags.extend(["study:approved", "study:project:local-router", "study:cycle:cycle_phase18a_closed", "study:trust:high", "study:governance_maturity:closed", "study:source_kind:doc"])
            session.memory_store.update(closed)
            ungoverned = session.memory_store.store(
                "Router fallback has ungoverned low trust evidence with a high score and unknown provenance.",
                memory_type="study_claim",
                source_ref="study:src18a:file:docs:ungoverned.md#claim=ungoverned",
                gravity_score=0.94,
                confidence=0.72,
            )
            ungoverned.semantic_tags.extend(["study:approved", "study:project:local-router", "study:trust:low", "study:provenance:unknown"])
            session.memory_store.update(ungoverned)
            result = run_request(session, "How does router fallback use governed evidence?", allow_learning=False, persist=False)
            self.assertGreaterEqual(result.report.provenance_trust_competition_discipline, 0.5)
            self.assertGreaterEqual(result.report.cycle_evidence_competition_discipline, 0.5)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_prism_phase18a_metrics(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            memory = session.memory_store.store(
                "Study Mode supports suggested patches, patch roundtrips, hierarchical query profiles, cleanup batch lifecycle, provenance trust competition, and dashboards.",
                memory_type="study_claim",
                source_ref="study:src18a:file:docs:phase18a.md#claim=phase18a",
                gravity_score=0.76,
                confidence=0.86,
            )
            memory.semantic_tags.extend(["study:approved", "study:project:local-router", "study:cycle_state:closed", "study:trust:high"])
            session.memory_store.update(memory)
            claim = LatticeClaim(
                "definition",
                "Phase18a Study Mode uses suggested patches, patch-aware roundtrips, query profile hierarchy, cleanup lifecycle, provenance trust competition, and dashboards.",
                "definition",
                [memory.memory_id],
                0.82,
                claim_id="claim18a",
                source_id="src18a",
                source_kind="file",
                source_subkind="docs",
                path_ref="docs/phase18a.md",
                provenance={
                    "suggested_patches": [{"review_id": "r1", "suggested_fix": {"reviewers": {"r1": "TODO"}}}],
                    "patch_roundtrip": {"flow": ["export", "validate", "suggest_patch", "revalidate", "apply"]},
                    "query_profile_resolution": {"hierarchy_levels": ["global", "domain", "project", "team", "environment"]},
                    "hierarchy_audit": [{"level": "team", "added": 1}],
                    "quota_audit": {"quotas": {"max_per_team": 1}},
                    "cleanup_batch_lifecycle": [{"batch_id": "b1", "lifecycle_status": "expired"}],
                    "governance_dashboard": {"top_projects_active": [{"key": "local-router", "count": 2}]},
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
                "What is Study Mode phase18a?",
                "Study Mode phase18a is cautious: provenance and trust hints support governed evidence while dashboards and patch roundtrips keep review auditable.",
                CognitivePlan("memory_augmented", 2, "semantic", "basic", "augmented", 100, 100, False),
                [memory],
                [],
                evidence_context=context,
                native_claims=[claim],
            )
            self.assertGreaterEqual(report.suggested_patch_quality, 0.8)
            self.assertGreaterEqual(report.patch_roundtrip_governance, 0.8)
            self.assertGreaterEqual(report.query_profile_hierarchy_quality, 0.8)
            self.assertGreaterEqual(report.pending_cleanup_batch_hygiene, 0.8)
            self.assertGreaterEqual(report.provenance_trust_competition_discipline, 0.8)
            self.assertGreaterEqual(report.governance_dashboard_quality, 0.8)
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
