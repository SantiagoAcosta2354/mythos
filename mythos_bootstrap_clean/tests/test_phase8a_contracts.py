import json
import tempfile
import unittest
from pathlib import Path

from mythos_core.lattice.synthesis import assess_evidence
from mythos_core.runtime.pipeline import ingest_text, run_request
from mythos_core.runtime.session import MythosSession
from mythos_core.shared.query_analysis import analyze_query
from mythos_core.shared.types import ContradictionInfo, EvidenceContext, EvidenceSignal


class TestPhase8AContracts(unittest.TestCase):
    def test_evidence_contracts_are_serializable(self) -> None:
        signal = EvidenceSignal(
            memory_id="m1",
            role="central",
            raw_score=0.8,
            score=0.7,
            coverage=0.6,
            target_coverage=1.0,
            out_of_base_suspicion=0.0,
        )
        context = EvidenceContext(
            status="strong",
            confidence=0.8,
            signals=[signal],
            contradiction=ContradictionInfo(),
            out_of_base_suspicion=0.0,
        )
        payload = context.to_dict()
        self.assertEqual(payload["signals"][0]["role"], "central")
        self.assertFalse(payload["contradiction"]["has_conflict"])

    def test_out_of_base_signal_reaches_aion_policy(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            ingest_text(
                session=session,
                text="Bananas, recipes, and weather are unrelated to cryptographic proofs.",
                source_name="noise",
            )
            result = run_request(session=session, text="What is polynomial commitment?", allow_learning=False)
            self.assertIn(session.aion.last_trace["epistemic_policy"], {"cautious", "insufficient_evidence"})
            self.assertGreaterEqual(session.aion.last_trace["out_of_base_suspicion"], 0.0)
            self.assertGreaterEqual(result.report.caution_groundedness, 0.45)

    def test_assessment_context_exposes_contradiction_info(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            ingest_text(session=session, text="AES is a block cipher.", source_name="positive")
            ingest_text(session=session, text="AES is not a block cipher.", source_name="negative")
            memories = session.retriever.retrieve("What is AES?", update_access=False)
            context = assess_evidence(memories, analyze_query("What is AES?")).to_context()
            payload = context.to_dict()
            self.assertTrue(payload["contradiction"]["has_conflict"])
            self.assertGreater(payload["contradiction"]["conflict_strength"], 0)

    def test_debug_retention_keeps_latest_runs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            from mythos_core.shared.logging import clear_events, persist_events, record_event

            debug_dir = Path(tmp) / "debug"
            for index in range(3):
                clear_events()
                record_event("test", "event", index=index)
                persist_events(debug_dir, keep_latest=2, run_id=f"run_{index}")
            files = sorted(path.name for path in debug_dir.glob("*.json"))
            self.assertEqual(len(files), 2)
            self.assertNotIn("run_0.json", files)
