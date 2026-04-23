import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from mythos_core.runtime.pipeline import run_request
from mythos_core.runtime.session import MythosSession
from mythos_core.shared.evidence import evaluate_support_snapshot
from mythos_core.shared.types import CognitivePlan, EvidenceSignal, SupportSnapshot
from mythos_core.prism.evaluator import evaluate_response


class TestPhase11BHumanGovernance(unittest.TestCase):
    def _append_reinforce(self, session: MythosSession, memory_id: str, domain: str = "learning", intent: str = "definition") -> None:
        session.adaptation_log.append(
            {
                "request_text": "What is governed adaptation?",
                "evidence_context": {"domain_family": domain, "intent": intent},
                "signals": [{"action": "reinforce_memory", "memory_id": memory_id, "reason": "primary", "score": 1.0}],
            }
        )

    def test_pretty_memory_inspection_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            memory = session.memory_store.store("A readable memory workspace shows audit context.", gravity_score=0.51, confidence=0.62)
            for _ in range(2):
                self._append_reinforce(session, memory.memory_id)
            session.adaptation_log.compact_feedback()

            env = os.environ.copy()
            env["MYTHOS_ROOT"] = tmp
            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "apps.cli.main",
                    "inspect-adaptation",
                    "--memory",
                    "--memory-id",
                    memory.memory_id,
                    "--view",
                    "pretty",
                ],
                cwd=Path(__file__).resolve().parents[1],
                env=env,
                text=True,
                capture_output=True,
                check=True,
            )
            self.assertIn("MYTHOS memory inspection", result.stdout)
            self.assertIn("gravity/confidence", result.stdout)
            self.assertIn("state: promotable", result.stdout)
            self.assertIn(memory.memory_id, result.stdout)

    def test_consolidation_approve_id_applies_subset(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            approved = session.memory_store.store("Approved memory should consolidate.")
            omitted = session.memory_store.store("Unapproved memory should wait for review.")
            for _ in range(2):
                self._append_reinforce(session, approved.memory_id, domain="learning")
                self._append_reinforce(session, omitted.memory_id, domain="learning")

            result = session.adaptation_log.consolidate_memory(
                dry_run=False,
                candidate_type="promote",
                approved_ids=[approved.memory_id],
            )
            memories = {item.memory_id: item for item in session.memory_store.all_items()}
            self.assertEqual(result["applied"], 1)
            self.assertEqual(result["approved"], 1)
            self.assertTrue(any(row["reason"] == "not_approved" for row in result["omitted"]))
            self.assertIn("consolidated:promote", memories[approved.memory_id].semantic_tags)
            self.assertNotIn("consolidated:promote", memories[omitted.memory_id].semantic_tags)

    def test_domain_intent_limits_constrain_batch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            memories = [session.memory_store.store(f"General candidate {index} is useful.") for index in range(5)]
            for memory in memories:
                for _ in range(2):
                    self._append_reinforce(session, memory.memory_id, domain="general", intent="generic")

            result = session.adaptation_log.consolidate_memory(dry_run=True, candidate_type="promote", max_items=10)
            self.assertLessEqual(result["planned"], 3)
            self.assertTrue(any(row["reason"] in {"domain_batch_limit", "intent_batch_limit"} for row in result["omitted"]))

    def test_adaptation_history_cleanup_retains_latest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            rows = [
                {"event_type": "adjustment", "run_id": "old", "memory_id": "m1", "timestamp": time.time() - 300},
                {"event_type": "adjustment", "run_id": "mid", "memory_id": "m2", "timestamp": time.time() - 200},
                {"event_type": "adjustment", "run_id": "new", "memory_id": "m3", "timestamp": time.time()},
            ]
            session.paths.adaptation_ledger_file.write_text(
                "\n".join(json.dumps(row) for row in rows) + "\n",
                encoding="utf-8",
            )
            session.adaptation_log.summary_history_path.write_text(
                "\n".join(json.dumps(row) for row in rows) + "\n",
                encoding="utf-8",
            )
            result = session.adaptation_log.cleanup_adaptation_history(keep_latest=1, dry_run=False)
            retained = [json.loads(line) for line in session.paths.adaptation_ledger_file.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(result["adaptation_ledger"]["removed"], 2)
            self.assertEqual(len(retained), 1)
            self.assertEqual(retained[0]["run_id"], "new")

    def test_conflict_pair_reaches_policy_and_response(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            left = session.memory_store.store("A quotient filter is an approximate membership data structure.", gravity_score=0.55)
            right = session.memory_store.store("A quotient filter is not an approximate membership data structure.", gravity_score=0.55)
            pair_id = "conflict_testpair"
            for memory in [left, right]:
                memory.semantic_tags = sorted(set(memory.semantic_tags) | {"adaptation:conflict_watch", f"adaptation:conflict_pair:{pair_id}"})
                session.memory_store.update(memory)

            result = run_request(session, "What is a quotient filter?", persist=False)
            self.assertEqual(session.aion.last_trace["epistemic_policy"], "conflict_aware")
            self.assertTrue(session.aion.last_trace["conflict_pairs"])
            self.assertIn("par conflictivo persistente", result.response_text.lower())

    def test_explicit_claim_grounding_prefers_support(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            primary = session.memory_store.store("Quotient appears in arithmetic and filter appears in photography.")
            support = session.memory_store.store(
                "A quotient filter is a compact approximate membership data structure. "
                "It matters because it stores membership evidence compactly."
            )
            signals = [
                EvidenceSignal(primary.memory_id, "central", 0.8, 0.8, 0.7, 0.8, intent_alignment=0.7, semantic_match=0.7),
                EvidenceSignal(support.memory_id, "support", 0.7, 0.7, 0.7, 0.7, intent_alignment=0.7, semantic_match=0.7),
            ]
            evaluation = evaluate_support_snapshot(
                SupportSnapshot(primary_evidence=[primary.memory_id], support_evidence=[support.memory_id]),
                signals,
                [primary, support],
                (
                    "Respuesta sintetizada desde memoria activa:\n"
                    "A quotient filter is a compact approximate membership data structure.\n"
                    "Por que importa: It matters because it stores membership evidence compactly."
                ),
            )
            self.assertTrue(evaluation.explicit_claim_grounding)
            self.assertTrue(any(row["winner"] == "support" for row in evaluation.explicit_claim_grounding))

    def test_prism_reports_phase11b_signals(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            memory = session.memory_store.store("A governed memory is auditable and reversible.", gravity_score=0.6)
            plan = CognitivePlan("memory_augmented", 2, "semantic", "basic", "augmented", 100, 100, False)
            report = evaluate_response(
                "What is a governed memory?",
                "Respuesta sintetizada desde memoria activa:\nA governed memory is auditable and reversible.",
                plan,
                [memory],
                [],
            )
            self.assertGreaterEqual(report.human_review_readiness, 0.0)
            self.assertGreaterEqual(report.adaptation_history_hygiene, 0.0)
            self.assertGreaterEqual(report.explicit_claim_grounding_quality, 0.0)


if __name__ == "__main__":
    unittest.main()
