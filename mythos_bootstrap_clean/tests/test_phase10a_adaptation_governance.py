import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from mythos_core.runtime.session import MythosSession
from mythos_core.shared.evidence import evaluate_support_snapshot
from mythos_core.shared.logging import clear_events, recent_events
from mythos_core.shared.types import EvidenceSignal, SupportSnapshot


class TestPhase10AAdaptationGovernance(unittest.TestCase):
    def test_revert_restores_memory_scores_from_ledger(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            item = session.memory_store.store("Bloom filters answer set membership approximately.", confidence=0.50, gravity_score=0.50)
            for _ in range(2):
                session.adaptation_log.append(
                    {
                        "request_text": "What is a Bloom filter?",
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

            applied = session.adaptation_log.apply_memory_adaptation(min_support=2)
            changed = {memory.memory_id: memory for memory in session.memory_store.all_items()}[item.memory_id]
            self.assertGreater(changed.gravity_score, 0.50)

            reverted = session.adaptation_log.revert_memory_adaptation(run_id=str(applied["run_id"]))
            restored = {memory.memory_id: memory for memory in session.memory_store.all_items()}[item.memory_id]
            self.assertEqual(reverted["reverted"], 1)
            self.assertEqual(restored.gravity_score, 0.50)
            self.assertEqual(restored.confidence, 0.50)
            ledger = [json.loads(line) for line in session.paths.adaptation_ledger_file.read_text(encoding="utf-8").splitlines()]
            self.assertTrue(any(row.get("event_type") == "revert" for row in ledger))

    def test_summary_exposes_candidates_by_memory_and_query(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            good = session.memory_store.store("A Bloom filter is a probabilistic set structure.")
            bad = session.memory_store.store("A bloom flower is a garden plant.")
            conflict = session.memory_store.store("Counting Bloom filters support deletion.")
            for _ in range(2):
                session.adaptation_log.append(
                    {
                        "request_text": "What is a Bloom filter?",
                        "signals": [
                            {"action": "reinforce_memory", "memory_id": good.memory_id, "reason": "primary", "score": 1.0},
                            {"action": "degrade_memory", "memory_id": bad.memory_id, "reason": "distractor", "score": 0.35},
                            {
                                "action": "flag_conflict",
                                "memory_id_a": conflict.memory_id,
                                "memory_id_b": bad.memory_id,
                                "reason": "opposite_polarity_same_focus",
                                "score": 1.0,
                            },
                            {"action": "mark_out_of_base", "query": "What is unknown?", "reason": "weak", "score": 1.0},
                        ],
                    }
                )
            summary = session.adaptation_log.compact_feedback()
            self.assertIn(good.memory_id, summary["memory_summary"])
            self.assertTrue(any(item["memory_id"] == good.memory_id for item in summary["memory_promotion_candidates"]))
            self.assertTrue(any(item["memory_id"] == bad.memory_id for item in summary["memory_degradation_candidates"]))
            self.assertTrue(any(item["memory_id"] == conflict.memory_id for item in summary["memory_conflict_watchlist"]))
            self.assertEqual(summary["query_summary"]["What is unknown?"]["state"], "needs_memory")

    def test_conflict_watchlist_penalizes_retrieval_conservatively(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            conflicted = session.memory_store.store("AES is a block cipher.", confidence=0.80, gravity_score=0.55)
            clean = session.memory_store.store("AES is a block cipher.", confidence=0.80, gravity_score=0.55)
            session.paths.adaptation_summary_file.write_text(
                json.dumps(
                    {
                        "memory_summary": {
                            conflicted.memory_id: {
                                "state": "conflict_watch",
                                "conflicts": 3,
                                "net_support": 0,
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )
            clear_events()
            scored = session.retriever.retrieve_scored("What is AES?", top_k=2, update_access=False)
            self.assertEqual(scored[0][0].memory_id, clean.memory_id)
            rift_events = recent_events("rift")
            self.assertTrue(rift_events)
            self.assertTrue(rift_events[-1].details["adaptation_influences"])

    def test_grounding_by_section_rejects_vocabulary_only_primary(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            primary = session.memory_store.store("Bloom is a garden flower and the word filter appears in a catalog.")
            signal = EvidenceSignal(
                memory_id=primary.memory_id,
                role="central",
                raw_score=0.8,
                score=0.8,
                coverage=0.7,
                target_coverage=0.8,
                intent_alignment=0.7,
                semantic_match=0.7,
            )
            evaluation = evaluate_support_snapshot(
                SupportSnapshot(primary_evidence=[primary.memory_id]),
                [signal],
                [primary],
                "Respuesta sintetizada desde memoria activa:\nA Bloom filter is a probabilistic set structure.",
            )
            self.assertNotEqual(evaluation.primary_evidence_quality, "primary_correct")
            self.assertLess(evaluation.section_grounding["primary"], 0.45)

    def test_cli_last_run_revert_dry_run_shape(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env = os.environ.copy()
            env["MYTHOS_ROOT"] = tmp
            result = subprocess.run(
                [sys.executable, "-m", "apps.cli.main", "adapt-memory", "--last-run-revert", "--dry-run"],
                cwd=Path(__file__).resolve().parents[1],
                env=env,
                text=True,
                capture_output=True,
                check=True,
            )
            payload = json.loads(result.stdout)
            self.assertTrue(payload["dry_run"])
            self.assertIn("reverted", payload)


if __name__ == "__main__":
    unittest.main()
