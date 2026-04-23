import tempfile
import unittest
from pathlib import Path

from mythos_core.habit.detector import infer_prompt_signature
from mythos_core.rift.memory_store import MemoryStore
from mythos_core.rift.retrieval import Retriever
from mythos_core.shared.logging import clear_events, recent_events
from mythos_core.shared.query_analysis import expand_phrases, semantic_terms
from mythos_core.shared.semantic_resources import load_semantic_resources


class TestSemanticResources(unittest.TestCase):
    def test_query_analysis_uses_shared_alias_resources(self) -> None:
        resources = load_semantic_resources()
        self.assertIn("public key encryption", resources.phrase_aliases["asymmetric encryption"])
        self.assertIn("public key encryption", expand_phrases(["asymmetric encryption"]))
        self.assertIn("cipher", semantic_terms("ciphers"))

    def test_habit_detector_uses_shared_family_resources(self) -> None:
        signature = infer_prompt_signature("How does routing help reduce compute cost?")
        self.assertIn("family:routing", signature)

    def test_rift_events_are_recorded_centrally(self) -> None:
        clear_events()
        with tempfile.TemporaryDirectory() as tmp:
            store = MemoryStore(Path(tmp))
            store.store("Public-key encryption uses a public key to encrypt and a private key to decrypt.")
            retriever = Retriever(store)
            retriever.retrieve("What is asymmetric encryption?", top_k=1)

        events = recent_events("rift")
        self.assertTrue(events)
        self.assertEqual(events[-1].message, "Retrieved memories")
