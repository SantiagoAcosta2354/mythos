from __future__ import annotations

from mythos_core.shared.types import CognitivePlan, EvaluationReport, UpdateDecision
from mythos_core.shared.utils import keyword_signature


def choose_update_action(
    request_text: str,
    response_text: str,
    report: EvaluationReport,
    plan: CognitivePlan,
    memory_count: int,
) -> UpdateDecision:
    signature = keyword_signature(request_text, limit=8)

    if report.retrieval_relevance < 0.10 and plan.should_learn:
        return UpdateDecision(action="store_memory_only", reason="low_retrieval_with_learning", patch_signature=signature)

    if report.final_wis < 0.50 and plan.should_learn:
        return UpdateDecision(action="store_and_replay", reason="weak_episode_needs_replay", patch_signature=signature)

    if report.consistency_score < 0.90 and signature:
        return UpdateDecision(action="patch_local_route", reason="consistency_drop", patch_signature=signature)

    if report.final_wis >= 0.75 and memory_count > 0:
        return UpdateDecision(action="propose_crystallization", reason="strong_repeated_pattern", patch_signature=signature)

    return UpdateDecision(action="no_update", reason="no_action_needed", patch_signature=signature)
