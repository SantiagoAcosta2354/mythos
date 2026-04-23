import unittest

from mythos_core.glyph.compressor import build_glyph_chunks
from mythos_core.glyph.semantic_chunker import chunk_text


class TestGlyph(unittest.TestCase):
    def test_chunk_and_compress(self) -> None:
        text = "AES is a block cipher. It uses secret-key encryption.\n\nStream ciphers use keystreams."
        chunks = chunk_text(text, max_sentences=2)
        self.assertGreaterEqual(len(chunks), 2)
        glyph_chunks = build_glyph_chunks(chunks, source_ref="unit_test")
        self.assertEqual(len(glyph_chunks), len(chunks))
