import tempfile
import unittest
from pathlib import Path

from mythos_core.runtime.pipeline import ingest_text, run_request
from mythos_core.runtime.session import MythosSession


class TestPhase4Guardrails(unittest.TestCase):
    def test_mechanism_importance_uses_relevant_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            ingest_text(session=session, text="Continual learning is the ability of an AI system to learn new information over time without forgetting previously learned knowledge.", source_name="unit")
            ingest_text(session=session, text="A routing system in AI decides how much computation to spend depending on the complexity of the task.", source_name="unit")
            result = run_request(session=session, text="How does a routing system help an efficient AI?", allow_learning=False)
            lowered = result.response_text.lower()
            self.assertIn("por qué importa", lowered)
            self.assertNotIn("por qué importa: continual learning is", lowered)
            self.assertTrue(any(token in lowered for token in ["computation", "complexity", "cómputo", "cost", "efficient"]))

    def test_comparison_response_mentions_key_difference(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            ingest_text(session=session, text="Secret-key encryption uses the same key for encryption and decryption. It is also called symmetric encryption.", source_name="unit")
            ingest_text(session=session, text="Public-key encryption uses a public key to encrypt and a private key to decrypt. It is also called asymmetric encryption.", source_name="unit")
            result = run_request(session=session, text="Explain the difference between symmetric encryption and asymmetric encryption step by step", allow_learning=False)
            lowered = result.response_text.lower()
            self.assertIn("diferencia clave", lowered)
            self.assertIn("misma clave", lowered)
            self.assertIn("pública", lowered)
