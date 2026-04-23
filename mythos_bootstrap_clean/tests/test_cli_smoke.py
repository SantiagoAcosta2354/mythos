import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class TestCliSmoke(unittest.TestCase):
    def run_cli(self, root: Path, *args: str) -> dict[str, object]:
        env = os.environ.copy()
        env["MYTHOS_ROOT"] = str(root)
        env["PYTHONIOENCODING"] = "utf-8"
        completed = subprocess.run(
            [sys.executable, "-m", "apps.cli.main", *args],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=env,
        )
        payload = json.loads(completed.stdout)
        self.assertIsInstance(payload, dict)
        return payload

    def test_ingest_and_ask_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ingest = self.run_cli(
                root,
                "ingest",
                "--text",
                "AES is a block cipher. It uses secret-key encryption.",
            )
            self.assertGreaterEqual(ingest["chunk_count"], 1)
            self.assertGreaterEqual(ingest["memory_items_created"], 1)

            answer = self.run_cli(root, "ask", "--text", "Explain AES step by step")
            self.assertTrue(answer["response"])
            self.assertIn("plan", answer)
            self.assertIn("report", answer)
            self.assertIsInstance(answer["memories_used"], list)

            debug_answer = self.run_cli(root, "ask", "--text", "What is AES?", "--debug")
            self.assertIn("debug", debug_answer)
            self.assertIn("aion", debug_answer["debug"])
            self.assertIn("rift", debug_answer["debug"])
            self.assertTrue(debug_answer["debug"]["aion"]["reasons"])

    def test_hardware_cli_does_not_initialize_runtime_tree(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            hardware = self.run_cli(root, "hardware")
            self.assertIn("python_version", hardware)
            self.assertFalse((root / "data").exists())

    def test_benchmark_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            summary = self.run_cli(Path(tmp), "benchmark")
            self.assertGreaterEqual(len(summary["benchmarks"]), 11)
            self.assertGreater(summary["average_wis"], 0)
            self.assertIn("definition", summary["categories"])
            self.assertIn("comparison", summary["categories"])
            self.assertIn("mechanism", summary["categories"])
            self.assertIn("regressions", summary)
            for case in summary["benchmarks"]:
                self.assertIn("case_id", case)
                self.assertIn("floor", case)
                self.assertIn("retrieval_floor", case)
                self.assertIn("response_floor", case)
                self.assertIn("metric_passed", case)
                self.assertIn("passed", case)
            self.assertIn("metric_failures", summary["regressions"])
            self.assertTrue(summary["passed_regression_floor"])
            root_items = list((Path(tmp) / "data" / "rift_store" / "items").glob("*.json"))
            self.assertEqual(root_items, [])

    def test_benchmark_debug_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            summary = self.run_cli(Path(tmp), "benchmark", "--debug")
            self.assertTrue(summary["benchmarks"])
            self.assertIn("debug", summary["benchmarks"][0])
            self.assertIn("aion", summary["benchmarks"][0]["debug"])

    def test_debug_file_is_explicitly_persisted(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            debug_file = root / "debug" / "events.json"
            debug_file.parent.mkdir(parents=True)
            self.run_cli(root, "ingest", "--text", "AES is a block cipher.")
            answer = self.run_cli(
                root,
                "ask",
                "--text",
                "What is AES?",
                "--debug",
                "--debug-file",
                str(debug_file),
            )
            self.assertIn("debug_events_file", answer)
            self.assertTrue(debug_file.exists())
            payload = json.loads(debug_file.read_text(encoding="utf-8"))
            self.assertIn("run_id", payload)
            self.assertTrue(payload["events"])

    def test_debug_file_directory_uses_run_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            debug_dir = root / "debug-runs"
            self.run_cli(root, "benchmark", "--debug", "--debug-file", str(debug_dir))
            files = list(debug_dir.glob("*.json"))
            self.assertEqual(len(files), 1)
            payload = json.loads(files[0].read_text(encoding="utf-8"))
            self.assertIn("run_id", payload)

    def test_ingest_dry_run_and_ask_no_persist(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dry = self.run_cli(root, "ingest", "--text", "AES is a block cipher.", "--dry-run", "--debug")
            self.assertTrue(dry["dry_run"])
            self.assertEqual(dry["memory_items_created"], 0)
            self.assertFalse(list((root / "data" / "rift_store" / "items").glob("*.json")))

            self.run_cli(root, "ingest", "--text", "AES is a block cipher.")
            before_history = (root / "data" / "runtime" / "history.jsonl").read_text(encoding="utf-8")
            answer = self.run_cli(root, "ask", "--text", "What is AES?", "--no-persist", "--debug")
            after_history = (root / "data" / "runtime" / "history.jsonl").read_text(encoding="utf-8")
            self.assertFalse(answer["persisted"])
            self.assertEqual(before_history, after_history)

    def test_ask_no_persist_on_empty_root_leaves_no_runtime_tree(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            answer = self.run_cli(root, "ask", "--text", "Say hello", "--no-persist")
            self.assertFalse(answer["persisted"])
            self.assertFalse((root / "data").exists())

    def test_consolidate_and_list_habits_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.run_cli(
                root,
                "ingest",
                "--text",
                "A routing system in AI decides how much computation to spend depending on the complexity of the task.",
            )
            for _ in range(3):
                self.run_cli(root, "ask", "--text", "How does a routing system help an efficient AI?")

            summary = self.run_cli(root, "consolidate-habits")
            self.assertGreaterEqual(summary["compiled"], 1)

            listed = self.run_cli(root, "list-habits")
            self.assertGreaterEqual(listed["count"], 1)
            self.assertTrue(listed["habits"])
