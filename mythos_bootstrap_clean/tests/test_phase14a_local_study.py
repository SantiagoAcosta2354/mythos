import json
import tempfile
import unittest
from pathlib import Path

from mythos_core.prism.evaluator import evaluate_response
from mythos_core.runtime.pipeline import run_request
from mythos_core.runtime.session import MythosSession
from mythos_core.runtime.study import StudyEngine, source_from_dict
from mythos_core.shared.types import CognitivePlan, EvidenceContext, EvidenceSignal, LatticeClaim, SupportSnapshot


def _write_local_repo(root: Path, with_license: bool = True) -> Path:
    repo = root / "allowed_repo"
    (repo / "src").mkdir(parents=True)
    (repo / "tests").mkdir()
    (repo / "node_modules").mkdir()
    if with_license:
        (repo / "LICENSE").write_text("MIT License\n", encoding="utf-8")
    (repo / "README.md").write_text("The local router supports ambiguous requests with deeper reasoning.", encoding="utf-8")
    (repo / "src" / "router.py").write_text(
        "def route(request):\n"
        "    if request.is_ambiguous:\n"
        "        return 'deep_reasoning'\n"
        "    return 'fast_path'\n",
        encoding="utf-8",
    )
    (repo / "tests" / "test_router.py").write_text(
        "def test_ambiguous_request_uses_deep_reasoning():\n"
        "    assert route(ambiguous_request) == 'deep_reasoning'\n",
        encoding="utf-8",
    )
    (repo / "package.json").write_text('{"featureFlags": {"deepReasoning": true}}', encoding="utf-8")
    (repo / "node_modules" / "ignored.js").write_text("throw new Error('ignore');", encoding="utf-8")
    return repo


def _allowlist(path: Path, repo: Path, license_value: str = "MIT") -> Path:
    allowlist = path / "allowlist.json"
    allowlist.write_text(
        json.dumps(
            {
                "allowed_repos": [
                    {
                        "path": str(repo),
                        "project_name": "local-router",
                        "domain": "systems",
                        "license": license_value,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    return allowlist


class TestPhase14ALocalStudy(unittest.TestCase):
    def test_local_repo_intake_requires_allowlist_and_respects_limits(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            session = MythosSession(root=root)
            repo = _write_local_repo(root)
            denied = session.study_engine.intake(repo_path=repo, dry_run=True, max_files=3)
            self.assertEqual(denied["sources_selected"], 0)
            self.assertTrue(denied["local_repo"]["denied"])

            allowed = session.study_engine.intake(
                repo_path=repo,
                allowlist_file=_allowlist(root, repo),
                dry_run=True,
                review_queue=True,
                max_files=3,
            )
            self.assertEqual(allowed["local_repo"]["allowed"], True)
            self.assertLessEqual(allowed["sources_selected"], 3)
            self.assertTrue(all("node_modules" not in source["path_ref"] for source in allowed["sources"]))
            self.assertTrue(any(source["license"] == "MIT" for source in allowed["sources"]))

    def test_unknown_license_generates_warning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            session = MythosSession(root=root)
            repo = _write_local_repo(root, with_license=False)
            result = session.study_engine.intake(
                repo_path=repo,
                allowlist_file=_allowlist(root, repo, license_value=""),
                dry_run=True,
                review_queue=True,
                max_files=2,
            )
            self.assertTrue(result["license_warnings"])
            self.assertTrue(any("unknown_license" in item.get("warnings", []) for item in result["review_queue"]["items"]))

    def test_language_aware_extraction_supports_js_and_config(self) -> None:
        engine = StudyEngine(Path(tempfile.mkdtemp()))
        js_test = source_from_dict(
            {
                "source_id": "src_js_test",
                "source_kind": "file",
                "source_subkind": "test",
                "language": "javascript",
                "license": "MIT",
                "content": "test('router uses deep reasoning', () => { expect(route(ambiguous)).toBe('deep_reasoning') })",
            }
        )
        config = source_from_dict(
            {
                "source_id": "src_config",
                "source_kind": "file",
                "source_subkind": "config",
                "language": "json",
                "license": "MIT",
                "path_ref": "package.json",
                "content": "{\"featureFlags\": {\"deepReasoning\": true}}",
            }
        )
        self.assertTrue(any("expects" in claim.text for claim in engine.extract_claims(js_test)))
        self.assertTrue(any("featureFlags.deepReasoning" in claim.text for claim in engine.extract_claims(config)))

    def test_bulk_review_range_and_decision_file_are_audited(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            session = MythosSession(root=root)
            repo = _write_local_repo(root)
            intake = session.study_engine.intake(repo_path=repo, allowlist_file=_allowlist(root, repo), dry_run=False, review_queue=True)
            token = intake["review_queue"]["queue_token"]
            decision_file = root / "decisions.json"
            decision_file.write_text(json.dumps({"reject_ranges": ["1-1"], "reason": "bulk file review"}), encoding="utf-8")
            result = session.study_engine.decide_review_queue(
                queue_token=token,
                approve_ranges=["2-3"],
                decision_file=decision_file,
                dry_run=False,
            )
            self.assertGreaterEqual(len(result["decisions"]), 2)
            inspected = session.study_engine.inspect(include_decisions=True, queue_token=token)
            self.assertTrue(any(row["decision"] == "approved" for row in inspected["decisions"]))
            self.assertTrue(any(row["decision"] == "rejected" for row in inspected["decisions"]))

    def test_tombstone_and_restore_study_memory_are_auditable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            session = MythosSession(root=root)
            repo = _write_local_repo(root)
            intake = session.study_engine.intake(repo_path=repo, allowlist_file=_allowlist(root, repo), dry_run=False, review_queue=True)
            token = intake["review_queue"]["queue_token"]
            session.study_engine.decide_review_queue(queue_token=token, approve_all=True, dry_run=False)
            ingested = session.study_engine.ingest_approved_claims(session.memory_store, queue_token=token, dry_run=False, limit=1)
            memory_id = ingested["records"][0]["memory_id"]

            tombstone = session.study_engine.tombstone_study_memory(session.memory_store, memory_id=memory_id, reason="bad claim", dry_run=False)
            self.assertEqual(tombstone["applied"], 1)
            memory = [item for item in session.memory_store.all_items() if item.memory_id == memory_id][0]
            self.assertIn("study:tombstoned", memory.semantic_tags)
            self.assertFalse(session.retriever.retrieve("ambiguous requests deep reasoning"))

            restore = session.study_engine.tombstone_study_memory(session.memory_store, memory_id=memory_id, restore=True, dry_run=False)
            self.assertEqual(restore["applied"], 1)
            workspace = session.study_engine.inspect(include_memories=True, include_tombstones=True, memory_store=session.memory_store, memory_id=memory_id)
            self.assertEqual(workspace["study_memories"][0]["status"], "active")
            self.assertTrue(workspace["tombstones"])

    def test_human_readable_report_includes_core_sections(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            session = MythosSession(root=root)
            repo = _write_local_repo(root)
            intake = session.study_engine.intake(repo_path=repo, allowlist_file=_allowlist(root, repo), dry_run=False, review_queue=True)
            token = intake["review_queue"]["queue_token"]
            session.study_engine.decide_review_queue(queue_token=token, approve_all=True, dry_run=False)
            report = session.study_engine.export_report(queue_token=token, dry_run=True)
            self.assertIn("# MYTHOS Study Report", report["report"])
            self.assertIn("## Sources", report["report"])
            self.assertIn("## Claims", report["report"])
            self.assertIn("## Decisions", report["report"])

    def test_richer_conflict_contract_and_response_policy(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            session = MythosSession(root=root)
            positive = session.memory_store.store(
                "Docs say ambiguous requests can use deep reasoning.",
                memory_type="study_claim",
                source_ref="study:src_docs:doc:docs:docs/routing.md#claim=claim_pos",
                gravity_score=0.72,
            )
            negative = session.memory_store.store(
                "Example does not use deep reasoning for ambiguous requests.",
                memory_type="study_claim",
                source_ref="study:src_example:example:example:examples/basic.py#claim=claim_neg",
                gravity_score=0.70,
            )
            for memory in [positive, negative]:
                memory.semantic_tags.extend(["study:approved", "study:source_conflict", "study:conflict:rich"])
                session.memory_store.update(memory)
            result = run_request(session, "Do ambiguous requests use deep reasoning?", persist=False)
            self.assertEqual(session.aion.last_trace["epistemic_policy"], "conflict_aware")
            self.assertIn("fuente curada de estudio", result.response_text)

    def test_prism_reports_phase14a_metrics(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            memory = session.memory_store.store(
                "Local study claims preserve license and provenance.",
                memory_type="study_claim",
                source_ref="study:src_local:file:test:tests/test_router.py#claim=claim_local",
                gravity_score=0.7,
            )
            memory.semantic_tags.extend(["study:approved", "study:claim:claim_local", "study:source_subkind:test"])
            session.memory_store.update(memory)
            claim = LatticeClaim(
                "test_claim",
                "Local study claims preserve license and provenance.",
                "definition",
                [memory.memory_id],
                0.8,
                claim_id="test_claim_1",
                source_id="src_local",
                source_kind="file",
                source_subkind="test",
                path_ref="tests/test_router.py",
                provenance={"source_id": "src_local", "license": "MIT", "local_repo_path": str(Path(tmp) / "repo")},
            )
            context = EvidenceContext(
                status="strong",
                confidence=0.8,
                signals=[EvidenceSignal(memory.memory_id, "central", 0.8, 0.8, 0.7, 0.8)],
                support_snapshot=SupportSnapshot(primary_evidence=[memory.memory_id]),
            )
            report = evaluate_response(
                "What do local study claims preserve?",
                "Respuesta sintetizada desde memoria activa:\nLocal study claims preserve license and provenance.",
                CognitivePlan("memory_augmented", 2, "semantic", "basic", "augmented", 100, 100, False),
                [memory],
                [],
                evidence_context=context,
                native_claims=[claim],
            )
            self.assertGreaterEqual(report.local_repo_study_governance, 0.8)
            self.assertGreaterEqual(report.license_awareness_quality, 0.8)
            self.assertGreaterEqual(report.study_memory_reversibility, 0.7)
            self.assertGreaterEqual(report.human_audit_report_quality, 0.7)
            self.assertGreaterEqual(report.language_aware_claim_extraction, 0.8)


if __name__ == "__main__":
    unittest.main()
