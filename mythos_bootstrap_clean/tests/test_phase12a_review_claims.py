import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from mythos_core.prism.evaluator import evaluate_response
from mythos_core.runtime.adaptation import build_adaptation_signals
from mythos_core.runtime.pipeline import run_request
from mythos_core.runtime.session import MythosSession
from mythos_core.shared.evidence import evaluate_support_snapshot
from mythos_core.shared.types import CognitivePlan, EvidenceContext, EvidenceSignal, LatticeClaim, SupportSnapshot


class TestPhase12AReviewClaims(unittest.TestCase):
    def _append_reinforce(
        self,
        session: MythosSession,
        memory_id: str,
        domain: str = "learning",
        intent: str = "definition",
        reason: str = "primary",
    ) -> None:
        session.adaptation_log.append(
            {
                "request_text": "What is a review queue?",
                "evidence_context": {"domain_family": domain, "intent": intent},
                "signals": [{"action": "reinforce_memory", "memory_id": memory_id, "reason": reason, "score": 1.0}],
            }
        )

    def test_review_queue_approves_subset_without_memory_ids(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            approved = session.memory_store.store("Approved review queue memory supports consolidation.")
            other = session.memory_store.store("Other review queue memory waits for later.")
            for _ in range(2):
                self._append_reinforce(session, approved.memory_id)
                self._append_reinforce(session, other.memory_id)

            queue = session.adaptation_log.create_consolidation_review_queue(candidate_type="promote", dry_run=False)
            first_review_id = queue["suggested"][0]["review_id"]
            applied = session.adaptation_log.apply_review_queue(
                str(queue["queue_token"]),
                approve_review_ids=[first_review_id],
                dry_run=False,
            )
            memories = {item.memory_id: item for item in session.memory_store.all_items()}
            self.assertEqual(applied["applied"], 1)
            self.assertEqual(applied["review_queue"]["approved_review_ids"], [first_review_id])
            self.assertTrue(applied["review_queue"]["omitted_review_ids"])
            self.assertIn("consolidated:promote", memories[approved.memory_id].semantic_tags)

    def test_versioned_governance_policy_limits_batch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixtures = root / "data" / "fixtures"
            fixtures.mkdir(parents=True, exist_ok=True)
            (fixtures / "governance_policy.json").write_text(
                json.dumps(
                    {
                        "version": "test-policy-1",
                        "domain_batch_limits": {"general": 1, "learning": 1},
                        "intent_batch_limits": {"definition": 5, "generic": 5},
                    }
                ),
                encoding="utf-8",
            )
            session = MythosSession(root=root)
            memories = [session.memory_store.store(f"Policy candidate {index} is promotable.") for index in range(3)]
            for memory in memories:
                for _ in range(2):
                    self._append_reinforce(session, memory.memory_id, domain="general", intent="definition")

            result = session.adaptation_log.consolidate_memory(dry_run=True, candidate_type="promote", max_items=10)
            self.assertEqual(result["governance_policy"]["version"], "test-policy-1")
            self.assertLessEqual(result["planned"], 1)
            self.assertTrue(any(item["reason"] == "domain_batch_limit" for item in result["omitted"]))

    def test_cli_inspects_summary_history_by_memory_domain_and_intent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            memory = session.memory_store.store("History inspection memory is easy to filter.")
            for _ in range(2):
                self._append_reinforce(session, memory.memory_id, domain="learning", intent="definition")
            session.adaptation_log.compact_feedback()

            env = os.environ.copy()
            env["MYTHOS_ROOT"] = tmp
            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "apps.cli.main",
                    "inspect-adaptation",
                    "--history",
                    "--memory-id",
                    memory.memory_id,
                    "--domain",
                    "learning",
                    "--intent",
                    "definition",
                    "--limit",
                    "1",
                ],
                cwd=Path(__file__).resolve().parents[1],
                env=env,
                text=True,
                capture_output=True,
                check=True,
            )
            payload = json.loads(result.stdout)
            self.assertEqual(len(payload["summary_history"]), 1)
            self.assertIn(memory.memory_id, payload["summary_history"][0]["memory_ids"])

    def test_lattice_emits_native_claims_in_pipeline(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            session.memory_store.store(
                "A governed router emits native claims while it selects a small path for simple queries.",
                gravity_score=0.62,
            )
            result = run_request(session, "How does a governed router work?", persist=False)
            self.assertTrue(result.lattice_claims)
            self.assertTrue(any(claim.claim_type in {"definition_claim", "mechanism_claim"} for claim in result.lattice_claims))

    def test_native_claim_grounding_prefers_support_and_drives_signal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            primary = session.memory_store.store("Claim appears in legal notes and consolidation appears in finance.")
            support = session.memory_store.store(
                "Claim-based consolidation promotes memories that repeatedly support central claims."
            )
            signals = [
                EvidenceSignal(primary.memory_id, "central", 0.8, 0.8, 0.7, 0.8, intent_alignment=0.7, semantic_match=0.7),
                EvidenceSignal(support.memory_id, "support", 0.7, 0.7, 0.7, 0.7, intent_alignment=0.7, semantic_match=0.7),
            ]
            snapshot = SupportSnapshot(primary_evidence=[primary.memory_id], support_evidence=[support.memory_id])
            native_claims = [
                LatticeClaim(
                    "definition_claim",
                    "Claim-based consolidation promotes memories that repeatedly support central claims.",
                    section="definition",
                    memory_ids=[support.memory_id],
                    confidence=0.8,
                )
            ]
            evaluation = evaluate_support_snapshot(
                snapshot,
                signals,
                [primary, support],
                "Respuesta sintetizada desde memoria activa:\nClaim-based consolidation promotes memories that repeatedly support central claims.",
                native_claims=native_claims,
            )
            self.assertTrue(evaluation.native_claim_grounding)
            self.assertEqual(evaluation.native_claim_grounding[0]["winner"], "support")
            context = EvidenceContext(
                status="strong",
                confidence=0.8,
                signals=signals,
                support_snapshot=snapshot,
                intent="definition",
                domain_family="learning",
            )
            plan = CognitivePlan("memory_augmented", 2, "semantic", "basic", "augmented", 100, 100, False)
            report = evaluate_response(
                "What is claim-based consolidation?",
                "Respuesta sintetizada desde memoria activa:\nClaim-based consolidation promotes memories that repeatedly support central claims.",
                plan,
                [primary, support],
                [],
                evidence_context=context,
                native_claims=native_claims,
            )
            adaptation_signals = build_adaptation_signals("What is claim-based consolidation?", context, evaluation, report)
            self.assertTrue(any(signal.reason == "support_won_native_claim" for signal in adaptation_signals))

    def test_conflict_pair_record_is_enriched(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            left = session.memory_store.store("A quotient filter supports membership queries.")
            right = session.memory_store.store("A quotient filter does not support membership queries.")
            for _ in range(2):
                session.adaptation_log.append(
                    {
                        "request_text": "What is a quotient filter?",
                        "evidence_context": {"domain_family": "systems", "intent": "definition"},
                        "signals": [
                            {
                                "action": "flag_conflict",
                                "memory_id_a": left.memory_id,
                                "memory_id_b": right.memory_id,
                                "reason": "opposite_polarity_same_focus",
                                "score": 1.0,
                            }
                        ],
                    }
                )
            summary = session.adaptation_log.compact_feedback()
            pair = summary["conflict_pairs"][0]
            self.assertEqual(pair["status"], "active")
            self.assertIn("systems", pair["related_domains"])
            self.assertIn("definition", pair["related_intents"])
            self.assertTrue(pair["relevance_hints"])
            self.assertEqual(pair["last_query_family"], "systems:definition")

    def test_prism_reports_phase12a_signals(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            memory = session.memory_store.store("A review queue improves human governance.", gravity_score=0.6)
            plan = CognitivePlan("memory_augmented", 2, "semantic", "basic", "augmented", 100, 100, False)
            native_claims = [LatticeClaim("definition_claim", "A review queue improves human governance.", "definition", [memory.memory_id], 0.8)]
            report = evaluate_response(
                "What is a review queue?",
                "Respuesta sintetizada desde memoria activa:\nA review queue improves human governance.",
                plan,
                [memory],
                [],
                native_claims=native_claims,
            )
            self.assertGreaterEqual(report.review_queue_quality, 0.0)
            self.assertGreaterEqual(report.versioned_policy_governance, 0.0)
            self.assertGreaterEqual(report.native_claim_grounding_quality, 0.0)
            self.assertGreaterEqual(report.claim_based_consolidation_readiness, 0.0)


if __name__ == "__main__":
    unittest.main()
