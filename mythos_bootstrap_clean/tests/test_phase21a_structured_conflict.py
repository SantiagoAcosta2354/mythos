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


class TestPhase21AStructuredConflict(unittest.TestCase):
    def _session_with_seeded_fixture(self) -> tuple[Path, MythosSession]:
        root = Path(tempfile.mkdtemp())
        session = MythosSession(root=root)
        fixture = Path(__file__).resolve().parents[1] / "data" / "fixtures" / "study_bridge_phase21a.json"
        result = session.study_engine.seed_study_fixture(
            memory_store=session.memory_store,
            fixture_path=fixture,
            dry_run=False,
        )
        self.assertEqual(result["applied"], 7)
        return root, session

    def test_lattice_claims_include_structured_source_disagreement(self) -> None:
        root, session = self._session_with_seeded_fixture()
        try:
            clear_events()
            result = run_request(
                session,
                "Summarize the disagreement between docs, code and tests for ambiguous requests.",
                persist=True,
            )
            disagreement_claims = [
                claim for claim in result.lattice_claims
                if claim.claim_type == "source_disagreement_claim"
            ]

            self.assertGreaterEqual(len(disagreement_claims), 3)
            for claim in disagreement_claims:
                self.assertTrue(claim.provenance.get("structured_disagreement"))
                self.assertTrue(claim.provenance.get("source_kind"))
                self.assertTrue(claim.provenance.get("stance"))
                self.assertTrue(claim.provenance.get("supporting_memory_ids"))
                self.assertTrue(claim.provenance.get("snippet_refs"))
            self.assertGreaterEqual(result.report.structured_disagreement_quality, 0.85)
        finally:
            shutil.rmtree(root, ignore_errors=True)
            clear_events()

    def test_ask_markdown_report_exposes_snippets_and_competition_audit(self) -> None:
        root = Path(tempfile.mkdtemp())
        fixture = Path(__file__).resolve().parents[1] / "data" / "fixtures" / "study_bridge_phase21a.json"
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
                    str(fixture),
                    "--apply",
                ],
                cwd=Path(__file__).resolve().parents[1],
                env=env,
                text=True,
                capture_output=True,
                check=True,
            )
            completed = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "apps.cli.main",
                    "ask",
                    "--text",
                    "Does the router always use fast path?",
                    "--debug",
                    "--markdown-report",
                ],
                cwd=Path(__file__).resolve().parents[1],
                env=env,
                text=True,
                capture_output=True,
                check=True,
            )
            payload = json.loads(completed.stdout)
            report = payload["markdown_report"]

            self.assertIn("Structured Disagreement", report)
            self.assertIn("Support Snapshot Snippets", report)
            self.assertIn("Competition Audit", report)
            self.assertTrue(payload["retrieval_competition_audit"])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_project_domain_source_policy_and_readme_calibration(self) -> None:
        root, session = self._session_with_seeded_fixture()
        try:
            inspected = session.study_engine.inspect(
                include_source_policy=True,
                project="curated-router",
                domain="systems",
            )
            preference = inspected["effective_source_kind_policy"]["response_primary_preference"]
            source_preference = preference["source_subkind"]

            self.assertGreater(source_preference["test"], source_preference["readme"])
            self.assertIn("project_budget", inspected["effective_source_kind_policy"]["precedence"])

            clear_events()
            result = run_request(session, "Should code or tests decide ambiguous request behavior?", persist=True)
            primary_claim = result.lattice_claims[0]

            self.assertNotEqual(primary_claim.source_subkind, "readme")
            self.assertIn(primary_claim.source_subkind, {"test", "code", "docs"})
            self.assertGreaterEqual(result.report.readme_path_calibration_quality, 0.80)
            self.assertGreaterEqual(result.report.project_source_preference_governance, 0.80)
        finally:
            shutil.rmtree(root, ignore_errors=True)
            clear_events()

    def test_code_vs_tests_conflict_is_handled_with_caution(self) -> None:
        root, session = self._session_with_seeded_fixture()
        try:
            clear_events()
            result = run_request(session, "Should code or tests decide ambiguous request behavior?", persist=True)
            lowered = result.response_text.lower()
            kinds = {
                claim.provenance.get("source_kind")
                for claim in result.lattice_claims
                if claim.claim_type == "source_disagreement_claim"
            }

            self.assertIn("code", lowered)
            self.assertIn("tests", lowered)
            self.assertIn("conflict", lowered)
            self.assertTrue({"code", "test"}.issubset(kinds))
            self.assertGreaterEqual(result.report.code_test_conflict_resolution_discipline, 0.85)
        finally:
            shutil.rmtree(root, ignore_errors=True)
            clear_events()

    def test_validate_study_fixture_cli_end_to_end(self) -> None:
        root = Path(tempfile.mkdtemp())
        fixture = Path(__file__).resolve().parents[1] / "data" / "fixtures" / "study_bridge_phase21a.json"
        try:
            env = dict(os.environ)
            env["MYTHOS_ROOT"] = str(root)
            completed = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "apps.cli.main",
                    "validate-study-fixture",
                    "--fixture",
                    str(fixture),
                    "--dry-run",
                    "--markdown-report",
                ],
                cwd=Path(__file__).resolve().parents[1],
                env=env,
                text=True,
                capture_output=True,
                check=True,
            )
            payload = json.loads(completed.stdout)

            self.assertTrue(payload["dry_run"])
            self.assertEqual(payload["seed"]["applied"], 7)
            self.assertGreaterEqual(payload["audit_summary"]["competition_rows"], 2)
            self.assertGreaterEqual(payload["audit_summary"]["disagreement_claims"], 3)
            self.assertIn("MYTHOS Study Fixture Validation", payload["markdown_report"])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_inspect_and_prism_phase21a_metrics(self) -> None:
        root, session = self._session_with_seeded_fixture()
        try:
            clear_events()
            result = run_request(session, "Should ambiguous requests always use deep reasoning?", persist=True)
            inspected = session.study_engine.inspect(
                include_lattice_disagreement=True,
                include_markdown_conflicts=True,
                include_source_policy=True,
                include_competition_audit=True,
                include_support_snapshot_snippets=True,
                include_recent_ask_audit=True,
                project="curated-router",
                domain="systems",
                limit=20,
            )

            self.assertTrue(inspected["lattice_disagreement_claims"])
            self.assertIn("Structured Disagreement", inspected["markdown_conflict_summary"])
            self.assertTrue(inspected["retrieval_competition_audit"])
            self.assertGreaterEqual(result.report.markdown_conflict_audit_quality, 0.80)
            self.assertGreaterEqual(result.report.end_to_end_validation_operability, 0.80)
        finally:
            shutil.rmtree(root, ignore_errors=True)
            clear_events()


if __name__ == "__main__":
    unittest.main()
