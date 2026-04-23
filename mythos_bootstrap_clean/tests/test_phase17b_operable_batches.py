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


class TestPhase17BOperableBatches(unittest.TestCase):
    def _build_root(self) -> Path:
        root = Path(tempfile.mkdtemp())
        (root / "data" / "fixtures").mkdir(parents=True, exist_ok=True)
        fixture_root = Path(__file__).resolve().parents[1] / "data" / "fixtures"
        for name in [
            "study_policy.json",
            "project_budgets.json",
            "study_query_sets.json",
            "cycle_policy_phase17b.json",
            "study_decision_file_large_phase17b.json",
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
                "queue_token": "queue_phase17b_fixture",
                "cycle_id": "cycle_phase17b_fixture",
                "items": [
                    {
                        "review_id": f"claim_phase17b_{index:03d}",
                        "item_type": "claim",
                        "claim_id": f"claim_phase17b_{index:03d}",
                        "source_id": "src_phase17b",
                        "source_kind": "file",
                        "project_name": "local-router",
                        "priority": "high" if index in {1, 3, 4} else "normal",
                        "status": "suggested",
                    }
                    for index in range(1, 8)
                ],
                "pending": 7,
            },
        )

    def test_incremental_decision_validation_and_hints(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            self._seed_queue(session)
            decision_file = root / "data" / "fixtures" / "study_decision_file_large_phase17b.json"
            valid_subset = session.study_engine.validate_decision_file(
                decision_file,
                cycle_id="cycle_phase17b_fixture",
                block_size=2,
                block_index=1,
            )
            self.assertTrue(valid_subset["valid"])
            self.assertEqual(valid_subset["incremental"]["mode"], "incremental")
            self.assertEqual(valid_subset["item_count"], 2)

            invalid = session.study_engine.validate_decision_file(decision_file, cycle_id="cycle_phase17b_fixture")
            self.assertFalse(invalid["valid"])
            errors = {row["error"] for row in invalid["errors"]}
            self.assertIn("conflicting_decisions", errors)
            self.assertIn("unknown_review_id", errors)
            self.assertIn("missing_reject_comment", errors)
            self.assertIn("invalid_state", errors)
            hints = {row["error"]: row for row in invalid["correction_hints"]}
            self.assertIn("hint", hints["conflicting_decisions"])
            self.assertIn("allowed_states", hints["invalid_state"])

            apply_preview = session.study_engine.apply_decision_file(
                decision_file,
                cycle_id="cycle_phase17b_fixture",
                review_ids=["claim_phase17b_001", "claim_phase17b_002"],
                dry_run=True,
            )
            self.assertTrue(apply_preview["valid"])
            self.assertEqual(apply_preview["planned"], 2)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_query_profile_inheritance_and_balanced_sampling(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            query_sets = session.study_engine.load_query_sets(
                project="local-router",
                purpose="cycle_audit",
                profile="router_governance_full",
                domain="systems",
            )
            self.assertEqual(query_sets["profile"], "router_governance_full")
            self.assertTrue(query_sets["inheritance_audit"])
            self.assertGreaterEqual(query_sets["query_count"], 4)

            now = time.time()
            for index, project in enumerate(["local-router", "local-router-extra", "local-router", "local-router-extra"]):
                _append_jsonl(
                    root / "data" / "runtime" / "study_project_query_history.jsonl",
                    {
                        "event_type": "study_project_retrieval_query",
                        "run_id": f"query_history_phase17b_{index}",
                        "timestamp": now - (index * 86400 * 10),
                        "project_name": project,
                        "cycle_id": "cycle_phase17b_queries",
                        "query": f"sampled governance impact query {index}",
                        "action": "impact",
                        "action_type": "retrieval_impact",
                        "recorded_by": "phase17b",
                    },
                )
            result = session.study_engine.retrieval_impact_audit(
                memory_store=session.memory_store,
                query_set=True,
                query_purpose="retrieval_impact",
                query_profile="router_governance_full",
                domain="systems",
                sample_history=True,
                sample_limit=4,
                balance_history=True,
                balance_by=["project", "age"],
                history_max_per_bucket=1,
                dry_run=True,
            )
            self.assertTrue(result["balanced_sampling"]["balanced"])
            self.assertGreaterEqual(result["balanced_sampling"]["selected_count"], 2)
            self.assertTrue(result["query_set"]["inheritance_audit"])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_cleanup_confirmation_batch_and_post_apply_report(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            cycle_id = "cycle_phase17b_cleanup"
            for index in range(2):
                session.study_engine.apply_budget_override(
                    cycle_id=cycle_id,
                    project_name="local-router",
                    overrides={"max_claims_per_cycle": 2 + index},
                    reason=f"expired phase17b fixture {index}",
                    requester="phase17b",
                    ttl_hours=-4,
                    dry_run=False,
                )
            preview = session.study_engine.cleanup_budget_overrides(
                cycle_id=cycle_id,
                project_name="local-router",
                min_age_hours=1,
                max_items=1,
                dry_run=True,
            )
            self.assertEqual(preview["planned"], 1)
            self.assertEqual(preview["impact_preview"]["operational_risk_before"], "medium")

            batch = session.study_engine.cleanup_budget_overrides(
                cycle_id=cycle_id,
                project_name="local-router",
                min_age_hours=1,
                max_items=1,
                confirm_batch=True,
                reason="phase17b confirm cleanup",
                requester="phase17b",
                dry_run=False,
            )
            self.assertEqual(batch["mode"], "cleanup_batch_confirm")
            applied = session.study_engine.cleanup_budget_overrides(
                cleanup_batch_id=batch["batch_id"],
                confirm_token=batch["confirm_token"],
                requester="phase17b",
                dry_run=False,
            )
            self.assertEqual(applied["applied"], 1)
            self.assertIn("report_path", applied)
            history = session.study_engine.governance_history_window(kinds=["cleanup"], cycle_id=cycle_id, aggregate=True)
            self.assertEqual(history["aggregate"]["cleanup_count"], 1)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_refined_cycle_competition_with_high_score_ungoverned_memory(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            session.study_engine.cycle_transition("cycle_phase17b_closed", "open", reason="start", reviewer="phase17b", dry_run=False)
            session.study_engine.cycle_transition("cycle_phase17b_closed", "closed", reason="close", reviewer="phase17b", dry_run=False)
            closed = session.memory_store.store(
                "Router governance fallback uses closed cycle evidence for stable routing behavior.",
                memory_type="study_claim",
                source_ref="study:src17b:file:docs:closed.md#claim=claim_closed",
                gravity_score=0.74,
                confidence=0.84,
            )
            closed.semantic_tags.extend(["study:approved", "study:project:local-router", "study:cycle:cycle_phase17b_closed"])
            session.memory_store.update(closed)
            ungoverned = session.memory_store.store(
                "Router governance fallback has a high score ungoverned study memory that should be compared cautiously.",
                memory_type="study_claim",
                source_ref="study:src17b:file:docs:ungoverned.md#claim=claim_ungoverned",
                gravity_score=0.92,
                confidence=0.90,
            )
            ungoverned.semantic_tags.extend(["study:approved", "study:project:local-router"])
            session.memory_store.update(ungoverned)

            result = run_request(session, "How does router governance fallback behave?", allow_learning=False, persist=False)
            self.assertGreaterEqual(result.report.cycle_evidence_competition_discipline, 0.5)
            self.assertGreaterEqual(result.report.cycle_governance_response_alignment, 0.5)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_compact_grouped_diff_and_aggregated_history(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            for cycle, decision, comment in [
                ("cycle_phase17b_left", "rejected", "old reviewer comment"),
                ("cycle_phase17b_right", "approved", "new reviewer comment"),
            ]:
                _append_jsonl(
                    session.study_engine.review_decisions_path,
                    {
                        "queue_token": f"queue_{cycle}",
                        "cycle_id": cycle,
                        "review_id": "claim_phase17b_001",
                        "decision": decision,
                        "comment": comment,
                        "reviewer": "phase17b-reviewer",
                        "priority": "high",
                        "project_name": "local-router",
                        "source_kind": "file",
                        "source_id": "src_phase17b",
                    },
                )
            diff = session.study_engine.compare_cycles(
                "cycle_phase17b_left",
                "cycle_phase17b_right",
                reviewer="phase17b-reviewer",
                priority="high",
                grouped=True,
                export_markdown=True,
                dry_run=True,
                compact_markdown=True,
            )
            markdown = diff["grouped_human_diff"]["markdown"]
            self.assertIn("Compact Grouped Claim/Source Diff", markdown)
            self.assertIn("old reviewer comment", markdown)
            self.assertIn("new reviewer comment", markdown)

            _append_jsonl(
                root / "data" / "runtime" / "study_query_set_runs.jsonl",
                {
                    "event_type": "study_query_set_run",
                    "run_id": "query_set_phase17b",
                    "timestamp": time.time(),
                    "project_name": "local-router",
                    "cycle_id": "cycle_phase17b_right",
                    "recorded_by": "phase17b-reviewer",
                },
            )
            window = session.study_engine.governance_history_window(
                kinds=["query_set_run"],
                cycle_id="cycle_phase17b_right",
                reviewer="phase17b-reviewer",
                aggregate=True,
            )
            self.assertEqual(window["aggregate"]["query_set_run_count"], 1)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_prism_phase17b_metrics(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            memory = session.memory_store.store(
                "Incremental validation, correction hints, inherited query profiles, balanced sampling, cleanup batches, and aggregated history make phase17b governance operable.",
                memory_type="study_claim",
                source_ref="study:src17b:file:docs:phase17b.md#claim=claim17b",
                gravity_score=0.76,
                confidence=0.84,
            )
            memory.semantic_tags.extend(["study:approved", "study:project:local-router", "study:cycle_state:closed"])
            session.memory_store.update(memory)
            claim = LatticeClaim(
                "definition",
                "Phase17b governance uses incremental validation, hints, inherited profiles, balanced sampling, cleanup batches, and aggregated history.",
                "definition",
                [memory.memory_id],
                0.82,
                claim_id="claim17b",
                source_id="src17b",
                source_kind="file",
                source_subkind="docs",
                path_ref="docs/phase17b.md",
                provenance={
                    "validation": {
                        "incremental": {"mode": "incremental"},
                        "correction_hints": [{"review_id": "claim_phase17b_999", "hint": "closest id"}],
                    },
                    "query_set": {
                        "inheritance_audit": [{"profile": "router_governance_full", "added": 2}],
                        "balanced_sampling": {"balanced": True, "selected_count": 2},
                    },
                    "cleanup_batch": {"planned": 1, "applied": 1},
                    "governance_history_window": {"aggregate": {"cleanup_count": 1, "query_set_run_count": 1}},
                },
            )
            context = EvidenceContext(
                status="strong",
                confidence=0.72,
                signals=[EvidenceSignal(memory.memory_id, "central", 0.8, 0.8, 0.7, 0.8)],
                contradiction=ContradictionInfo(has_conflict=False, conflicts=[]),
                support_snapshot=SupportSnapshot(primary_evidence=[memory.memory_id]),
            )
            report = evaluate_response(
                "What is phase17b governance?",
                "Phase17b governance is a cautious, governed workflow for incremental validation, correction hints, inherited query profiles, balanced sampling, cleanup batches, and aggregated history.",
                CognitivePlan("memory_augmented", 2, "semantic", "basic", "augmented", 100, 100, False),
                [memory],
                [],
                evidence_context=context,
                native_claims=[claim],
            )
            self.assertGreaterEqual(report.incremental_decision_validation_quality, 0.8)
            self.assertGreaterEqual(report.decision_correction_hint_quality, 0.8)
            self.assertGreaterEqual(report.query_profile_inheritance_quality, 0.8)
            self.assertGreaterEqual(report.balanced_history_sampling_quality, 0.8)
            self.assertGreaterEqual(report.cleanup_batch_operability, 0.8)
            self.assertGreaterEqual(report.aggregated_historical_inspection_quality, 0.8)
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
