import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from mythos_core.prism.evaluator import evaluate_response
from mythos_core.runtime.pipeline import run_request
from mythos_core.runtime.session import MythosSession
from mythos_core.runtime.study import StudyEngine, policy_for_source, source_from_dict
from mythos_core.shared.types import CognitivePlan, EvidenceContext, EvidenceSignal, LatticeClaim, SupportSnapshot


class TestPhase13BStudyIngestion(unittest.TestCase):
    def _sources(self):
        return [
            source_from_dict(
                {
                    "source_id": "src_docs",
                    "source_kind": "doc",
                    "source_subkind": "docs",
                    "project_name": "curated-router",
                    "path_ref": "docs/routing.md",
                    "domain": "systems",
                    "license": "MIT",
                    "trust_hints": ["official"],
                    "content": "Ambiguous requests can use deep reasoning when evidence is partial.",
                }
            ),
            source_from_dict(
                {
                    "source_id": "src_test",
                    "source_kind": "file",
                    "source_subkind": "test",
                    "project_name": "curated-router",
                    "path_ref": "tests/test_router.py",
                    "domain": "systems",
                    "license": "MIT",
                    "content": "def test_ambiguous_request_uses_deep_reasoning():\n    assert route(ambiguous_request) == 'deep_reasoning'",
                }
            ),
            source_from_dict(
                {
                    "source_id": "src_example",
                    "source_kind": "example",
                    "source_subkind": "example",
                    "project_name": "curated-router",
                    "path_ref": "examples/basic.py",
                    "domain": "systems",
                    "license": "MIT",
                    "content": "The example always returns fast_path and does not show ambiguous request handling.",
                }
            ),
        ]

    def test_review_decisions_are_auditable_by_item(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            intake = session.study_engine.intake(sources=self._sources(), dry_run=False, review_queue=True)
            token = intake["review_queue"]["queue_token"]
            claim_ids = [
                item["review_id"]
                for item in intake["review_queue"]["items"]
                if item["item_type"] == "claim"
            ]
            result = session.study_engine.decide_review_queue(
                queue_token=token,
                approve_review_ids=[claim_ids[0]],
                reject_review_ids=claim_ids[1:2],
                reason="phase13b_test_review",
                dry_run=False,
            )
            self.assertTrue(result["found"])
            self.assertGreaterEqual(result["queue"]["approved"], 1)
            inspected = session.study_engine.inspect(include_decisions=True, queue_token=token)
            decisions = inspected["decisions"]
            self.assertTrue(any(row["decision"] == "approved" for row in decisions))
            self.assertTrue(any(row["decision"] == "rejected" for row in decisions))

    def test_approved_claim_ingests_to_rift_with_provenance_tags(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            intake = session.study_engine.intake(sources=self._sources(), dry_run=False, review_queue=True)
            token = intake["review_queue"]["queue_token"]
            session.study_engine.decide_review_queue(queue_token=token, approve_all=True, dry_run=False)
            result = session.study_engine.ingest_approved_claims(
                memory_store=session.memory_store,
                queue_token=token,
                dry_run=False,
                limit=1,
            )
            self.assertEqual(result["ingested"], 1)
            memory = session.memory_store.all_items()[0]
            self.assertEqual(memory.memory_type, "study_claim")
            self.assertTrue(str(memory.source_ref).startswith("study:"))
            self.assertIn("study:approved", memory.semantic_tags)
            self.assertTrue(any(tag.startswith("study:claim:") for tag in memory.semantic_tags))

    def test_code_and_test_claim_extraction_uses_asserts_and_returns(self) -> None:
        engine = StudyEngine(Path(tempfile.mkdtemp()))
        test_source = source_from_dict(
            {
                "source_id": "src_test_assert",
                "source_kind": "file",
                "source_subkind": "test",
                "content": "def test_cache_hit_returns_value():\n    assert cache.get('a') == 'value'",
                "license": "MIT",
            }
        )
        code_source = source_from_dict(
            {
                "source_id": "src_code_return",
                "source_kind": "file",
                "source_subkind": "code",
                "content": "def get_mode(request):\n    if request.is_ambiguous:\n        return 'deep_reasoning'\n    return 'fast_path'",
                "license": "MIT",
            }
        )
        test_claims = engine.extract_claims(test_source)
        code_claims = engine.extract_claims(code_source)
        self.assertTrue(any("asserts" in claim.text for claim in test_claims))
        self.assertTrue(any("returns deep_reasoning" in claim.text for claim in code_claims))

    def test_policy_profiles_are_selected_by_project_or_domain(self) -> None:
        engine = StudyEngine(Path(tempfile.mkdtemp()))
        policy = engine.policy()
        framework_source = self._sources()[0]
        crypto_source = source_from_dict(
            {
                "source_id": "src_crypto",
                "source_kind": "doc",
                "source_subkind": "docs",
                "project_name": "crypto-demo",
                "domain": "cryptography",
                "license": "MIT",
                "content": "A stream cipher encrypts data one unit at a time.",
            }
        )
        self.assertEqual(policy_for_source(policy, framework_source)["active_profile"], "framework_docs_first")
        self.assertEqual(policy_for_source(policy, crypto_source)["active_profile"], "crypto_strict")

    def test_source_type_conflict_affects_response_policy(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            positive = session.memory_store.store(
                "Ambiguous requests can use deep reasoning when evidence is partial.",
                memory_type="study_claim",
                source_ref="study:src_code:file:code:router.py#claim=claim_pos",
                gravity_score=0.72,
            )
            negative = session.memory_store.store(
                "Ambiguous requests does not use deep reasoning in the simple example.",
                memory_type="study_claim",
                source_ref="study:src_example:example:example:examples/basic.py#claim=claim_neg",
                gravity_score=0.70,
            )
            for memory in [positive, negative]:
                memory.semantic_tags.extend(["study:approved", "study:source_conflict", "study:conflict:demo"])
                session.memory_store.update(memory)
            result = run_request(session, "Can ambiguous requests use deep reasoning?", persist=False)
            self.assertEqual(session.aion.last_trace["epistemic_policy"], "conflict_aware")
            self.assertTrue(session.aion.last_trace["source_type_conflict"])
            self.assertIn("fuente curada de estudio", result.response_text)

    def test_snapshot_export_includes_decisions_and_ingested_claims(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            intake = session.study_engine.intake(sources=self._sources(), dry_run=False, review_queue=True)
            token = intake["review_queue"]["queue_token"]
            session.study_engine.decide_review_queue(queue_token=token, approve_all=True, dry_run=False)
            session.study_engine.ingest_approved_claims(session.memory_store, queue_token=token, dry_run=False, limit=1)
            export = session.study_engine.export_snapshot(queue_token=token, dry_run=False)
            self.assertFalse(export["dry_run"])
            self.assertTrue(Path(export["index"]["path"]).exists())
            self.assertTrue(export["snapshot"]["decisions"])
            self.assertTrue(export["snapshot"]["ingested_claims"])

    def test_prism_reports_phase13b_study_metrics(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            memory = session.memory_store.store(
                "Approved study claims preserve provenance.",
                memory_type="study_claim",
                source_ref="study:src_docs:doc:docs:docs/study.md#claim=claim_docs",
                gravity_score=0.7,
            )
            memory.semantic_tags.extend(["study:approved", "study:claim:claim_docs", "study:source_kind:doc"])
            session.memory_store.update(memory)
            claim = LatticeClaim(
                "definition_claim",
                "Approved study claims preserve provenance.",
                "definition",
                [memory.memory_id],
                0.8,
                claim_id="definition_claim_1",
                source_id="src_docs",
                source_kind="doc",
                source_subkind="docs",
                path_ref="docs/study.md",
                provenance={"source_id": "src_docs", "source_kind": "doc"},
            )
            context = EvidenceContext(
                status="strong",
                confidence=0.8,
                signals=[EvidenceSignal(memory.memory_id, "central", 0.8, 0.8, 0.7, 0.8)],
                support_snapshot=SupportSnapshot(primary_evidence=[memory.memory_id]),
            )
            report = evaluate_response(
                "What are approved study claims?",
                "Respuesta sintetizada desde memoria activa:\nApproved study claims preserve provenance.",
                CognitivePlan("memory_augmented", 2, "semantic", "basic", "augmented", 100, 100, False),
                [memory],
                [],
                evidence_context=context,
                native_claims=[claim],
            )
            self.assertGreaterEqual(report.study_review_decision_quality, 0.7)
            self.assertGreaterEqual(report.approved_claim_ingestion_readiness, 0.7)
            self.assertGreaterEqual(report.study_provenance_memory_quality, 0.9)
            self.assertGreaterEqual(report.study_export_auditability, 0.7)

    def test_cli_study_review_dry_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env = os.environ.copy()
            env["MYTHOS_ROOT"] = tmp
            root = Path(__file__).resolve().parents[1]
            source_file = root / "data" / "fixtures" / "study_sources.json"
            intake = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "apps.cli.main",
                    "study-intake",
                    "--apply",
                    "--review-queue",
                    "--source-file",
                    str(source_file),
                    "--limit",
                    "2",
                ],
                cwd=root,
                env=env,
                text=True,
                capture_output=True,
                check=True,
            )
            token = json.loads(intake.stdout)["review_queue"]["queue_token"]
            review = subprocess.run(
                [sys.executable, "-m", "apps.cli.main", "study-review", "--queue-token", token, "--approve-all", "--dry-run"],
                cwd=root,
                env=env,
                text=True,
                capture_output=True,
                check=True,
            )
            payload = json.loads(review.stdout)
            self.assertTrue(payload["dry_run"])
            self.assertTrue(payload["queue"]["items"])


if __name__ == "__main__":
    unittest.main()
