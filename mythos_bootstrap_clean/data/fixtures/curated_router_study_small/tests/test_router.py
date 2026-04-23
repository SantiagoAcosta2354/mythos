
import unittest

from src.router import classify_request


class TestRouter(unittest.TestCase):
    def test_simple_definition_uses_fast_path(self):
        decision = classify_request("What is a Python variable?")
        self.assertEqual(decision.route, "fast_path")

    def test_rewrite_uses_fast_path(self):
        decision = classify_request("Rewrite this sentence better.")
        self.assertEqual(decision.route, "fast_path")

    def test_ambiguous_short_request_uses_deep_reasoning(self):
        decision = classify_request("Should I refactor this now?")
        self.assertEqual(decision.route, "deep_reasoning")
        self.assertTrue(any("ambiguity:" in reason for reason in decision.reasons))

    def test_comparison_request_uses_deep_reasoning(self):
        decision = classify_request("Compare these two API designs.")
        self.assertEqual(decision.route, "deep_reasoning")

    def test_debug_request_uses_deep_reasoning(self):
        decision = classify_request(
            "My app fails sometimes in production after login."
        )
        self.assertEqual(decision.route, "deep_reasoning")
        self.assertTrue(any("debug:" in reason for reason in decision.reasons))

    def test_high_risk_request_uses_deep_reasoning(self):
        decision = classify_request("Is this financial advice safe to follow?")
        self.assertEqual(decision.route, "deep_reasoning")


if __name__ == "__main__":
    unittest.main()
