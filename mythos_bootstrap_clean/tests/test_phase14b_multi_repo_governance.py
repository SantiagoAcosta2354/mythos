import json
import tempfile
import unittest
from pathlib import Path

from mythos_core.prism.evaluator import evaluate_response
from mythos_core.runtime.pipeline import run_request
from mythos_core.runtime.session import MythosSession
from mythos_core.shared.types import CognitivePlan, EvidenceContext, EvidenceSignal, LatticeClaim, SupportSnapshot


def _write_repo(root: Path, name: str, with_license: bool = True, js_test: bool = True) -> Path:
    repo = root / name
    (repo / "src").mkdir(parents=True)
    (repo / "tests").mkdir()
    (repo / "config").mkdir()
    (repo / "node_modules").mkdir()
    if with_license:
        (repo / "LICENSE").write_text("MIT License\n", encoding="utf-8")
    (repo / "README.md").write_text(f"{name} routes ambiguous requests with deeper reasoning.", encoding="utf-8")
    (repo / "src" / "router.py").write_text(
        "def route(request):\n"
        "    if request.is_ambiguous:\n"
        "        return 'deep_reasoning'\n"
        "    return 'fast_path'\n",
        encoding="utf-8",
    )
    if js_test:
        (repo / "tests" / "router.test.js").write_text(
            "test('router uses deep reasoning', () => { expect(route(ambiguous)).toBe('deep_reasoning') })",
            encoding="utf-8",
        )
    else:
        (repo / "tests" / "test_router.py").write_text(
            "def test_ambiguous_request_uses_deep_reasoning():\n"
            "    assert route(ambiguous_request) == 'deep_reasoning'\n",
            encoding="utf-8",
        )
    (repo / "config" / "router.json").write_text(json.dumps({"featureFlags": {"deepReasoning": True}}), encoding="utf-8")
    (repo / "node_modules" / "ignored.js").write_text("throw new Error('ignore');", encoding="utf-8")
    return repo


def _multi_allowlist(path: Path, repos: list[Path]) -> Path:
    allowlist = path / "allowlist_multi.json"
    allowlist.write_text(
        json.dumps(
            {
                "allowed_repos": [
                    {
                        "path": str(repos[0]),
                        "project_name": "local-router-a",
                        "domain": "systems",
                        "license": "MIT",
                        "policy_profile": "framework_docs_first",
                        "max_files": 4,
                        "max_depth": 4,
                        "max_file_kb": 64,
                    },
                    {
                        "path": str(repos[1]),
                        "project_name": "local-router-b",
                        "domain": "systems",
                        "license": "MIT",
                        "policy_profile": "general_balanced",
                        "max_files": 3,
                        "max_depth": 3,
                        "max_file_kb": 48,
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    return allowlist


def _repo_manifest(path: Path, repos: list[Path]) -> Path:
    manifest = path / "repo_manifest.json"
    manifest.write_text(json.dumps({"repos": [{"path": str(repos[0])}, {"path": str(repos[1])}]}), encoding="utf-8")
    return manifest


class TestPhase14BMultiRepoGovernance(unittest.TestCase):
    def test_multi_repo_allowlist_intake_respects_project_limits(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            session = MythosSession(root=root)
            repo_a = _write_repo(root, "repo_a")
            repo_b = _write_repo(root, "repo_b", js_test=False)
            result = session.study_engine.intake(
                repo_manifest=_repo_manifest(root, [repo_a, repo_b]),
                allowlist_file=_multi_allowlist(root, [repo_a, repo_b]),
                dry_run=True,
                review_queue=True,
            )
            self.assertTrue(result["local_repo"]["allowed"])
            self.assertEqual(len(result["local_repo"]["accepted_repos"]), 2)
            self.assertTrue(all("node_modules" not in source["path_ref"] for source in result["sources"]))

    def test_decision_file_with_comments_is_audited(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            session = MythosSession(root=root)
            repo = _write_repo(root, "repo_review")
            intake = session.study_engine.intake(repo_path=repo, allowlist_file=_multi_allowlist(root, [repo, repo]), dry_run=False, review_queue=True)
            token = intake["review_queue"]["queue_token"]
            decision_file = root / "decisions.json"
            decision_file.write_text(json.dumps({"reject_ranges": ["1-1"], "approve_ranges": ["2-3"], "reason": "bulk review", "comment": "reviewed from file", "reviewer": "phase14b-reviewer", "priority": "high", "comments": {"claim_002": "approved by file comment"}}), encoding="utf-8")
            session.study_engine.decide_review_queue(queue_token=token, decision_file=decision_file, dry_run=False)
            inspected = session.study_engine.inspect(include_decisions=True, queue_token=token)
            self.assertTrue(any(row.get("comment") for row in inspected["decisions"]))
            self.assertTrue(any(row.get("reviewer") == "phase14b-reviewer" for row in inspected["decisions"]))

    def test_batch_tombstone_by_project_reports_impact(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            session = MythosSession(root=root)
            repo = _write_repo(root, "repo_tombstone")
            intake = session.study_engine.intake(repo_path=repo, allowlist_file=_multi_allowlist(root, [repo, repo]), dry_run=False, review_queue=True)
            token = intake["review_queue"]["queue_token"]
            session.study_engine.decide_review_queue(queue_token=token, approve_all=True, dry_run=False)
            session.study_engine.ingest_approved_claims(session.memory_store, queue_token=token, dry_run=False, limit=2)
            tombstone = session.study_engine.tombstone_study_memory(session.memory_store, project="local-router-a", dry_run=True)
            self.assertGreaterEqual(tombstone["planned"], 1)
            self.assertIn("impact", tombstone)
            self.assertTrue(tombstone["impact"]["projects"])

    def test_snapshot_diff_reports_changes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            session = MythosSession(root=root)
            repo = _write_repo(root, "repo_diff")
            intake = session.study_engine.intake(repo_path=repo, allowlist_file=_multi_allowlist(root, [repo, repo]), dry_run=False, review_queue=True)
            token = intake["review_queue"]["queue_token"]
            session.study_engine.decide_review_queue(queue_token=token, approve_all=True, dry_run=False)
            first = session.study_engine.export_snapshot(queue_token=token, dry_run=False)
            session.study_engine.ingest_approved_claims(session.memory_store, queue_token=token, dry_run=False, limit=1)
            second = session.study_engine.export_snapshot(queue_token=token, dry_run=False)
            diff = session.study_engine.compare_snapshots(first["index"]["snapshot_id"], second["index"]["snapshot_id"])
            self.assertIn("diff", diff)
            self.assertIn("ingested_added", diff["diff"])

    def test_source_conflict_bridge_reaches_memory_tags(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            session = MythosSession(root=root)
            positive = session.memory_store.store("Docs say ambiguous requests use deep reasoning.", memory_type="study_claim", source_ref="study:src_docs:doc:docs:docs/router.md#claim=claim_doc", gravity_score=0.72)
            negative = session.memory_store.store("Example does not use deep reasoning for ambiguous requests.", memory_type="study_claim", source_ref="study:src_example:example:example:examples/basic.py#claim=claim_example", gravity_score=0.70)
            for memory in (positive, negative):
                memory.semantic_tags.extend(["study:approved", "study:source_conflict", "study:conflict:study_conflict_demo", "study:global_conflict:global_conflict_demo"])
                session.memory_store.update(memory)
            result = run_request(session, "Do ambiguous requests use deep reasoning?", persist=False)
            self.assertEqual(session.aion.last_trace["epistemic_policy"], "conflict_aware")
            self.assertIn("fuente curada de estudio", result.response_text)

    def test_prism_reports_phase14b_metrics(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            memory = session.memory_store.store("Curated study memory preserves provenance and can be tombstoned in bulk.", memory_type="study_claim", source_ref="study:src_local:file:test:tests/test_router.py#claim=claim_local", gravity_score=0.7)
            memory.semantic_tags.extend(["study:approved", "study:claim:claim_local", "study:source_subkind:test", "study:global_conflict:global_conflict_demo"])
            session.memory_store.update(memory)
            claim = LatticeClaim("test_claim", "Curated study memory preserves provenance and can be tombstoned in bulk.", "definition", [memory.memory_id], 0.8, claim_id="test_claim_1", source_id="src_local", source_kind="file", source_subkind="test", path_ref="tests/test_router.py", provenance={"source_id": "src_local", "license": "MIT", "local_repo_path": str(Path(tmp) / "repo"), "global_conflict_ids": ["global_conflict_demo"]})
            context = EvidenceContext(status="strong", confidence=0.8, signals=[EvidenceSignal(memory.memory_id, "central", 0.8, 0.8, 0.7, 0.8)], support_snapshot=SupportSnapshot(primary_evidence=[memory.memory_id]))
            report = evaluate_response("What does curated study memory preserve?", "Respuesta sintetizada desde memoria activa:\nCurated study memory preserves provenance and can be tombstoned in bulk.", CognitivePlan("memory_augmented", 2, "semantic", "basic", "augmented", 100, 100, False), [memory], [], evidence_context=context, native_claims=[claim])
            self.assertGreaterEqual(report.multi_repo_governance_quality, 0.7)
            self.assertGreaterEqual(report.decision_file_auditability, 0.7)
            self.assertGreaterEqual(report.batch_tombstone_reversibility, 0.7)
            self.assertGreaterEqual(report.study_snapshot_diff_quality, 0.6)
            self.assertGreaterEqual(report.language_extraction_precision, 0.7)
            self.assertGreaterEqual(report.source_conflict_bridge_quality, 0.7)


if __name__ == "__main__":
    unittest.main()
