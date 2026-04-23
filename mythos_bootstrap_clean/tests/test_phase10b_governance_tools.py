import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from mythos_core.runtime.pipeline import run_request
from mythos_core.runtime.session import MythosSession
from mythos_core.shared.evidence import evaluate_support_snapshot
from mythos_core.shared.types import EvidenceSignal, SupportSnapshot


class TestPhase10BGovernanceTools(unittest.TestCase):
    def _add_candidate_feedback(self, session: MythosSession):
        good = session.memory_store.store("A Cuckoo filter is a compact approximate membership structure.", gravity_score=0.50, confidence=0.50)
        bad = session.memory_store.store("A cuckoo clock is a decorative object, not a membership structure.", gravity_score=0.50, confidence=0.50)
        for _ in range(2):
            session.adaptation_log.append(
                {
                    "request_text": "What is a Cuckoo filter?",
                    "signals": [
                        {"action": "reinforce_memory", "memory_id": good.memory_id, "reason": "primary", "score": 1.0},
                        {"action": "degrade_memory", "memory_id": bad.memory_id, "reason": "distractor", "score": 0.35},
                    ],
                }
            )
        return good, bad

    def test_inspect_adaptation_cli_returns_summary_and_candidates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            good, _bad = self._add_candidate_feedback(session)
            session.adaptation_log.compact_feedback()
            env = os.environ.copy()
            env["MYTHOS_ROOT"] = tmp
            result = subprocess.run(
                [sys.executable, "-m", "apps.cli.main", "inspect-adaptation", "--summary", "--candidates", "--memory-id", good.memory_id],
                cwd=Path(__file__).resolve().parents[1],
                env=env,
                text=True,
                capture_output=True,
                check=True,
            )
            payload = json.loads(result.stdout)
            self.assertIn("summary", payload)
            self.assertIn("candidates", payload)
            self.assertTrue(any(item["memory_id"] == good.memory_id for item in payload["candidates"]["promotion"]))

    def test_adaptation_revert_restores_semantic_tags(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            item = session.memory_store.store("AES is a block cipher.", gravity_score=0.50, confidence=0.50)
            item.semantic_tags = ["aes", "cipher", "stable"]
            session.memory_store.update(item)
            for _ in range(2):
                session.adaptation_log.append(
                    {
                        "request_text": "What is AES?",
                        "signals": [{"action": "reinforce_memory", "memory_id": item.memory_id, "reason": "primary", "score": 1.0}],
                    }
                )
            applied = session.adaptation_log.apply_memory_adaptation(min_support=2)
            changed = {memory.memory_id: memory for memory in session.memory_store.all_items()}[item.memory_id]
            self.assertIn("adapted:reinforce", changed.semantic_tags)
            session.adaptation_log.revert_memory_adaptation(run_id=str(applied["run_id"]))
            restored = {memory.memory_id: memory for memory in session.memory_store.all_items()}[item.memory_id]
            self.assertEqual(restored.semantic_tags, ["aes", "cipher", "stable"])

    def test_consolidate_memory_apply_and_revert(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            good, bad = self._add_candidate_feedback(session)
            dry = session.adaptation_log.consolidate_memory(dry_run=True)
            self.assertGreaterEqual(dry["planned"], 2)
            applied = session.adaptation_log.consolidate_memory(dry_run=False)
            memories = {memory.memory_id: memory for memory in session.memory_store.all_items()}
            self.assertIn("consolidated:promote", memories[good.memory_id].semantic_tags)
            self.assertIn("consolidated:degrade", memories[bad.memory_id].semantic_tags)
            reverted = session.adaptation_log.revert_consolidation(run_id=str(applied["run_id"]))
            restored = {memory.memory_id: memory for memory in session.memory_store.all_items()}
            self.assertEqual(reverted["reverted"], applied["applied"])
            self.assertNotIn("consolidated:promote", restored[good.memory_id].semantic_tags)
            self.assertNotIn("consolidated:degrade", restored[bad.memory_id].semantic_tags)

    def test_cli_consolidate_memory_dry_run_shape(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            self._add_candidate_feedback(session)
            session.adaptation_log.compact_feedback()
            env = os.environ.copy()
            env["MYTHOS_ROOT"] = tmp
            result = subprocess.run(
                [sys.executable, "-m", "apps.cli.main", "consolidate-memory", "--dry-run"],
                cwd=Path(__file__).resolve().parents[1],
                env=env,
                text=True,
                capture_output=True,
                check=True,
            )
            payload = json.loads(result.stdout)
            self.assertTrue(payload["dry_run"])
            self.assertGreaterEqual(payload["planned"], 2)

    def test_persistent_conflict_changes_response_discipline(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            watched = session.memory_store.store("AES is a block cipher.", gravity_score=0.55, confidence=0.80)
            session.paths.adaptation_summary_file.write_text(
                json.dumps(
                    {
                        "memory_summary": {
                            watched.memory_id: {"state": "conflict_watch", "conflicts": 3, "net_support": 0}
                        }
                    }
                ),
                encoding="utf-8",
            )
            result = run_request(session, "What is AES?", persist=False)
            self.assertEqual(session.aion.last_trace["epistemic_policy"], "conflict_aware")
            self.assertGreaterEqual(result.report.conflict_response_discipline, 0.9)
            self.assertTrue("conflict" in result.response_text.lower() or "conflicto" in result.response_text.lower())

    def test_phrase_grounding_prefers_support_when_primary_is_vocab_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            primary = session.memory_store.store("Bloom is a garden term and filter appears in a catalog.")
            support = session.memory_store.store("A Bloom filter is a probabilistic set structure.")
            signals = [
                EvidenceSignal(primary.memory_id, "central", 0.8, 0.8, 0.7, 0.8, intent_alignment=0.7, semantic_match=0.7),
                EvidenceSignal(support.memory_id, "support", 0.7, 0.7, 0.7, 0.7, intent_alignment=0.7, semantic_match=0.7),
            ]
            evaluation = evaluate_support_snapshot(
                SupportSnapshot(primary_evidence=[primary.memory_id], support_evidence=[support.memory_id]),
                signals,
                [primary, support],
                "Respuesta sintetizada desde memoria activa:\nA Bloom filter is a probabilistic set structure.",
            )
            self.assertTrue(evaluation.phrase_grounding)
            self.assertGreater(evaluation.section_grounding["support"], evaluation.section_grounding["primary"])
            self.assertTrue(any(row["winner"] == "support" for row in evaluation.phrase_grounding))


if __name__ == "__main__":
    unittest.main()
