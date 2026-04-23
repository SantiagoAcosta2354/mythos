import unittest

from mythos_core.aion.orchestrator import AIONOrchestrator
from mythos_core.shared.types import CognitiveRequest


class TestAION(unittest.TestCase):
    def test_memory_augmented_route(self) -> None:
        orchestrator = AIONOrchestrator()
        request = CognitiveRequest(request_id="1", text="Remember what we said earlier about AES?", allow_learning=False)
        plan = orchestrator.create_plan(request)
        self.assertIn(plan.route, {"memory_augmented", "deep_reasoning", "learn_and_answer"})
        self.assertNotEqual(plan.memory_mode, "none")

    def test_definition_queries_use_memory(self) -> None:
        orchestrator = AIONOrchestrator()
        request = CognitiveRequest(request_id="2", text="What is catastrophic forgetting?", allow_learning=False)
        plan = orchestrator.create_plan(request)
        self.assertEqual(plan.route, "memory_augmented")
        self.assertNotEqual(plan.memory_mode, "none")

    def test_mechanism_queries_use_memory(self) -> None:
        orchestrator = AIONOrchestrator()
        request = CognitiveRequest(request_id="3", text="How does a routing system help an efficient AI?", allow_learning=False)
        plan = orchestrator.create_plan(request)
        self.assertEqual(plan.route, "memory_augmented")
        self.assertNotEqual(plan.memory_mode, "none")

    def test_route_families_are_explicit(self) -> None:
        cases = [
            ("What is catastrophic forgetting?", "memory_augmented", "semantic+episodic", "augmented", False),
            (
                "Explain the difference between symmetric encryption and asymmetric encryption step by step",
                "memory_augmented",
                "semantic+episodic",
                "resonance",
                False,
            ),
            ("How does a routing system help an efficient AI?", "memory_augmented", "semantic+episodic", "augmented", False),
            ("Explain AES step by step", "memory_augmented", "semantic+episodic", "augmented", False),
            ("Say hello", "reflex", "none", "pattern", False),
        ]
        for index, (text, route, memory_mode, lattice_mode, should_learn) in enumerate(cases, start=10):
            with self.subTest(text=text):
                orchestrator = AIONOrchestrator()
                plan = orchestrator.create_plan(
                    CognitiveRequest(request_id=str(index), text=text, allow_learning=False)
                )
                self.assertEqual(plan.route, route)
                self.assertEqual(plan.memory_mode, memory_mode)
                self.assertEqual(plan.lattice_mode, lattice_mode)
                self.assertEqual(plan.should_learn, should_learn)
                self.assertEqual(orchestrator.last_trace["route"], route)
                self.assertTrue(orchestrator.last_trace["reasons"])
