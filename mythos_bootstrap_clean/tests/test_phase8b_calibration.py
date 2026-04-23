import os
import tempfile
import time
import unittest
from pathlib import Path

from apps.cli.main import _copy_no_persist_snapshot
from mythos_core.prism.evaluator import evaluate_response
from mythos_core.runtime.pipeline import ingest_text, run_request
from mythos_core.runtime.session import MythosSession
from mythos_core.shared.evidence import calibration_for
from mythos_core.shared.logging import clear_events, persist_events, record_event
from mythos_core.shared.query_analysis import analyze_query
from mythos_core.shared.types import CognitivePlan


class TestPhase8BCalibration(unittest.TestCase):
    def test_intent_and_domain_change_calibration(self) -> None:
        definition = calibration_for(analyze_query("What is stream cipher security?"))
        comparison = calibration_for(analyze_query("Explain the difference between stream cipher and streaming service"))
        generic = calibration_for(analyze_query("Summarize a workflow"))

        self.assertEqual(definition.domain_family, "cryptography")
        self.assertEqual(comparison.intent, "comparison")
        self.assertLess(comparison.out_of_base_threshold, generic.out_of_base_threshold)
        self.assertNotEqual(definition.central_target_floor, comparison.central_target_floor)

    def test_evidence_context_carries_calibration_to_aion(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            ingest_text(session, "A streaming service sends video and is not a cryptographic stream cipher.", "trap")
            run_request(session, "What is stream cipher security?", allow_learning=False)
            trace = session.aion.last_trace
            self.assertIn("calibration", trace)
            self.assertEqual(trace["calibration"]["domain_family"], "cryptography")
            self.assertIn(trace["epistemic_policy"], {"cautious", "insufficient_evidence", "conflict_aware"})

    def test_prism_reports_uncertainty_discipline_signals(self) -> None:
        plan = CognitivePlan(
            route="memory_augmented",
            depth=2,
            memory_mode="semantic",
            habit_mode="basic",
            lattice_mode="augmented",
            budget_tokens=400,
            budget_cpu_ms=300,
            should_learn=False,
        )
        report = evaluate_response(
            query="What is vector commitment batching?",
            response_text="Nota de evidencia: no hay memoria activa suficientemente fuerte; esta respuesta es provisional.",
            plan=plan,
            memories=[],
            habits=[],
        )
        self.assertGreaterEqual(report.caution_groundedness, 0.70)
        self.assertLessEqual(report.unsupported_confidence, 0.20)
        self.assertLessEqual(report.uncertainty_verbosity, 0.85)

    def test_debug_retention_can_cleanup_by_age(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            debug_dir = Path(tmp) / "debug"
            clear_events()
            record_event("test", "old")
            old = persist_events(debug_dir, run_id="old")
            old_path = Path(str(old["path"]))
            old_time = time.time() - 86400
            os.utime(old_path, (old_time, old_time))

            clear_events()
            record_event("test", "new")
            persist_events(debug_dir, run_id="new", max_age_seconds=10)

            files = sorted(path.name for path in debug_dir.glob("*.json"))
            self.assertEqual(files, ["new.json"])

    def test_no_persist_snapshot_limits_rift_items(self) -> None:
        with tempfile.TemporaryDirectory() as source_tmp, tempfile.TemporaryDirectory() as target_tmp:
            source_root = Path(source_tmp)
            items = source_root / "data" / "rift_store" / "items"
            items.mkdir(parents=True)
            for index in range(70):
                path = items / f"mem_{index}.json"
                path.write_text("{}", encoding="utf-8")
                os.utime(path, (time.time() + index, time.time() + index))

            _copy_no_persist_snapshot(source_root, Path(target_tmp))
            copied = list((Path(target_tmp) / "data" / "rift_store" / "items").glob("*.json"))
            self.assertEqual(len(copied), 32)


if __name__ == "__main__":
    unittest.main()
