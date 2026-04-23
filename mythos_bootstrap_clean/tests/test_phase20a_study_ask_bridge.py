import json
import shutil
import tempfile
import unittest
from pathlib import Path

from mythos_core.runtime.pipeline import run_request
from mythos_core.runtime.session import MythosSession
from mythos_core.shared.evidence import calibration_for
from mythos_core.shared.logging import clear_events, recent_events
from mythos_core.shared.query_analysis import analyze_query


class TestPhase20AStudyAskBridge(unittest.TestCase):
    def _build_session(self) -> tuple[Path, MythosSession]:
        root = Path(tempfile.mkdtemp())
        session = MythosSession(root=root)
        fixture_path = Path(__file__).resolve().parents[1] / "data" / "fixtures" / "study_bridge_phase20a.json"
        fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
        project = str(fixture["project"])
        cycle_id = str(fixture["cycle_id"])
        for index, row in enumerate(fixture["memories"], start=1):
            memory = session.memory_store.store(
                str(row["content"]),
                memory_type="study_claim",
                source_ref=str(row["source_ref"]),
                gravity_score=float(row["gravity_score"]),
                confidence=float(row["confidence"]),
            )
            memory.semantic_tags.extend(
                [
                    "study:approved",
                    f"study:project:{project}",
                    f"study:cycle:{cycle_id}",
                    "study:cycle_state:closed",
                    f"study:source_kind:{row['source_kind']}",
                    f"study:source_subkind:{row['source_subkind']}",
                    f"study:trust:{row['trust']}",
                    "study:source_conflict",
                    f"study:claim:phase20a_{index}",
                ]
            )
            session.memory_store.update(memory)
        return root, session

    def test_retrieval_support_reaches_evidence_context_and_claims(self) -> None:
        root, session = self._build_session()
        try:
            clear_events()
            result = run_request(session, "Should ambiguous requests always use deep reasoning?", persist=True)
            rift = recent_events("rift")[-1].details
            evidence = recent_events("lattice")[-1].details

            self.assertTrue(rift["support_snapshot"]["primary_evidence"] or rift["support_snapshot"]["support_evidence"])
            self.assertTrue(result.memories)
            self.assertTrue(result.lattice_claims)
            self.assertNotEqual(evidence["status"], "insufficient")
            self.assertTrue(evidence["support_snapshot"]["primary_evidence"] or evidence["support_snapshot"]["support_evidence"])
            self.assertLess(evidence["out_of_base_suspicion"], 0.65)
        finally:
            shutil.rmtree(root, ignore_errors=True)
            clear_events()

    def test_fast_path_question_uses_study_memories_instead_of_empty_answer(self) -> None:
        root, session = self._build_session()
        try:
            clear_events()
            result = run_request(session, "Does the router always use fast path?", persist=True)
            evidence = recent_events("lattice")[-1].details

            self.assertTrue(result.memories)
            self.assertTrue(result.lattice_claims)
            self.assertNotEqual(evidence["status"], "insufficient")
            self.assertIn("Nota de evidencia", result.response_text)
        finally:
            shutil.rmtree(root, ignore_errors=True)
            clear_events()

    def test_disagreement_query_gets_conflict_aware_policy(self) -> None:
        root, session = self._build_session()
        try:
            clear_events()
            result = run_request(
                session,
                "Summarize the disagreement between docs, code and tests for ambiguous requests.",
                persist=True,
            )
            evidence = recent_events("lattice")[-1].details

            self.assertTrue(result.memories)
            self.assertEqual(session.aion.last_trace["epistemic_policy"], "conflict_aware")
            self.assertIn(evidence["status"], {"conflict", "partial", "strong"})
            self.assertTrue(evidence["contradiction"]["has_conflict"])
            self.assertIn("cauta", result.response_text.lower())
        finally:
            shutil.rmtree(root, ignore_errors=True)
            clear_events()

    def test_competition_audit_persists_for_inspect_study(self) -> None:
        root, session = self._build_session()
        try:
            clear_events()
            run_request(session, "Should ambiguous requests always use deep reasoning?", persist=True)
            inspected = session.study_engine.inspect(include_competition_audit=True, project="curated-router", limit=20)
            rows = inspected["retrieval_competition_audit"]

            self.assertTrue(rows)
            row = rows[-1]
            for key in [
                "winner_memory_id",
                "loser_memory_id",
                "winning_signal",
                "losing_signal",
                "winner_source_kind",
                "loser_source_kind",
                "winner_trust_hint",
                "loser_trust_hint",
                "score_delta",
            ]:
                self.assertIn(key, row)
        finally:
            shutil.rmtree(root, ignore_errors=True)
            clear_events()

    def test_semantic_handoff_keeps_study_queries_in_systems_domain(self) -> None:
        profile = analyze_query("Should ambiguous requests always use deep reasoning?")
        calibration = calibration_for(profile, text=profile.raw_text)

        self.assertEqual(profile.intent, "explanation")
        self.assertTrue(profile.needs_memory)
        self.assertIn("ambiguous requests", profile.target_phrases)
        self.assertEqual(calibration.domain_family, "systems")

    def test_prism_phase20a_metrics(self) -> None:
        root, session = self._build_session()
        try:
            clear_events()
            result = run_request(session, "Should ambiguous requests always use deep reasoning?", persist=True)

            self.assertGreaterEqual(result.report.study_to_ask_bridge_quality, 0.80)
            self.assertGreaterEqual(result.report.grounded_support_snapshot_quality, 0.80)
            self.assertGreaterEqual(result.report.conflict_aware_answer_quality, 0.80)
            self.assertGreaterEqual(result.report.competition_audit_visibility, 0.80)
            self.assertGreaterEqual(result.report.evidence_handoff_integrity, 0.80)
            self.assertGreaterEqual(result.report.retrieval_to_response_alignment, 0.80)
        finally:
            shutil.rmtree(root, ignore_errors=True)
            clear_events()


if __name__ == "__main__":
    unittest.main()
