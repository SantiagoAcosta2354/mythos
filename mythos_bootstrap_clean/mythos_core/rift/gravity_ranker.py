from __future__ import annotations

import time

from mythos_core.shared.query_analysis import QueryProfile, expand_phrases
from mythos_core.shared.types import MemoryItem
from mythos_core.shared.utils import normalize_text, phrase_in_text


class GravityRanker:
    def score(
        self,
        item: MemoryItem,
        semantic_match: float,
        profile: QueryProfile | None = None,
        task_relevance: float = 0.5,
    ) -> float:
        now = time.time()
        age_seconds = max(now - item.created_at, 1.0)
        recency_score = min(1.0 / (age_seconds / 86400.0 + 1.0), 1.0)
        frequency_score = min(item.access_count / 10.0, 1.0)
        confidence_score = item.confidence

        definitional_boost = 0.0
        phrase_match_boost = 0.0
        comparison_coverage = 0.0
        content = normalize_text(item.content).lower()

        if profile:
            for phrase in profile.target_phrases:
                aliases = expand_phrases([phrase])
                if any(alias and phrase_in_text(alias, content) for alias in aliases):
                    phrase_match_boost = max(phrase_match_boost, 0.18)
                    if any(content.startswith(f"{alias} is") or content.startswith(f"{alias} ") for alias in aliases):
                        definitional_boost = max(definitional_boost, 0.28)
                    if any(f"{alias} is" in content or f"{alias} uses" in content or f"{alias} happens" in content or f"{alias} means" in content for alias in aliases):
                        definitional_boost = max(definitional_boost, 0.18)
            if profile.intent == "comparison" and profile.target_phrases:
                matched = sum(
                    1
                    for phrase in profile.target_phrases
                    if any(phrase_in_text(alias, content) for alias in expand_phrases([phrase]))
                )
                comparison_coverage = min(matched / len(profile.target_phrases), 1.0) * 0.22
            elif profile.intent == "mechanism" and any(
                phrase_in_text(alias, content)
                for phrase in profile.target_phrases
                for alias in expand_phrases([phrase])
            ):
                definitional_boost = max(definitional_boost, 0.15)

        return min(
            (semantic_match * 0.34)
            + (recency_score * 0.06)
            + (frequency_score * 0.10)
            + (confidence_score * 0.10)
            + (task_relevance * 0.10)
            + definitional_boost
            + phrase_match_boost
            + comparison_coverage,
            1.0,
        )
