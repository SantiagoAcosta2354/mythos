import tempfile
import unittest
from pathlib import Path

from mythos_core.rift.memory_store import MemoryStore
from mythos_core.rift.retrieval import Retriever
from mythos_core.runtime.pipeline import ingest_text, run_request
from mythos_core.runtime.session import MythosSession


class TestRift(unittest.TestCase):
    def test_retrieval_prefers_exact_definition(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = MemoryStore(Path(tmp))
            store.store("Continual learning tries to acquire new knowledge without catastrophic forgetting.", memory_type="semantic")
            store.store("Catastrophic forgetting happens when a model learns new information and loses performance on previously learned tasks.", memory_type="semantic")
            retriever = Retriever(store)
            results = retriever.retrieve("What is catastrophic forgetting?", top_k=2)
            self.assertTrue(results)
            self.assertIn("catastrophic forgetting happens", results[0].content.lower())

    def test_retrieval_for_stream_cipher(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = MemoryStore(Path(tmp))
            store.store("AES is a block cipher", memory_type="semantic")
            store.store("A stream cipher uses a keystream", memory_type="semantic")
            retriever = Retriever(store)
            results = retriever.retrieve("What is a stream cipher?", top_k=2)
            self.assertTrue(results)
            self.assertIn("stream", results[0].content.lower())

    def test_retrieval_handles_synonyms_plural_and_hyphen_variants(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = MemoryStore(Path(tmp))
            store.store("Public-key encryption uses a public key to encrypt and a private key to decrypt.", memory_type="semantic")
            store.store("A block cipher encrypts fixed-size blocks of data.", memory_type="semantic")
            retriever = Retriever(store)

            asymmetric = retriever.retrieve("What is asymmetric encryption?", top_k=1)
            self.assertTrue(asymmetric)
            self.assertIn("public key", asymmetric[0].content.lower())

            blocks = retriever.retrieve("What are block ciphers?", top_k=1)
            self.assertTrue(blocks)
            self.assertIn("block cipher", blocks[0].content.lower())

    def test_comparison_retrieval_covers_both_targets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = MemoryStore(Path(tmp))
            store.store("Secret-key encryption uses the same key for encryption and decryption.", memory_type="semantic")
            store.store("Public-key encryption uses a public key to encrypt and a private key to decrypt.", memory_type="semantic")
            retriever = Retriever(store)
            results = retriever.retrieve("Explain the difference between symmetric encryption and asymmetric encryption", top_k=2)
            joined = " ".join(item.content.lower() for item in results)
            self.assertIn("same key", joined)
            self.assertIn("public key", joined)

    def test_comparison_response_mentions_difference(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MythosSession(root=Path(tmp))
            ingest_text(session=session, text="Secret-key encryption uses the same key for encryption and decryption.", source_name="unit")
            ingest_text(session=session, text="Public-key encryption uses a public key to encrypt and a private key to decrypt.", source_name="unit")
            result = run_request(session=session, text="Explain the difference between symmetric encryption and asymmetric encryption step by step", allow_learning=False)
            lowered = result.response_text.lower()
            self.assertIn("diferencia clave", lowered)
            self.assertIn("paso 1", lowered)
