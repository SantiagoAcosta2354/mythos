import json
import tempfile
import time
import unittest
from pathlib import Path

from apps.cli.main import _copy_no_persist_snapshot
from mythos_core.runtime.adaptation import build_adaptation_signals
from mythos_core.runtime.pipeline import ingest_text, run_request
from mythos_core.runtime.session import MythosSession
from mythos_core.shared.evidence import evaluate_support_snapshot, load_calibration_policy
from mythos_core.shared.query_analysis import analyze_query


class TestPhase9AAdaptation(unittest.TestCase):
    def test_support_snapshot_evaluates_primary_correct(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            ingest_text(session, "Merkle trees summarize many leaves with a root hash.", "good")
            result = run_request(session, "What is a Merkle tree?", allow_learning=False)
            context = session.aion.last_trace
            self.assertIn("epistemic_policy", context)
            self.assertGreaterEqual(result.report.primary_evidence_quality, 0.5)
            self.assertGreaterEqual(result.report.support_snapshot_quality, 0.4)
            actions = {item["action"] for item in result.report.adaptation_recommendations}
            self.assertIn("reinforce_memory", actions)

    def test_adaptation_log_records_conflict_and_out_of_base(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            ingest_text(session, "ChaCha20 is a stream cipher.\n\nChaCha20 is not a stream cipher.", "conflict")
            run_request(session, "What is ChaCha20?", allow_learning=False)

            rows = [
                json.loads(line)
                for line in session.paths.adaptation_file.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            self.assertTrue(rows)
            actions = {signal["action"] for row in rows for signal in row["signals"]}
            self.assertIn("flag_conflict", actions)

    def test_mark_out_of_base_signal_is_available(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            ingest_text(session, "This memory covers routing and cache placement only.", "narrow")
            result = run_request(session, "What is isogeny signature aggregation?", allow_learning=False)
            actions = {item["action"] for item in result.report.adaptation_recommendations}
            self.assertIn("mark_out_of_base", actions)

    def test_used_tangential_is_distinct_from_present(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            ingest_text(session, "A stream cipher encrypts data with a keystream. Bananas are unrelated noise.", "mixed")
            result = run_request(session, "What is a stream cipher?", allow_learning=False)
            self.assertGreaterEqual(result.report.tangential_contamination, result.report.used_tangential_contamination)

    def test_query_scoped_snapshot_prefers_relevant_memory(self) -> None:
        with tempfile.TemporaryDirectory() as source_tmp, tempfile.TemporaryDirectory() as target_tmp:
            source_root = Path(source_tmp)
            items = source_root / "data" / "rift_store" / "items"
            items.mkdir(parents=True)
            for index in range(45):
                content = "Merkle trees summarize leaves." if index == 3 else f"Unrelated weather note {index}."
                path = items / f"mem_{index}.json"
                payload = {"memory_id": f"mem_{index}", "content": content}
                path.write_text(json.dumps(payload), encoding="utf-8")
                old_time = time.time() + index
                path.touch()
                import os

                os.utime(path, (old_time, old_time))

            _copy_no_persist_snapshot(source_root, Path(target_tmp), query="What is a Merkle tree?")
            copied_names = {path.name for path in (Path(target_tmp) / "data" / "rift_store" / "items").glob("*.json")}
            self.assertIn("mem_3.json", copied_names)
            self.assertLessEqual(len(copied_names), 32)

    def test_calibration_policy_fixture_is_versioned(self) -> None:
        policy = load_calibration_policy()
        self.assertIn("version", policy)
        self.assertIn("intents", policy)
        self.assertIn("domains", policy)


if __name__ == "__main__":
    unittest.main()
