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


class TestPhase21BCustomFixtureGovernance(unittest.TestCase):
    def _fixture(self, name: str = "study_bridge_router_small.json") -> Path:
        return Path(__file__).resolve().parents[1] / "data" / "fixtures" / name

    def _seed_small_session(self) -> tuple[Path, MythosSession]:
        root = Path(tempfile.mkdtemp())
        session = MythosSession(root=root)
        result = session.study_engine.seed_study_fixture(
            memory_store=session.memory_store,
            fixture_path=self._fixture(),
            dry_run=False,
        )
        self.assertTrue(result["valid"])
        self.assertEqual(result["applied"], 7)
        return root, session

    def test_seed_study_fixture_accepts_custom_fixture_with_bom(self) -> None:
        root = Path(tempfile.mkdtemp())
        try:
            env = dict(os.environ)
            env["MYTHOS_ROOT"] = str(root)
            completed = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "apps.cli.main",
                    "seed-study-fixture",
                    "--fixture",
                    str(self._fixture()),
                    "--apply",
                ],
                cwd=Path(__file__).resolve().parents[1],
                env=env,
                text=True,
                capture_output=True,
                check=True,
            )
            payload = json.loads(completed.stdout)

            self.assertTrue(payload["valid"])
            self.assertEqual(payload["project"], "curated-router-small")
            self.assertEqual(payload["planned"], 7)
            self.assertEqual(payload["applied"], 7)
            self.assertTrue(list((root / "data" / "rift_store" / "items").glob("*.json")))
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_invalid_custom_fixture_returns_explicit_validation_errors(self) -> None:
        root = Path(tempfile.mkdtemp())
        try:
            env = dict(os.environ)
            env["MYTHOS_ROOT"] = str(root)
            completed = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "apps.cli.main",
                    "seed-study-fixture",
                    "--fixture",
                    str(self._fixture("study_bridge_router_small_invalid.json")),
                    "--dry-run",
                ],
                cwd=Path(__file__).resolve().parents[1],
                env=env,
                text=True,
                capture_output=True,
                check=True,
            )
            payload = json.loads(completed.stdout)
            fields = {row["field"] for row in payload["errors"]}

            self.assertFalse(payload["valid"])
            self.assertEqual(payload["planned"], 0)
            self.assertIn("source_ref", fields)
            self.assertIn("source_subkind", fields)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_disagreement_claim_ids_are_stable_and_grouped(self) -> None:
        ids_by_run = []
        clusters_by_run = []
        for _ in range(2):
            root, session = self._seed_small_session()
            try:
                clear_events()
                result = run_request(
                    session,
                    "Summarize the disagreement between docs, code and tests for ambiguous requests.",
                    persist=True,
                )
                claims = [claim for claim in result.lattice_claims if claim.claim_type == "source_disagreement_claim"]
                ids_by_run.append(sorted(claim.claim_id for claim in claims))
                clusters_by_run.append(
                    sorted(str(claim.provenance.get("conflict_cluster_id", "")) for claim in claims)
                )

                self.assertTrue(claims)
                self.assertTrue(all(claim.claim_id.startswith("source_disagreement_") for claim in claims))
                self.assertTrue(all(claim.provenance.get("conflict_cluster_id") for claim in claims))
                self.assertGreaterEqual(result.report.disagreement_id_stability, 0.85)
                self.assertGreaterEqual(result.report.grouped_conflict_compactness, 0.80)
            finally:
                shutil.rmtree(root, ignore_errors=True)
                clear_events()
        self.assertEqual(ids_by_run[0], ids_by_run[1])
        self.assertEqual(clusters_by_run[0], clusters_by_run[1])

    def test_markdown_report_persistence_source_policy_and_baseline(self) -> None:
        root = Path(tempfile.mkdtemp())
        try:
            env = dict(os.environ)
            env["MYTHOS_ROOT"] = str(root)
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "apps.cli.main",
                    "seed-study-fixture",
                    "--fixture",
                    str(self._fixture()),
                    "--apply",
                ],
                cwd=Path(__file__).resolve().parents[1],
                env=env,
                text=True,
                capture_output=True,
                check=True,
            )
            ask = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "apps.cli.main",
                    "ask",
                    "--text",
                    "Should ambiguous requests always use deep reasoning?",
                    "--debug",
                    "--markdown-report",
                    "--export-markdown-report",
                ],
                cwd=Path(__file__).resolve().parents[1],
                env=env,
                text=True,
                capture_output=True,
                check=True,
            )
            ask_payload = json.loads(ask.stdout)
            self.assertTrue(Path(ask_payload["markdown_report_export"]["path"]).exists())

            validation = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "apps.cli.main",
                    "validate-study-fixture",
                    "--fixture",
                    str(self._fixture()),
                    "--apply",
                    "--markdown-report",
                    "--export-markdown-report",
                    "--write-baseline",
                    "--compare-baseline",
                ],
                cwd=Path(__file__).resolve().parents[1],
                env=env,
                text=True,
                capture_output=True,
                check=True,
            )
            validation_payload = json.loads(validation.stdout)
            self.assertTrue(validation_payload["markdown_report_export"]["applied"])
            self.assertTrue(validation_payload["baseline_comparison"]["written"])

            inspected = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "apps.cli.main",
                    "inspect-study",
                    "--markdown-reports",
                    "--source-ref-policy",
                    "--baseline-comparison",
                    "--custom-fixture-status",
                    "--project",
                    "curated-router-small",
                    "--domain",
                    "systems",
                    "--limit",
                    "20",
                ],
                cwd=Path(__file__).resolve().parents[1],
                env=env,
                text=True,
                capture_output=True,
                check=True,
            )
            inspected_payload = json.loads(inspected.stdout)

            self.assertTrue(inspected_payload["persisted_markdown_reports"])
            self.assertTrue(inspected_payload["project_baseline_summary"]["found"])
            self.assertTrue(inspected_payload["custom_seeded_fixtures"])
            self.assertIn("source_ref_preferences", inspected_payload["source_ref_policy_resolution"])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_source_ref_policy_normative_readme_and_code_test_ranking(self) -> None:
        root, session = self._seed_small_session()
        try:
            inspected = session.study_engine.inspect(
                include_source_ref_policy=True,
                project="curated-router-small",
                domain="systems",
            )
            policy = inspected["source_ref_policy_resolution"]
            self.assertIn("config/router_policy.json", policy["source_ref_preferences"])

            clear_events()
            result = run_request(session, "Should tests or code decide routing for ambiguous requests?", persist=True)
            lowered = result.response_text.lower()
            primary_claim = result.lattice_claims[0]

            self.assertIn(primary_claim.source_subkind, {"test", "code", "docs"})
            self.assertNotEqual(primary_claim.source_subkind, "readme")
            self.assertIn("tests", lowered)
            self.assertIn("code", lowered)
            self.assertGreaterEqual(result.report.source_ref_policy_resolution_quality, 0.70)
            self.assertGreaterEqual(result.report.normative_readme_calibration_quality, 0.80)
            self.assertGreaterEqual(result.report.code_test_conflict_resolution_discipline, 0.80)
            self.assertGreaterEqual(result.report.custom_fixture_seed_operability, 0.85)
        finally:
            shutil.rmtree(root, ignore_errors=True)
            clear_events()

    def test_custom_fixture_end_to_end_ask_and_inspect(self) -> None:
        root = Path(tempfile.mkdtemp())
        try:
            env = dict(os.environ)
            env["MYTHOS_ROOT"] = str(root)
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "apps.cli.main",
                    "seed-study-fixture",
                    "--fixture",
                    str(self._fixture()),
                    "--apply",
                ],
                cwd=Path(__file__).resolve().parents[1],
                env=env,
                text=True,
                capture_output=True,
                check=True,
            )
            ask = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "apps.cli.main",
                    "ask",
                    "--text",
                    "Summarize the disagreement between docs, code and tests for ambiguous requests.",
                    "--debug",
                    "--markdown-report",
                ],
                cwd=Path(__file__).resolve().parents[1],
                env=env,
                text=True,
                capture_output=True,
                check=True,
            )
            ask_payload = json.loads(ask.stdout)
            snippets = ask_payload["debug"]["evidence"][-1]["support_snapshot"]["evidence_snippets"]

            self.assertTrue(ask_payload["memories_used"])
            self.assertTrue(ask_payload["lattice_claims"])
            self.assertTrue(snippets)
            self.assertTrue(ask_payload["retrieval_competition_audit"])

            inspected = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "apps.cli.main",
                    "inspect-study",
                    "--competition-audit",
                    "--support-snapshot-snippets",
                    "--recent-ask-audit",
                    "--disagreement-ids",
                    "--grouped-disagreements",
                    "--custom-fixture-status",
                    "--project",
                    "curated-router-small",
                    "--domain",
                    "systems",
                    "--limit",
                    "20",
                ],
                cwd=Path(__file__).resolve().parents[1],
                env=env,
                text=True,
                capture_output=True,
                check=True,
            )
            inspected_payload = json.loads(inspected.stdout)
            self.assertTrue(inspected_payload["retrieval_competition_audit"])
            self.assertTrue(inspected_payload["support_snapshot_snippets"])
            self.assertTrue(inspected_payload["disagreement_claim_ids"])
            self.assertTrue(inspected_payload["grouped_disagreement_clusters"])
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
