import json
import tempfile
import unittest
from pathlib import Path

from mythos_core.runtime.pipeline import ingest_text
from mythos_core.runtime.session import MythosSession
from mythos_core.shared.evidence import evaluate_support_snapshot
from mythos_core.shared.types import EvidenceSignal, SupportSnapshot


class TestPhase9BAdaptationEngine(unittest.TestCase):
    def test_apply_memory_adaptation_updates_scores_and_ledger(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            item = session.memory_store.store(
                "Merkle trees summarize many leaves with a root hash.",
                confidence=0.50,
                gravity_score=0.50,
            )
            for _ in range(2):
                session.adaptation_log.append(
                    {
                        "request_text": "What is a Merkle tree?",
                        "signals": [
                            {
                                "action": "reinforce_memory",
                                "memory_id": item.memory_id,
                                "reason": "primary_evidence_supported_response",
                                "score": 1.0,
                            }
                        ],
                    }
                )

            summary = session.adaptation_log.apply_memory_adaptation(min_support=2)
            updated = {memory.memory_id: memory for memory in session.memory_store.all_items()}[item.memory_id]
            self.assertEqual(summary["applied"], 1)
            self.assertGreater(updated.gravity_score, 0.50)
            self.assertGreater(updated.confidence, 0.50)
            ledger_rows = session.paths.adaptation_ledger_file.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(ledger_rows), 1)

    def test_dry_run_does_not_mutate_memory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            item = session.memory_store.store("A distractor memory about bananas.", confidence=0.50, gravity_score=0.50)
            for _ in range(2):
                session.adaptation_log.append(
                    {
                        "request_text": "What is AES?",
                        "signals": [
                            {
                                "action": "degrade_memory",
                                "memory_id": item.memory_id,
                                "reason": "low_score_distractor",
                                "score": 0.35,
                            }
                        ],
                    }
                )
            summary = session.adaptation_log.apply_memory_adaptation(dry_run=True, min_support=2)
            updated = {memory.memory_id: memory for memory in session.memory_store.all_items()}[item.memory_id]
            self.assertEqual(summary["planned"], 1)
            self.assertEqual(summary["applied"], 0)
            self.assertEqual(updated.gravity_score, 0.50)

    def test_feedback_compaction_writes_summary(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            for index in range(5):
                session.adaptation_log.append({"request_text": str(index), "signals": []})
            summary = session.adaptation_log.compact_feedback(keep_latest=2)
            self.assertEqual(summary["raw_events_before"], 5)
            self.assertEqual(summary["raw_events_after"], 2)
            self.assertTrue(session.paths.adaptation_summary_file.exists())

    def test_primary_scoring_prefers_central_response_support(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            item = session.memory_store.store("AES is a block cipher used for secret-key encryption.")
            signal = EvidenceSignal(
                memory_id=item.memory_id,
                role="central",
                raw_score=0.8,
                score=0.8,
                coverage=0.8,
                target_coverage=1.0,
                intent_alignment=0.9,
                semantic_match=0.8,
            )
            evaluation = evaluate_support_snapshot(
                SupportSnapshot(primary_evidence=[item.memory_id]),
                [signal],
                [item],
                "Respuesta sintetizada desde memoria activa:\nAES is a block cipher used for secret-key encryption.",
            )
            self.assertEqual(evaluation.primary_evidence_quality, "primary_correct")
            self.assertGreaterEqual(evaluation.support_snapshot_quality, 0.7)

    def test_cli_adapt_memory_dry_run_shape(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            import os
            import subprocess
            import sys

            env = os.environ.copy()
            env["MYTHOS_ROOT"] = tmp
            result = subprocess.run(
                [sys.executable, "-m", "apps.cli.main", "adapt-memory", "--dry-run"],
                cwd=Path(__file__).resolve().parents[1],
                env=env,
                text=True,
                capture_output=True,
                check=True,
            )
            payload = json.loads(result.stdout)
            self.assertTrue(payload["dry_run"])
            self.assertIn("planned", payload)


if __name__ == "__main__":
    unittest.main()
