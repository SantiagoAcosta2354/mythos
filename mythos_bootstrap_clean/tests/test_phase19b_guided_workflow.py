import json
import shutil
import tempfile
import time
import unittest
from pathlib import Path

from mythos_core.prism.evaluator import evaluate_response
from mythos_core.runtime.pipeline import run_request
from mythos_core.runtime.session import MythosSession
from mythos_core.shared.logging import clear_events, recent_events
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


class TestPhase19BGuidedWorkflow(unittest.TestCase):
    def _build_root(self) -> Path:
        root = Path(tempfile.mkdtemp())
        (root / "data" / "fixtures").mkdir(parents=True, exist_ok=True)
        fixture_root = Path(__file__).resolve().parents[1] / "data" / "fixtures"
        for name in [
            "study_policy.json",
            "project_budgets.json",
            "study_query_sets.json",
            "study_sources.json",
            "study_decision_file_invalid_phase18a.json",
            "study_mode_phase19a.json",
            "study_mode_phase19b.json",
            "release_manifest_local_router.json",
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
                "queue_token": "study_review_phase19b_fixture",
                "cycle_id": "cycle_phase19b_fixture",
                "items": [
                    {
                        "review_id": "review_phase19b_claim_1",
                        "item_type": "claim",
                        "claim_id": "claim_phase19b_1",
                        "source_id": "src_phase19b",
                        "source_kind": "file",
                        "project_name": "local-router",
                        "priority": "high",
                        "status": "suggested",
                    },
                    {
                        "review_id": "review_phase19b_claim_2",
                        "item_type": "claim",
                        "claim_id": "claim_phase19b_2",
                        "source_id": "src_phase19b",
                        "source_kind": "test",
                        "project_name": "local-router",
                        "priority": "normal",
                        "status": "suggested",
                    },
                ],
                "pending": 2,
            },
        )

    def test_guided_checkpoints_and_step_apply_audit(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            self._seed_queue(session)
            decision_file = root / "data" / "fixtures" / "study_decision_file_invalid_phase18a.json"
            preview = session.study_engine.guided_study_mode(
                cycle_id="cycle_phase19b_fixture",
                project="local-router",
                decision_file=decision_file,
                query_profile="router_guided_release",
                canonical_window="release_2026_04",
                domain="systems",
                team="core-study",
                environment="local",
                reviewer="phase19b-reviewer",
                dry_run=True,
            )
            self.assertGreaterEqual(preview["guided_checkpoint_summary"]["checkpoint_count"], 6)
            self.assertTrue(any(row["step"] == "query_audit" for row in preview["guided_checkpoints"]))
            self.assertTrue(preview["reviewable_batches"])

            applied = session.study_engine.guided_study_mode(
                cycle_id="cycle_phase19b_fixture",
                project="local-router",
                decision_file=decision_file,
                query_profile="router_guided_release",
                canonical_window="release_2026_04",
                domain="systems",
                team="core-study",
                environment="local",
                reviewer="phase19b-reviewer",
                checkpoint_step="query_audit",
                apply_step="query_audit",
                dry_run=False,
            )
            self.assertIn("query_audit", applied["applied_steps"])
            with (root / "data" / "runtime" / "study_mode_guided_checkpoints.jsonl").open(encoding="utf-8") as handle:
                rows = list(handle)
            self.assertEqual(len(rows), 1)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_period_dashboard_persistence_and_compaction_history(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            now = time.time()
            for index in range(3):
                _append_jsonl(
                    root / "data" / "runtime" / "study_period_dashboard_history.jsonl",
                    {
                        "event_type": "study_period_dashboard_persisted",
                        "cycle_id": "cycle_phase19b_dashboard",
                        "project": "local-router",
                        "timestamp": now - index,
                        "json_path": f"dashboard_{index}.json",
                    },
                )
            dashboard = session.study_engine.period_dashboard(
                period="week",
                cycle_id="cycle_phase19b_dashboard",
                project="local-router",
                dry_run=False,
                markdown=True,
                export_markdown=True,
            )
            self.assertTrue(Path(dashboard["persisted_dashboard"]["json_path"]).exists())
            self.assertTrue((root / "data" / "runtime" / "study_period_dashboard_history.jsonl").exists())
            compaction = session.study_engine.compact_operational_ledgers(
                ledgers=["period_dashboards"],
                retain=1,
                dry_run=False,
                requester="phase19b",
                reason="compact history",
            )
            self.assertIn("historical_compaction_snapshot", compaction)
            self.assertTrue((root / "data" / "runtime" / "study_ledger_compaction_history.jsonl").exists())
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_release_aware_sampling_resolution_from_manifest(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            loaded = session.study_engine.load_query_sets(
                project="local-router",
                purpose="cycle_audit",
                profile="router_guided_release",
                domain="systems",
                team="core-study",
                environment="local",
                canonical_window="release_2026_04",
            )
            resolution = loaded["release_sampling_resolution"]
            self.assertIn(resolution["source"], {"project_release_metadata", "manifest", "global_release_metadata"})
            self.assertEqual(resolution["detected_version"], "2026.04.0")

            audited = session.study_engine.retrieval_impact_audit(
                memory_store=session.memory_store,
                project="local-router",
                cycle_id="cycle_phase19b_release",
                query_set=True,
                query_purpose="cycle_audit",
                query_profile="router_guided_release",
                domain="systems",
                team="core-study",
                environment="local",
                canonical_window="release_2026_04",
                dry_run=True,
            )
            self.assertEqual(audited["release_sampling_resolution"]["detected_release_tag"], "v2026.04.0")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_retention_by_ledger_type_preview(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            now = time.time()
            for index in range(4):
                _append_jsonl(
                    root / "data" / "runtime" / "study_decision_patch_preview_index.jsonl",
                    {
                        "event_type": "study_decision_patch_preview",
                        "cycle_id": "cycle_phase19b_retention",
                        "project_name": "local-router",
                        "timestamp": now - index,
                        "preview_path": f"preview_{index}.json",
                    },
                )
            preview = session.study_engine.cleanup_operational_ledgers(
                ledgers=["patch_previews"],
                dry_run=True,
                requester="phase19b",
                reason="preview retention",
            )
            self.assertEqual(preview["results"][0]["effective_policy"]["retain"], 3)
            self.assertEqual(preview["planned_removed"], 1)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_retrieval_competition_audit_and_inspect_view(self) -> None:
        root = self._build_root()
        try:
            clear_events()
            session = MythosSession(root=root)
            session.study_engine.cycle_transition("cycle_phase19b_closed", "open", reason="start", reviewer="phase19b", dry_run=False)
            session.study_engine.cycle_transition("cycle_phase19b_closed", "closed", reason="close", reviewer="phase19b", dry_run=False)
            closed = session.memory_store.store(
                "Router fallback uses governed release evidence for stable routing decisions.",
                memory_type="study_claim",
                source_ref="study:src19b:file:docs:closed.md#claim=closed",
                gravity_score=0.72,
                confidence=0.84,
            )
            closed.semantic_tags.extend([
                "study:approved",
                "study:project:local-router",
                "study:cycle:cycle_phase19b_closed",
                "study:trust:high",
                "study:source_kind:test",
                "study:governance_maturity:closed",
            ])
            session.memory_store.update(closed)
            ungoverned = session.memory_store.store(
                "Router fallback has ungoverned operational evidence with a higher raw semantic score.",
                memory_type="study_claim",
                source_ref="study:src19b:file:docs:ungoverned.md#claim=ungoverned",
                gravity_score=0.79,
                confidence=0.72,
            )
            ungoverned.semantic_tags.extend([
                "study:approved",
                "study:project:local-router",
                "study:trust:low",
                "study:source_kind:example",
            ])
            session.memory_store.update(ungoverned)
            run_request(session, "router fallback stable routing evidence", allow_learning=False, budget_hint="balanced")
            rift = recent_events("rift")[-1].details
            self.assertTrue(rift["competition_audit"])
            inspected = session.study_engine.inspect(include_competition_audit=True, cycle_id="cycle_phase19b_closed")
            self.assertTrue(inspected["retrieval_competition_audit"])
        finally:
            shutil.rmtree(root, ignore_errors=True)
            clear_events()

    def test_prism_phase19b_metrics(self) -> None:
        temp_root = Path(tempfile.mkdtemp())
        try:
            session = MythosSession(root=temp_root)
            plan = CognitivePlan(
                route="study_mode_guided",
                depth=3,
                memory_mode="semantic+episodic",
                habit_mode="match",
                lattice_mode="augmented",
                budget_tokens=1200,
                budget_cpu_ms=250,
                should_learn=False,
                novelty_score=0.52,
            )
            session_mem = session.memory_store.store(
                "Closed governed study evidence about router release fallback.",
                memory_type="study_claim",
                source_ref="study:src19b:file:docs:closed.md",
                gravity_score=0.74,
                confidence=0.85,
            )
            memories = [session_mem]
            session_mem.semantic_tags.extend(["study:approved", "study:cycle:cycle_phase19b_closed", "study:cycle_state:closed", "study:trust:high", "study:project:local-router"])
            session.memory_store.update(session_mem)
            evidence_context = EvidenceContext(
                status="strong",
                confidence=0.86,
                out_of_base_suspicion=0.1,
                signals=[EvidenceSignal(memory_id=session_mem.memory_id, role="central", raw_score=0.8, score=0.8, coverage=0.8, target_coverage=0.8)],
                contradiction=ContradictionInfo(
                    has_conflict=False,
                    conflict_strength=0.0,
                    conflicts=[
                        "study_cycle_competing_governance",
                        "study_cycle_provenance_trust_competition",
                    ],
                ),
                support_snapshot=SupportSnapshot(primary_evidence=[session_mem.memory_id]),
            )
            native_claims = [
                LatticeClaim(
                    claim_type="mechanism_claim",
                    text="Closed governed evidence wins with release provenance and guided checkpoints.",
                    provenance={
                        "cycle_id": "cycle_phase19b_fixture",
                        "guided_checkpoints": [{"step": "query_audit"}],
                        "persisted_dashboard": {"path": "dashboard.md"},
                        "compaction_snapshot_history": [{"ledger": "dashboards"}],
                        "release_sampling_resolution": {"source": "manifest", "version": "2026.04.0"},
                        "competition_audit": [{"winner_memory_id": session_mem.memory_id, "loser_memory_id": "mem_other"}],
                        "guided_run": {"steps": [{"step": "intake"}, {"step": "query_audit"}]},
                        "reviewable_batches": [{"kind": "query_audit"}],
                    },
                )
            ]
            report = evaluate_response(
                "why did the closed governed evidence win",
                "Explicación breve: la evidencia gobernada cerrada gana con cautela y procedencia.",
                plan,
                memories,
                [],
                evidence_context=evidence_context,
                native_claims=native_claims,
            )
            self.assertGreaterEqual(report.guided_checkpoint_governance, 0.7)
            self.assertGreaterEqual(report.persisted_dashboard_auditability, 0.7)
            self.assertGreaterEqual(report.historical_compaction_snapshot_quality, 0.7)
            self.assertGreaterEqual(report.release_aware_sampling_quality, 0.7)
            self.assertGreaterEqual(report.retrieval_competition_audit_quality, 0.7)
            self.assertGreaterEqual(report.staged_study_flow_operability, 0.7)
        finally:
            shutil.rmtree(temp_root, ignore_errors=True)
