import json
import tempfile
import unittest
from pathlib import Path

from mythos_core.echo.replay_buffer import ReplayBuffer
from mythos_core.habit.compiler import compile_candidate
from mythos_core.habit.detector import collect_candidates
from mythos_core.habit.executor import HabitRegistry
from mythos_core.habit.validator import validate_habit
from mythos_core.lattice.microcircuits import MicrocircuitStore
from mythos_core.rift.memory_store import MemoryStore


class TestDataGuardrails(unittest.TestCase):
    def test_memory_store_skips_corrupt_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = MemoryStore(Path(tmp))
            valid = store.store("AES is a block cipher.", memory_type="semantic")
            (Path(tmp) / "broken.json").write_text("{not-json", encoding="utf-8")
            (Path(tmp) / "wrong-schema.json").write_text(json.dumps({"memory_id": "bad"}), encoding="utf-8")

            items = store.all_items()
            self.assertEqual([item.memory_id for item in items], [valid.memory_id])
            self.assertGreaterEqual(len(store.last_load_errors), 2)

    def test_replay_buffer_skips_empty_and_corrupt_jsonl_rows(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            replay = ReplayBuffer(Path(tmp))
            replay.file_path.write_text(
                "\n"
                + json.dumps({"request_text": "ok"})
                + "\n{not-json\n[]\n",
                encoding="utf-8",
            )

            rows = replay.all()
            self.assertEqual(rows, [{"request_text": "ok"}])
            self.assertGreaterEqual(len(replay.last_load_errors), 2)

    def test_habit_registry_skips_corrupt_habit_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            registry = HabitRegistry(Path(tmp))
            habit = validate_habit(
                compile_candidate(
                    {
                        "trigger_signature": ["mechanism", "stepwise"],
                        "support_count": 3,
                    }
                )
            )
            registry.register(habit)
            (Path(tmp) / "broken.json").write_text("{not-json", encoding="utf-8")

            habits = registry.all()
            self.assertEqual(len(habits), 1)
            self.assertEqual(habits[0].habit_id, habit.habit_id)
            self.assertTrue(registry.last_load_errors)

    def test_habit_detector_skips_corrupt_history_rows(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            history = Path(tmp) / "history.jsonl"
            rows = [
                {"request_text": "Explain AES step by step with example"},
                {"request_text": "Explain RSA step by step with example"},
                {"request_text": "Explain hashing step by step with example"},
            ]
            history.write_text(
                "\n".join(json.dumps(row) for row in rows) + "\n{not-json\n",
                encoding="utf-8",
            )
            errors: list[str] = []

            candidates = collect_candidates(history, min_support=3, errors=errors)
            self.assertTrue(candidates)
            self.assertTrue(errors)

    def test_microcircuit_store_defaults_on_corrupt_runtime_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            patches_file = Path(tmp) / "runtime" / "patches.json"
            store = MicrocircuitStore(patches_file)
            patches_file.write_text("{not-json", encoding="utf-8")

            self.assertEqual(store.load(), [])
            self.assertTrue(store.last_load_errors)
