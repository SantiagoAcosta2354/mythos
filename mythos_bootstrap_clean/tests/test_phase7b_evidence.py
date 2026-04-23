import tempfile
import unittest
from pathlib import Path

from mythos_core.lattice.synthesis import assess_evidence
from mythos_core.runtime.pipeline import ingest_text, run_request
from mythos_core.runtime.session import MythosSession
from mythos_core.shared.query_analysis import analyze_query


class TestPhase7BEvidence(unittest.TestCase):
    def test_tangential_memory_is_filtered_before_lattice(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            ingest_text(session=session, text="Bananas and recipes are unrelated to real cryptographic ciphers.", source_name="noise")
            result = run_request(session=session, text="What is lattice cipher?", allow_learning=False)
            self.assertLessEqual(len(result.memories), 1)
            self.assertIn("evidence_status", session.aion.last_trace)
            self.assertIn(session.aion.last_trace["epistemic_policy"], {"cautious", "insufficient_evidence"})

    def test_multi_item_contradiction_set_is_exposed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            ingest_text(session=session, text="AES is a block cipher.", source_name="positive")
            ingest_text(session=session, text="AES is not a block cipher.", source_name="negative")
            memories = session.retriever.retrieve("What is AES?", update_access=False)
            assessment = assess_evidence(memories, analyze_query("What is AES?"))
            self.assertEqual(assessment.status, "conflict")
            self.assertTrue(assessment.conflict_pairs)

    def test_lattice_uses_conflict_in_response_and_aion_policy(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            ingest_text(session=session, text="AES is a block cipher.", source_name="positive")
            ingest_text(session=session, text="AES is not a block cipher.", source_name="negative")
            result = run_request(session=session, text="What is AES?", allow_learning=False)
            lowered = result.response_text.lower()
            self.assertIn("conflict", lowered)
            self.assertEqual(session.aion.last_trace["epistemic_policy"], "conflict_aware")
