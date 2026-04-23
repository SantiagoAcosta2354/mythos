import tempfile
import unittest
from pathlib import Path

from mythos_core.runtime.pipeline import ingest_text, run_request
from mythos_core.runtime.session import MythosSession


class TestPipeline(unittest.TestCase):
    def test_ingest_and_ask(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            ingest_text(session=session, text="AES is a block cipher. It uses secret-key encryption.", source_name="unit")
            result = run_request(session=session, text="Explain AES step by step", allow_learning=True, budget_hint="balanced")
            self.assertTrue(result.response_text)
            self.assertGreaterEqual(result.report.final_wis, 0.0)

    def test_exact_definition_survives_related_memory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            ingest_text(session=session, text="Continual learning tries to acquire new knowledge without catastrophic forgetting.", source_name="unit")
            ingest_text(session=session, text="Catastrophic forgetting happens when a model learns new information and loses performance on previously learned tasks.", source_name="unit")
            result = run_request(session=session, text="What is catastrophic forgetting?", allow_learning=False, budget_hint="balanced")
            self.assertIn("catastrophic forgetting", result.response_text.lower())
            self.assertIn("loses performance", result.response_text.lower())

    def test_mechanism_query_synthesizes_explanation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            ingest_text(session=session, text="A routing system in AI decides how much computation to spend depending on the complexity of the task.", source_name="unit")
            result = run_request(session=session, text="How does a routing system help an efficient AI?", allow_learning=False, budget_hint="balanced")
            lowered = result.response_text.lower()
            self.assertIn("por qué importa", lowered)
            self.assertIn("paso 1", lowered)
