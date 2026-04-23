import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from mythos_core.runtime.session import MythosSession
from mythos_core.shared.evidence import evaluate_support_snapshot
from mythos_core.shared.types import EvidenceSignal, SupportSnapshot


class TestPhase11AMemoryGovernance(unittest.TestCase):
    def _append_feedback(
        self,
        session: MythosSession,
        signals: list[dict[str, object]],
        domain: str = "learning",
        intent: str = "definition",
        query: str = "What is a governed memory?",
    ) -> None:
        session.adaptation_log.append(
            {
                "request_text": query,
                "evidence_context": {
                    "domain_family": domain,
                    "intent": intent,
                },
                "signals": signals,
            }
        )

    def test_inspect_memory_workspace_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            memory = session.memory_store.store(
                "A governed memory keeps scores auditable and reversible.",
                gravity_score=0.52,
                confidence=0.66,
                source_ref="test:governance",
            )
            for _ in range(2):
                self._append_feedback(
                    session,
                    [{"action": "reinforce_memory", "memory_id": memory.memory_id, "reason": "primary", "score": 1.0}],
                )
            session.adaptation_log.compact_feedback()

            env = os.environ.copy()
            env["MYTHOS_ROOT"] = tmp
            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "apps.cli.main",
                    "inspect-adaptation",
                    "--summary",
                    "--candidates",
                    "--memory",
                    "--memory-id",
                    memory.memory_id,
                ],
                cwd=Path(__file__).resolve().parents[1],
                env=env,
                text=True,
                capture_output=True,
                check=True,
            )
            payload = json.loads(result.stdout)
            self.assertTrue(payload["memory"]["found"])
            self.assertEqual(payload["memory"]["source_ref"], "test:governance")
            self.assertIn("gravity_score", payload["memory"]["scores"])
            self.assertEqual(payload["memory"]["summary"]["state"], "promotable")
            self.assertTrue(payload["candidates"]["promotion"])

    def test_conflict_pair_contract_is_formalized_in_summary(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            left = session.memory_store.store("A quotient filter supports compact membership queries.")
            right = session.memory_store.store("A quotient filter does not support membership queries.")
            for _ in range(2):
                self._append_feedback(
                    session,
                    [
                        {
                            "action": "flag_conflict",
                            "memory_id_a": left.memory_id,
                            "memory_id_b": right.memory_id,
                            "reason": "opposite_polarity_same_focus",
                            "score": 1.0,
                        }
                    ],
                    domain="systems",
                    intent="definition",
                )

            summary = session.adaptation_log.compact_feedback()
            pairs = summary["conflict_pairs"]
            self.assertEqual(len(pairs), 1)
            pair = pairs[0]
            self.assertTrue(str(pair["conflict_pair_id"]).startswith("conflict_"))
            self.assertEqual(pair["support_count"], 2)
            self.assertEqual(pair["status"], "active")
            self.assertEqual(pair["domain_family"], "systems")
            self.assertEqual(pair["intent"], "definition")

    def test_batch_consolidation_filters_and_review_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            learning = session.memory_store.store("A reviewable memory supports human-governed consolidation.")
            systems = session.memory_store.store("A scheduler memory describes systems routing.")
            for _ in range(2):
                self._append_feedback(
                    session,
                    [{"action": "reinforce_memory", "memory_id": learning.memory_id, "reason": "primary", "score": 1.0}],
                    domain="learning",
                )
                self._append_feedback(
                    session,
                    [{"action": "reinforce_memory", "memory_id": systems.memory_id, "reason": "primary", "score": 1.0}],
                    domain="systems",
                )

            review = session.adaptation_log.consolidate_memory(
                review_only=True,
                candidate_type="promote",
                domain="learning",
                max_items=1,
            )
            self.assertTrue(review["dry_run"])
            self.assertTrue(review["review_only"])
            self.assertEqual(review["planned"], 1)
            self.assertEqual(review["applied"], 0)
            self.assertEqual(review["events"][0]["memory_id"], learning.memory_id)
            self.assertIn("content_preview", review["events"][0]["review"])

    def test_cli_consolidate_review_only_with_candidate_filter(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            memory = session.memory_store.store("A batch consolidation candidate is safe to review before apply.")
            for _ in range(2):
                self._append_feedback(
                    session,
                    [{"action": "reinforce_memory", "memory_id": memory.memory_id, "reason": "primary", "score": 1.0}],
                    domain="learning",
                )
            session.adaptation_log.compact_feedback()

            env = os.environ.copy()
            env["MYTHOS_ROOT"] = tmp
            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "apps.cli.main",
                    "consolidate-memory",
                    "--review-only",
                    "--candidate-type",
                    "promote",
                    "--domain",
                    "learning",
                    "--max-items",
                    "1",
                ],
                cwd=Path(__file__).resolve().parents[1],
                env=env,
                text=True,
                capture_output=True,
                check=True,
            )
            payload = json.loads(result.stdout)
            self.assertTrue(payload["review_only"])
            self.assertEqual(payload["filters"]["candidate_type"], "promote")
            self.assertEqual(payload["planned"], 1)

    def test_cleanup_consolidation_ledger_retains_latest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            rows = [
                {"event_type": "consolidation", "run_id": "old", "memory_id": "m1", "timestamp": time.time() - 300},
                {"event_type": "consolidation", "run_id": "mid", "memory_id": "m2", "timestamp": time.time() - 200},
                {"event_type": "consolidation", "run_id": "new", "memory_id": "m3", "timestamp": time.time()},
            ]
            session.paths.consolidation_ledger_file.write_text(
                "\n".join(json.dumps(row) for row in rows) + "\n",
                encoding="utf-8",
            )
            cleaned = session.adaptation_log.cleanup_consolidation_ledger(keep_latest=1, dry_run=False)
            retained = [json.loads(line) for line in session.paths.consolidation_ledger_file.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(cleaned["removed"], 2)
            self.assertEqual(len(retained), 1)
            self.assertEqual(retained[0]["run_id"], "new")

    def test_lattice_section_grounding_prefers_support_for_real_section(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            primary = session.memory_store.store("Quotient appears in math notes and filter appears in camera settings.")
            support = session.memory_store.store(
                "A quotient filter is a compact approximate membership data structure. "
                "It helps answer membership queries with compact memory. "
                "A quotient filter can track seen keys."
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
                    "Por que importa: It helps answer membership queries with compact memory.\n"
                    "Ejemplo: A quotient filter can track seen keys."
                ),
            )
            sections = evaluation.lattice_section_grounding
            self.assertIn("definition", sections)
            self.assertIn("importance", sections)
            self.assertGreater(sections["definition"]["support"], sections["definition"]["primary"])
            self.assertEqual(sections["definition"]["winner"], "support")


if __name__ == "__main__":
    unittest.main()
