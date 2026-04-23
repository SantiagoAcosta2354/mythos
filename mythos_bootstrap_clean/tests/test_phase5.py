import tempfile
import unittest
from pathlib import Path

from mythos_core.runtime.pipeline import consolidate_habits, ingest_text, run_request
from mythos_core.runtime.session import MythosSession


class TestPhase5Habits(unittest.TestCase):
    def test_consolidate_habits_creates_validated_habit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            ingest_text(session=session, text="A routing system in AI decides how much computation to spend depending on the complexity of the task.", source_name="unit")
            for _ in range(3):
                run_request(session=session, text="How does a routing system help an efficient AI?", allow_learning=False)
            summary = consolidate_habits(session=session)
            self.assertGreaterEqual(summary["compiled"], 1)
            habits = session.habit_registry.all()
            self.assertTrue(any(habit.validated for habit in habits))

    def test_validated_habit_adds_takeaway_to_mechanism_response(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            ingest_text(session=session, text="A routing system in AI decides how much computation to spend depending on the complexity of the task.", source_name="unit")
            for _ in range(3):
                run_request(session=session, text="How does a routing system help an efficient AI?", allow_learning=False)
            consolidate_habits(session=session)
            result = run_request(session=session, text="How does a routing system help an efficient AI?", allow_learning=False)
            lowered = result.response_text.lower()
            self.assertIn("resumen operativo", lowered)
            self.assertTrue(result.habits)
