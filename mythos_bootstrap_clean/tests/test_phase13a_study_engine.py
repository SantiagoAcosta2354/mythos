import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from mythos_core.prism.evaluator import evaluate_response
from mythos_core.runtime.session import MythosSession
from mythos_core.runtime.study import StudyEngine, detect_source_conflicts, load_study_policy, source_from_dict
from mythos_core.shared.evidence import evaluate_support_snapshot
from mythos_core.shared.types import CognitivePlan, EvidenceContext, EvidenceSignal, LatticeClaim, SupportSnapshot


class TestPhase13AStudyEngine(unittest.TestCase):
    def test_study_source_model_and_policy(self) -> None:
        source = source_from_dict(
            {
                "source_id": "src_docs",
                "source_kind": "doc",
                "source_subkind": "docs",
                "project_name": "demo",
                "path_ref": "docs/index.md",
                "domain": "systems",
                "license": "MIT",
                "content": "The router assigns shallow paths to simple requests.",
            }
        )
        policy = load_study_policy()
        self.assertEqual(source.source_kind, "doc")
        self.assertEqual(source.source_subkind, "docs")
        self.assertIn("source_weights", policy)

    def test_curated_intake_extracts_provenance_claims_and_review_queue(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            sources = [
                source_from_dict(
                    {
                        "source_id": "src_readme",
                        "source_kind": "repo",
                        "source_subkind": "readme",
                        "project_name": "demo",
                        "path_ref": "README.md",
                        "domain": "systems",
                        "license": "MIT",
                        "content": "The README is the ultimate fast path. Deep reasoning is never needed for ambiguous requests.",
                    }
                ),
                source_from_dict(
                    {
                        "source_id": "src_code",
                        "source_kind": "file",
                        "source_subkind": "code",
                        "project_name": "demo",
                        "path_ref": "router.py",
                        "domain": "systems",
                        "license": "MIT",
                        "content": "The router can use deep reasoning for ambiguous requests.",
                    }
                ),
            ]
            result = session.study_engine.intake(sources=sources, dry_run=False, review_queue=True)
            self.assertEqual(result["sources_selected"], 2)
            self.assertTrue(result["claims"])
            self.assertTrue(result["review_queue"]["items"])
            claim = result["claims"][0]
            self.assertIn("source_id", claim["provenance"])
            self.assertTrue(Path(tmp, "data", "runtime", "study_review_queue.jsonl").read_text(encoding="utf-8").strip())

    def test_source_type_conflict_detects_doc_vs_code(self) -> None:
        engine = StudyEngine(Path(tempfile.mkdtemp()))
        sources = [
            source_from_dict(
                {
                    "source_id": "src_docs",
                    "source_kind": "doc",
                    "source_subkind": "docs",
                    "content": "The router does not use deep reasoning for ambiguous requests.",
                    "license": "MIT",
                }
            ),
            source_from_dict(
                {
                    "source_id": "src_code",
                    "source_kind": "file",
                    "source_subkind": "code",
                    "content": "The router can use deep reasoning for ambiguous requests.",
                    "license": "MIT",
                }
            ),
        ]
        claims = []
        for source in sources:
            claims.extend(engine.extract_claims(source))
        conflicts = detect_source_conflicts(claims, engine.policy())
        self.assertTrue(conflicts)
        self.assertIn("docs", conflicts[0].source_types)
        self.assertIn("code", conflicts[0].source_types)

    def test_cli_study_intake_dry_run_and_inspect(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env = os.environ.copy()
            env["MYTHOS_ROOT"] = tmp
            root = Path(__file__).resolve().parents[1]
            intake = subprocess.run(
                [sys.executable, "-m", "apps.cli.main", "study-intake", "--dry-run", "--review-queue"],
                cwd=root,
                env=env,
                text=True,
                capture_output=True,
                check=True,
            )
            payload = json.loads(intake.stdout)
            self.assertTrue(payload["dry_run"])
            self.assertIn("review_queue", payload)
            inspect = subprocess.run(
                [sys.executable, "-m", "apps.cli.main", "inspect-study", "--history", "--review-queues", "--limit", "5"],
                cwd=root,
                env=env,
                text=True,
                capture_output=True,
                check=True,
            )
            inspected = json.loads(inspect.stdout)
            self.assertIn("history", inspected)
            self.assertIn("review_queues", inspected)

    def test_provenance_claim_grounding_and_usage_separation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            primary = session.memory_store.store(
                "The router can use deep reasoning for ambiguous requests.",
                source_ref="study:src_code:file:code:router.py",
            )
            support = session.memory_store.store(
                "Tests assert ambiguous requests return deep_reasoning.",
                source_ref="study:src_test:file:test:test_router.py",
            )
            signals = [
                EvidenceSignal(primary.memory_id, "central", 0.8, 0.8, 0.7, 0.8, intent_alignment=0.7, semantic_match=0.7),
                EvidenceSignal(support.memory_id, "support", 0.7, 0.7, 0.7, 0.7, intent_alignment=0.7, semantic_match=0.7),
            ]
            claim = LatticeClaim(
                "mechanism_claim",
                "The router can use deep reasoning for ambiguous requests.",
                section="steps",
                memory_ids=[primary.memory_id],
                confidence=0.8,
                claim_id="mechanism_claim_1",
                source_id="src_code",
                source_kind="file",
                source_subkind="code",
                path_ref="router.py",
                provenance={"source_id": "src_code", "source_kind": "file", "source_subkind": "code"},
            )
            evaluation = evaluate_support_snapshot(
                SupportSnapshot(primary_evidence=[primary.memory_id], support_evidence=[support.memory_id]),
                signals,
                [primary, support],
                "Respuesta explicativa desde memoria activa:\nThe router can use deep reasoning for ambiguous requests.",
                native_claims=[claim],
            )
            self.assertIn(primary.memory_id, evaluation.evidence_usage["present_memory_ids"])
            self.assertIn(primary.memory_id, evaluation.evidence_usage["claim_used_memory_ids"])
            self.assertEqual(evaluation.native_claim_grounding[0]["claim_id"], "mechanism_claim_1")
            self.assertEqual(evaluation.native_claim_grounding[0]["source_kind"], "file")

    def test_prism_reports_phase13a_study_signals(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            memory = session.memory_store.store(
                "Study claims keep source provenance attached.",
                source_ref="study:src_docs:doc:docs:docs/study.md",
                gravity_score=0.6,
            )
            plan = CognitivePlan("memory_augmented", 2, "semantic", "basic", "augmented", 100, 100, False)
            claim = LatticeClaim(
                "definition_claim",
                "Study claims keep source provenance attached.",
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
                "What are study claims?",
                "Respuesta sintetizada desde memoria activa:\nStudy claims keep source provenance attached.",
                plan,
                [memory],
                [],
                evidence_context=context,
                native_claims=[claim],
            )
            self.assertGreaterEqual(report.study_source_quality, 0.6)
            self.assertGreaterEqual(report.claim_provenance_quality, 1.0)
            self.assertGreaterEqual(report.study_review_queue_quality, 0.0)
            self.assertGreaterEqual(report.provenance_grounding_quality, 0.0)


if __name__ == "__main__":
    unittest.main()
