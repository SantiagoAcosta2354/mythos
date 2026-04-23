import json
import tempfile
import unittest
from pathlib import Path

from mythos_core.habit.compiler import compile_candidate
from mythos_core.habit.detector import collect_candidates
from mythos_core.habit.executor import HabitRegistry
from mythos_core.habit.validator import validate_habit


class TestHabit(unittest.TestCase):
    def test_habit_compilation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            history = Path(tmp) / "history.jsonl"
            rows = [
                {"request_text": "Explain AES step by step with example"},
                {"request_text": "Explain RSA step by step with example"},
                {"request_text": "Explain hashing step by step with example"},
            ]
            history.write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")
            candidates = collect_candidates(history, min_support=3)
            self.assertTrue(candidates)
            habit = validate_habit(compile_candidate(candidates[0]))
            self.assertTrue(habit.validated)

    def test_similar_habits_share_general_signature_and_do_not_duplicate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            history = Path(tmp) / "history.jsonl"
            rows = [
                {"request_text": "How does a routing system help an efficient AI?"},
                {"request_text": "How does a router help efficient AI work?"},
                {"request_text": "How does routing help reduce compute cost?"},
            ]
            history.write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")
            candidates = collect_candidates(history, min_support=3)
            self.assertEqual(len(candidates), 1)

            registry = HabitRegistry(Path(tmp) / "habits")
            habit = validate_habit(compile_candidate(candidates[0]))
            registry.register(habit)
            registry.register(validate_habit(compile_candidate(candidates[0])))
            self.assertEqual(len(registry.all()), 1)
