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


class TestPhase19AGuidedStudyMode(unittest.TestCase):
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
                "queue_token": "study_review_phase19a_fixture",
                "cycle_id": "cycle_phase19a_fixture",
                "items": [
                    {
                        "review_id": "review_phase19a_claim_1",
                        "item_type": "claim",
                        "claim_id": "claim_phase19a_1",
                        "source_id": "src_phase19a",
                        "source_kind": "file",
                        "project_name": "local-router",
                        "priority": "high",
                        "status": "suggested",
                    },
                    {
                        "review_id": "review_phase19a_claim_2",
                        "item_type": "claim",
                        "claim_id": "claim_phase19a_2",
                        "source_id": "src_phase19a",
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
        decision_file = root / "data" / "fixtures" / "decision_file_phase19a_missing_meta.json"
        decision_file.write_text(
            json.dumps(
                {
                    "cycle_id": "cycle_phase19a_fixture",
                    "queue_tokens": ["study_review_phase19a_fixture"],
                    "items": [
                        {"review_id": "review_phase19a_claim_1", "decision": "approved"},
                        {"review_id": "review_phase19a_claim_2", "decision": "rejected"},
                    ],
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        return decision_file

    def test_promote_patch_preview_to_official_decision_file(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            self._seed_queue(session)
            decision_file = self._decision_file_missing_meta(root)
            preview = session.study_engine.export_decision_patch_preview(
                decision_file,
                cycle_id="cycle_phase19a_fixture",
                reviewer="phase19a-reviewer",
                dry_run=False,
            )
            preview_path = Path(str(preview["preview_path"]))
            dry = session.study_engine.promote_patch_preview(
                preview_path,
                cycle_id="cycle_phase19a_fixture",
                reviewer="phase19a-reviewer",
                reason="reviewed preview",
                dry_run=True,
            )
            self.assertTrue(dry["valid"])
            self.assertFalse(Path(str(dry["decision_file_path"])).exists())
            promoted = session.study_engine.promote_patch_preview(
                preview_path,
                cycle_id="cycle_phase19a_fixture",
                reviewer="phase19a-reviewer",
                reason="reviewed preview",
                dry_run=False,
            )
            self.assertTrue(promoted["applied"])
            self.assertTrue(Path(str(promoted["decision_file_path"])).exists())
            self.assertTrue(promoted["validation"]["valid"])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_period_dashboard_and_compaction_snapshot(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            now = time.time()
            for index in range(3):
                _append_jsonl(
                    root / "data" / "runtime" / "study_decision_patch_preview_index.jsonl",
                    {
                        "event_type": "study_decision_patch_preview",
                        "cycle_id": "cycle_phase19a_dashboard",
                        "project_name": "local-router",
                        "timestamp": now - index,
                        "preview_path": f"preview_{index}.json",
                    },
                )
            dashboard = session.study_engine.period_dashboard(
                period="week",
                cycle_id="cycle_phase19a_dashboard",
                project="local-router",
                markdown=True,
                dry_run=True,
            )
            self.assertIn(dashboard["phase"], {"phase19a", "phase19b"})
            self.assertIn("Study Mode Period Dashboard", dashboard["markdown"])
            compaction = session.study_engine.compact_operational_ledgers(
                ledgers=["patch_previews"],
                retain=1,
                dry_run=True,
            )
            self.assertEqual(compaction["planned_removed"], 2)
            self.assertEqual(compaction["snapshots"][0]["removed"], 2)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_project_budget_competition_weights_precedence(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            weights = session.study_engine.competition_weights(
                project="local-router",
                query_profile="router_guided_release",
                domain="systems",
            )
            self.assertIn(weights["phase"], {"phase19a", "phase19b"})
            self.assertIn("project_budget", [source["layer"] for source in weights["sources"]])
            self.assertEqual(weights["weights"]["cycle_state"]["closed"], 0.024)
            self.assertEqual(weights["weights"]["trust_hint"]["high"], 0.014)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_guided_study_mode_dry_run(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            self._seed_queue(session)
            decision_file = self._decision_file_missing_meta(root)
            result = session.study_engine.guided_study_mode(
                cycle_id="cycle_phase19a_fixture",
                project="local-router",
                decision_file=decision_file,
                query_profile="router_guided_release",
                canonical_window="release_2026_04",
                domain="systems",
                team="core-study",
                environment="local",
                reviewer="phase19a-reviewer",
                memory_store=session.memory_store,
                dry_run=True,
            )
            steps = {step["step"] for step in result["steps"]}
            self.assertTrue({"intake", "review_queue", "decision_patch", "query_audit", "cleanup_preview", "report_export"}.issubset(steps))
            self.assertFalse(result["applied"])
            self.assertTrue(result["ready_for_apply"])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_inspect_phase19a_views(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            _append_jsonl(
                root / "data" / "runtime" / "study_promoted_patch_previews.jsonl",
                {
                    "event_type": "study_patch_preview_promotion",
                    "cycle_id": "cycle_phase19a_inspect",
                    "project_name": "local-router",
                    "timestamp": time.time(),
                    "decision_file_path": "decision.json",
                },
            )
            _append_jsonl(
                root / "data" / "runtime" / "study_ledger_compaction_snapshots.jsonl",
                {"event_type": "study_ledger_compaction_snapshot", "timestamp": time.time(), "snapshots": []},
            )
            payload = session.study_engine.inspect(
                include_promoted_previews=True,
                include_period_dashboards=True,
                include_compaction_snapshots=True,
                include_effective_competition_weights=True,
                include_guided_runs=True,
                cycle_id="cycle_phase19a_inspect",
                project="local-router",
                query_profile="router_guided_release",
                domain="systems",
                limit=5,
            )
            self.assertIn("promoted_patch_previews", payload)
            self.assertIn("period_dashboard", payload)
            self.assertIn("ledger_compaction_snapshots", payload)
            self.assertIn("effective_competition_weights", payload)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_rift_and_prism_phase19a_metrics(self) -> None:
        root = self._build_root()
        try:
            session = MythosSession(root=root)
            session.study_engine.cycle_transition("cycle_phase19a_closed", "open", reason="start", reviewer="phase19a", dry_run=False)
            session.study_engine.cycle_transition("cycle_phase19a_closed", "closed", reason="closed", reviewer="phase19a", dry_run=False)
            governed = session.memory_store.store(
                "Guided Study Mode uses trusted closed-cycle governance evidence for release decisions.",
                memory_type="study_claim",
                source_ref="study:src19a:file:docs:closed.md#claim=closed",
                gravity_score=0.74,
                confidence=0.86,
            )
            governed.semantic_tags.extend([
                "study:approved",
                "study:project:local-router",
                "study:cycle:cycle_phase19a_closed",
                "study:trust:high",
                "study:governance_maturity:closed",
                "study:source_kind:test",
            ])
            session.memory_store.update(governed)
            ungoverned = session.memory_store.store(
                "Guided Study Mode also has ungoverned low trust release evidence with a high score.",
                memory_type="study_claim",
                source_ref="study:src19a:file:docs:ungoverned.md#claim=ungoverned",
                gravity_score=0.95,
                confidence=0.72,
            )
            ungoverned.semantic_tags.extend(["study:approved", "study:project:local-router", "study:trust:low", "study:provenance:unknown"])
            session.memory_store.update(ungoverned)
            result = run_request(session, "How should guided Study Mode use release governance evidence?", allow_learning=False, persist=False)
            self.assertGreaterEqual(result.report.project_budget_competition_weight_quality, 0.5)

            claim = LatticeClaim(
                "definition",
                "Phase19a promotes previews, runs guided Study Mode, builds period dashboards, compacts ledgers, and resolves project budget weights.",
                "definition",
                [governed.memory_id],
                0.82,
                claim_id="claim19a",
                source_id="src19a",
                source_kind="file",
                source_subkind="docs",
                path_ref="docs/phase19a.md",
                provenance={
                    "promoted_patch_previews": [{"decision_file_path": "decision.json"}],
                    "period_dashboard": {"references": {"reports": ["r"]}},
                    "ledger_compaction": {"snapshots": [{"removed": 2}]},
                    "effective_competition_weights": {
                        "sources": [{"layer": "project_budget", "applied": True}],
                        "weights": {"cycle_state": {"closed": 0.024}},
                    },
                    "study_mode_guided_run": {
                        "steps": [
                            {"step": "intake"},
                            {"step": "review_queue"},
                            {"step": "decision_patch"},
                            {"step": "query_audit"},
                            {"step": "cleanup_preview"},
                            {"step": "report_export"},
                        ]
                    },
                },
            )
            context = EvidenceContext(
                status="conflict",
                confidence=0.62,
                signals=[EvidenceSignal(governed.memory_id, "central", 0.8, 0.8, 0.7, 0.8)],
                contradiction=ContradictionInfo(has_conflict=True, conflicts=["study_cycle_provenance_trust_competition"]),
                support_snapshot=SupportSnapshot(primary_evidence=[governed.memory_id]),
            )
            report = evaluate_response(
                "What is Study Mode phase19a?",
                "Phase19a Study Mode is cautious and auditable: promoted previews, guided flow, period dashboards, ledger compaction, and project budget competition weights keep release evidence reviewable.",
                CognitivePlan("memory_augmented", 2, "semantic", "basic", "augmented", 100, 100, False),
                [governed],
                [],
                evidence_context=context,
                native_claims=[claim],
            )
            self.assertGreaterEqual(report.preview_promotion_governance, 0.8)
            self.assertGreaterEqual(report.guided_study_mode_quality, 0.8)
            self.assertGreaterEqual(report.period_dashboard_quality, 0.8)
            self.assertGreaterEqual(report.ledger_compaction_hygiene, 0.8)
            self.assertGreaterEqual(report.project_budget_competition_weight_quality, 0.8)
            self.assertGreaterEqual(report.end_to_end_study_flow_readiness, 0.8)
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
