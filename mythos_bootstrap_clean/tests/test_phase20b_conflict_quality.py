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
from mythos_core.shared.json_io import iter_jsonl
from mythos_core.shared.logging import clear_events, recent_events


class TestPhase20BConflictQuality(unittest.TestCase):
    def _session_with_seeded_fixture(self) -> tuple[Path, MythosSession]:
        root = Path(tempfile.mkdtemp())
        session = MythosSession(root=root)
        fixture = Path(__file__).resolve().parents[1] / "data" / "fixtures" / "study_bridge_phase20b.json"
        result = session.study_engine.seed_study_fixture(
            memory_store=session.memory_store,
            fixture_path=fixture,
            dry_run=False,
        )
        self.assertEqual(result["applied"], 5)
        return root, session

    def test_primary_evidence_prefers_operational_sources_over_readme(self) -> None:
        root, session = self._session_with_seeded_fixture()
        try:
            clear_events()
            result = run_request(session, "Should ambiguous requests always use deep reasoning?", persist=True)

            self.assertTrue(result.lattice_claims)
            primary_claim = result.lattice_claims[0]
            self.assertNotEqual(primary_claim.source_subkind, "readme")
            self.assertIn(primary_claim.source_subkind, {"code", "test", "docs", ""})
            self.assertGreaterEqual(result.report.primary_evidence_selection_quality, 0.75)
        finally:
            shutil.rmtree(root, ignore_errors=True)
            clear_events()

    def test_source_kind_disagreement_is_explicit_and_useful(self) -> None:
        root, session = self._session_with_seeded_fixture()
        try:
            clear_events()
            result = run_request(
                session,
                "Summarize the disagreement between docs, code and tests for ambiguous requests.",
                persist=True,
            )
            lowered = result.response_text.lower()

            self.assertIn("docs say", lowered)
            self.assertIn("code suggests", lowered)
            self.assertIn("tests indicate", lowered)
            self.assertIn("fuente actualmente mas fuerte", lowered)
            self.assertGreaterEqual(result.report.source_kind_disagreement_clarity, 0.80)
            self.assertGreaterEqual(result.report.conflict_explanation_quality, 0.80)
        finally:
            shutil.rmtree(root, ignore_errors=True)
            clear_events()

    def test_support_snapshot_snippets_and_replay_audit_are_exposed(self) -> None:
        root, session = self._session_with_seeded_fixture()
        try:
            clear_events()
            result = run_request(session, "Does the router always use fast path?", persist=True)
            evidence = recent_events("lattice")[-1].details
            snippets = evidence["support_snapshot"]["evidence_snippets"]
            replay_rows = list(iter_jsonl(root / "data" / "replay" / "replay.jsonl"))

            self.assertTrue(result.retrieval_competition_audit)
            self.assertTrue(snippets)
            self.assertTrue(all(row.get("snippet") for row in snippets))
            self.assertTrue(replay_rows[-1]["retrieval_competition_audit"])
            self.assertGreaterEqual(result.report.ask_competition_audit_exposure, 0.80)
            self.assertGreaterEqual(result.report.support_snapshot_snippet_quality, 0.80)
        finally:
            shutil.rmtree(root, ignore_errors=True)
            clear_events()

    def test_inspect_study_shows_seeded_fixture_snippets_and_recent_ask_audit(self) -> None:
        root, session = self._session_with_seeded_fixture()
        try:
            clear_events()
            run_request(session, "Should ambiguous requests always use deep reasoning?", persist=True)
            inspected = session.study_engine.inspect(
                include_seeded_fixtures=True,
                include_support_snapshot_snippets=True,
                include_recent_ask_audit=True,
                include_competition_audit=True,
                project="curated-router",
                limit=20,
            )

            self.assertTrue(inspected["seeded_study_fixtures"])
            self.assertTrue(inspected["support_snapshot_snippets"])
            self.assertTrue(inspected["recent_ask_competition_audit"])
            self.assertTrue(inspected["retrieval_competition_audit"])
        finally:
            shutil.rmtree(root, ignore_errors=True)
            clear_events()

    def test_cli_seed_study_fixture_supports_temp_root(self) -> None:
        root = Path(tempfile.mkdtemp())
        fixture = Path(__file__).resolve().parents[1] / "data" / "fixtures" / "study_bridge_phase20b.json"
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
                    str(fixture),
                    "--apply",
                ],
                cwd=Path(__file__).resolve().parents[1],
                env=env,
                text=True,
                capture_output=True,
                check=True,
            )
            payload = json.loads(completed.stdout)
            self.assertEqual(payload["applied"], 5)
            self.assertTrue(list((root / "data" / "rift_store" / "items").glob("*.json")))
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_prism_phase20b_metrics(self) -> None:
        root, session = self._session_with_seeded_fixture()
        try:
            clear_events()
            result = run_request(session, "Should ambiguous requests always use deep reasoning?", persist=True)

            self.assertGreaterEqual(result.report.primary_evidence_selection_quality, 0.75)
            self.assertGreaterEqual(result.report.source_kind_disagreement_clarity, 0.70)
            self.assertGreaterEqual(result.report.conflict_explanation_quality, 0.70)
            self.assertGreaterEqual(result.report.ask_competition_audit_exposure, 0.80)
            self.assertGreaterEqual(result.report.support_snapshot_snippet_quality, 0.80)
            self.assertGreaterEqual(result.report.seeded_study_validation_operability, 0.80)
        finally:
            shutil.rmtree(root, ignore_errors=True)
            clear_events()


if __name__ == "__main__":
    unittest.main()
