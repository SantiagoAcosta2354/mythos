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


class TestPhase22BSchemaSectionsCi(unittest.TestCase):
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

    def test_schema_docs_and_explicit_migration_behavior(self) -> None:
        root = Path(tempfile.mkdtemp())
        try:
            session = MythosSession(root=root)
            contract = session.study_engine.fixture_schema_contract()
            docs_path = Path(str(contract["docs_path"]))
            self.assertTrue(docs_path.exists())
            docs_text = docs_path.read_text(encoding="utf-8")
            self.assertIn("MYTHOS Study Custom Schema", docs_text)
            self.assertIn("1.0.0", docs_text)
            self.assertIn("1.1.0", docs_text)

            legacy = self._run_cli(
                root,
                ["seed-study-fixture", "--manifest", str(self._fixture("curated_router_study_small_manifest.yaml")), "--dry-run"],
            )
            future = self._run_cli(
                root,
                ["seed-study-fixture", "--fixture", str(self._fixture("study_bridge_router_small_future.json")), "--dry-run"],
            )

            self.assertTrue(legacy["valid"])
            self.assertEqual(legacy["validation"]["fixture_schema_version"], "1.0.0")
            compat = legacy["manifest_build"]["compatibility_summary"]
            self.assertEqual(compat["raw_version"], "1.0")
            self.assertEqual(compat["normalized_version"], "1.0.0")
            self.assertFalse(future["valid"])
            errors = {row.get("error") for row in future["errors"] if isinstance(row, dict)}
            self.assertIn("future_semantic_version_not_supported_yet", errors)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_yaml_manifest_valid_and_invalid(self) -> None:
        root = Path(tempfile.mkdtemp())
        try:
            valid = self._run_cli(
                root,
                [
                    "seed-study-fixture",
                    "--manifest",
                    str(self._fixture("curated_router_study_small_manifest.yaml")),
                    "--section-aware",
                    "--dry-run",
                ],
            )
            invalid = self._run_cli(
                root,
                [
                    "seed-study-fixture",
                    "--manifest",
                    str(self._fixture("curated_router_study_small_manifest_invalid.yaml")),
                    "--dry-run",
                ],
            )

            self.assertTrue(valid["valid"])
            self.assertGreater(valid["planned"], 3)
            self.assertTrue(valid["manifest_build"]["normalized_summary"]["section_aware"])
            self.assertFalse(invalid["valid"])
            errors = {row.get("error") for row in invalid["errors"] if isinstance(row, dict)}
            self.assertTrue(any("invalid_simple_yaml_manifest" in str(item) for item in errors))
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_section_aware_build_and_metadata(self) -> None:
        root = Path(tempfile.mkdtemp())
        try:
            seeded = self._run_cli(
                root,
                [
                    "seed-study-fixture",
                    "--manifest",
                    str(self._fixture("curated_router_study_small_manifest.json")),
                    "--section-aware",
                    "--apply",
                ],
            )
            self.assertTrue(seeded["valid"])
            self.assertGreater(seeded["applied"], 6)
            metadata_rows = [row for row in seeded["memories"] if isinstance(row, dict)]
            self.assertTrue(any((row.get("metadata", {}) if isinstance(row.get("metadata", {}), dict) else {}).get("section_title") for row in metadata_rows))

            inspected = self._run_cli(
                root,
                [
                    "inspect-study",
                    "--section-memories",
                    "--manifest-summary",
                    "--project",
                    "curated-router-small",
                    "--limit",
                    "20",
                ],
            )
            self.assertTrue(inspected["section_derived_memories"])
            first = inspected["section_derived_memories"][0]
            self.assertIn("section_title", first)
            self.assertIn("snippet_preview", first)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_baseline_markdown_v2_and_smoke_ci_output(self) -> None:
        root = Path(tempfile.mkdtemp())
        try:
            payload = self._run_cli(
                root,
                [
                    "validate-study-fixture",
                    "--manifest",
                    str(self._fixture("curated_router_study_small_manifest.json")),
                    "--section-aware",
                    "--apply",
                    "--markdown-report",
                    "--export-markdown-report",
                    "--write-baseline",
                    "--compare-baseline",
                ],
            )
            comparison = payload["baseline_comparison"]
            self.assertTrue(comparison["markdown_written"])
            markdown = Path(comparison["markdown_path"]).read_text(encoding="utf-8")
            self.assertIn("Study Baseline Comparison v2", markdown)
            self.assertIn("| Query | Memories |", markdown)
            self.assertIn("Report References", markdown)

            ci_payload = self._run_cli(
                root,
                [
                    "smoke-study-fixture",
                    "--manifest",
                    str(self._fixture("curated_router_study_small_manifest.json")),
                    "--section-aware",
                    "--dry-run",
                    "--markdown-report",
                    "--compare-baseline",
                    "--ci-output",
                ],
            )
            self.assertIn("passed", ci_payload)
            self.assertIn("primary_failure_code", ci_payload)
            self.assertIn("query_summary", ci_payload)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_failure_taxonomy_and_inspect_views(self) -> None:
        root = Path(tempfile.mkdtemp())
        try:
            invalid = self._run_cli(
                root,
                [
                    "smoke-study-fixture",
                    "--manifest",
                    str(self._fixture("curated_router_study_small_manifest_invalid.yaml")),
                    "--dry-run",
                ],
            )
            self.assertIn("failure_taxonomy", invalid)
            self.assertIn("failure_codes", invalid)
            self.assertIn("manifest_invalid", invalid["failure_codes"])

            self._run_cli(
                root,
                [
                    "validate-study-fixture",
                    "--manifest",
                    str(self._fixture("curated_router_study_small_manifest.json")),
                    "--section-aware",
                    "--apply",
                    "--markdown-report",
                    "--export-markdown-report",
                    "--write-baseline",
                    "--compare-baseline",
                ],
            )
            inspect = self._run_cli(
                root,
                [
                    "inspect-study",
                    "--fixture-schema",
                    "--schema-migrations",
                    "--fixture-compatibility",
                    "--migration-warnings",
                    "--baseline-markdown-v2",
                    "--smoke-summary",
                    "--project",
                    "curated-router-small",
                    "--limit",
                    "20",
                ],
            )
            self.assertIn("schema_migration_summary", inspect)
            self.assertIn("fixture_manifest_compatibility_summary", inspect)
            self.assertIn("baseline_markdown_v2_reference", inspect)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_curated_router_small_manifest_and_prism_phase22b_metrics(self) -> None:
        root = Path(tempfile.mkdtemp())
        try:
            self._run_cli(root, ["seed-study-fixture", "--fixture", str(self._fixture("study_bridge_router_small.json")), "--apply"])
            self._run_cli(
                root,
                [
                    "seed-study-fixture",
                    "--manifest",
                    str(self._fixture("curated_router_study_small_manifest.json")),
                    "--section-aware",
                    "--apply",
                ],
            )
            inspected = self._run_cli(root, ["inspect-study", "--seeded-fixtures", "--project", "curated-router-small", "--limit", "20"])
            self.assertTrue(inspected["seeded_study_fixtures"])
            self.assertGreaterEqual(len(inspected["seeded_study_fixtures"]), 1)

            self._run_cli(
                root,
                [
                    "validate-study-fixture",
                    "--manifest",
                    str(self._fixture("curated_router_study_small_manifest.yaml")),
                    "--section-aware",
                    "--apply",
                    "--markdown-report",
                    "--export-markdown-report",
                    "--write-baseline",
                    "--compare-baseline",
                ],
            )

            session = MythosSession(root=root)
            clear_events()
            result = run_request(session, "Summarize the disagreement between docs, code and tests for ambiguous requests.", persist=True)

            self.assertGreaterEqual(result.report.schema_documentation_readiness, 0.80)
            self.assertGreaterEqual(result.report.explicit_schema_migration_quality, 0.80)
            self.assertGreaterEqual(result.report.yaml_manifest_operability, 0.70)
            self.assertGreaterEqual(result.report.section_aware_memory_build_quality, 0.80)
            self.assertGreaterEqual(result.report.derived_memory_metadata_quality, 0.75)
            self.assertGreaterEqual(result.report.baseline_markdown_readability, 0.80)
            self.assertGreaterEqual(result.report.smoke_ci_signal_quality, 0.70)
            self.assertGreaterEqual(result.report.validation_failure_taxonomy_quality, 0.75)
        finally:
            shutil.rmtree(root, ignore_errors=True)
            clear_events()


if __name__ == "__main__":
    unittest.main()
