import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from mythos_core.runtime.pipeline import run_request
from mythos_core.runtime.session import MythosSession
from mythos_core.shared.logging import clear_events


class TestPhase22AManifestSmoke(unittest.TestCase):
    def _repo(self) -> Path:
        return Path(__file__).resolve().parents[1]

    def _fixture(self, name: str) -> Path:
        return self._repo() / "data" / "fixtures" / name

    def _run_cli(self, root: Path, args: list[str]) -> dict[str, object]:
        env = dict(os.environ)
        env["MYTHOS_ROOT"] = str(root)
        completed = subprocess.run(
            [sys.executable, "-m", "apps.cli.main", *args],
            cwd=self._repo(),
            env=env,
            text=True,
            capture_output=True,
            check=True,
        )
        return json.loads(completed.stdout)

    def test_semantic_schema_accepts_21b_and_rejects_unsupported_version(self) -> None:
        root = Path(tempfile.mkdtemp())
        try:
            valid = self._run_cli(root, ["seed-study-fixture", "--fixture", str(self._fixture("study_bridge_router_small.json")), "--dry-run"])
            invalid = self._run_cli(root, ["seed-study-fixture", "--fixture", str(self._fixture("study_bridge_router_small_invalid.json")), "--dry-run"])

            self.assertTrue(valid["valid"])
            self.assertEqual(valid["validation"]["fixture_schema_version"], "1.0.0")
            self.assertEqual(valid["planned"], 7)
            self.assertFalse(invalid["valid"])
            errors = {row["error"] for row in invalid["errors"]}
            self.assertIn("unsupported_semantic_version", errors)
            self.assertIn("missing_required_field", errors)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_manifest_build_preview_and_invalid_manifest_errors(self) -> None:
        root = Path(tempfile.mkdtemp())
        try:
            valid = self._run_cli(root, ["seed-study-fixture", "--manifest", str(self._fixture("curated_router_study_small_manifest.json")), "--dry-run"])
            invalid = self._run_cli(root, ["seed-study-fixture", "--manifest", str(self._fixture("curated_router_study_small_manifest_invalid.json")), "--dry-run"])

            self.assertTrue(valid["valid"])
            self.assertEqual(valid["manifest_build"]["normalized_summary"]["memory_count"], 6)
            self.assertEqual(valid["planned"], 6)
            self.assertFalse(invalid["valid"])
            fields = {row.get("field") for row in invalid["errors"]}
            self.assertIn("manifest_schema_version", fields)
            self.assertIn("source_subkind", fields)
            self.assertIn("path", fields)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_package_directory_can_be_converted_to_fixture(self) -> None:
        root = Path(tempfile.mkdtemp())
        try:
            package = self._fixture("curated_router_study_small")
            payload = self._run_cli(root, ["seed-study-fixture", "--package-dir", str(package), "--dry-run"])

            self.assertTrue(payload["valid"])
            self.assertGreaterEqual(payload["manifest_build"]["normalized_summary"]["memory_count"], 5)
            self.assertGreaterEqual(payload["planned"], 5)
            self.assertTrue(payload["manifest_build"]["preview_memories"])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_baseline_markdown_and_smoke_validation(self) -> None:
        root = Path(tempfile.mkdtemp())
        try:
            payload = self._run_cli(
                root,
                [
                    "smoke-study-fixture",
                    "--manifest",
                    str(self._fixture("curated_router_study_small_manifest.json")),
                    "--apply",
                    "--markdown-report",
                    "--export-markdown-report",
                    "--write-baseline",
                    "--compare-baseline",
                ],
            )

            comparison = payload["baseline_comparison"]
            self.assertTrue(payload["smoke_validation"]["reproducible"])
            self.assertTrue(comparison["written"])
            self.assertTrue(comparison["markdown_written"])
            self.assertTrue(Path(comparison["markdown_path"]).exists())
            self.assertIn("Study Baseline Comparison", Path(comparison["markdown_path"]).read_text(encoding="utf-8"))
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_recent_ask_audit_filters_winner_or_loser_project(self) -> None:
        root = Path(tempfile.mkdtemp())
        try:
            self._run_cli(root, ["seed-study-fixture", "--fixture", str(self._fixture("study_bridge_phase21a.json")), "--apply"])
            self._run_cli(root, ["seed-study-fixture", "--fixture", str(self._fixture("study_bridge_router_small.json")), "--apply"])
            self._run_cli(root, ["ask", "--text", "Does the router always use fast path?", "--debug", "--markdown-report"])
            inspected = self._run_cli(
                root,
                [
                    "inspect-study",
                    "--recent-ask-audit",
                    "--recent-loser-project",
                    "curated-router-small",
                    "--project",
                    "curated-router-small",
                    "--domain",
                    "systems",
                    "--limit",
                    "20",
                ],
            )

            self.assertTrue(inspected["recent_ask_competition_audit"])
            self.assertEqual(inspected["recent_ask_audit_filters"]["loser_project"], "curated-router-small")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_migrated_clusters_and_prism_metrics(self) -> None:
        root = Path(tempfile.mkdtemp())
        try:
            session = MythosSession(root=root)
            seed = session.study_engine.seed_study_fixture(
                session.memory_store,
                manifest_path=self._fixture("curated_router_study_small_manifest.json"),
                dry_run=False,
            )
            self.assertEqual(seed["applied"], 6)

            clear_events()
            result = run_request(session, "Summarize the disagreement between docs, code and tests for ambiguous requests.", persist=True)
            clusters = session.study_engine.inspect(include_grouped_disagreements=True, include_migrated_clusters=True, project="curated-router-small")

            self.assertTrue(clusters["migrated_cluster_summary"])
            self.assertGreaterEqual(result.report.semantic_fixture_schema_governance, 0.80)
            self.assertGreaterEqual(result.report.manifest_seed_operability, 0.80)
            self.assertGreaterEqual(result.report.package_to_fixture_conversion_quality, 0.80)
            self.assertGreaterEqual(result.report.migrated_cluster_stability, 0.80)
            self.assertGreaterEqual(result.report.smoke_validation_reproducibility, 0.70)
        finally:
            shutil.rmtree(root, ignore_errors=True)
            clear_events()


if __name__ == "__main__":
    unittest.main()
