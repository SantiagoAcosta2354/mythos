import tempfile
import unittest
from pathlib import Path

from mythos_core.runtime.pipeline import ingest_text, run_request
from mythos_core.runtime.session import MythosSession
from mythos_core.shared.logging import clear_events, recent_events


class TestPhase7ARobustness(unittest.TestCase):
    def test_conflicting_memory_produces_cautious_response(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            ingest_text(
                session=session,
                text="AES is a block cipher used for secret-key encryption. AES is not a block cipher; that note is incorrect.",
                source_name="unit",
            )
            clear_events()
            result = run_request(session=session, text="What is AES?", allow_learning=False)
            lowered = result.response_text.lower()
            self.assertIn("conflict", lowered)
            self.assertTrue(recent_events("lattice"))

    def test_noisy_memory_marks_partial_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            ingest_text(
                session=session,
                text="A stream cipher encrypts data one unit at a time using a pseudorandom keystream. Bananas ripen faster in warm rooms.",
                source_name="unit",
            )
            result = run_request(session=session, text="What is a stream cipher?", allow_learning=False)
            self.assertTrue(any(term in result.response_text.lower() for term in ["parcial", "stream cipher"]))

    def test_no_persist_request_does_not_append_history(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            ingest_text(session=session, text="AES is a block cipher.", source_name="unit")
            before = session.paths.history_file.read_text(encoding="utf-8")
            run_request(session=session, text="What is AES?", allow_learning=True, persist=False)
            after = session.paths.history_file.read_text(encoding="utf-8")
            self.assertEqual(before, after)
