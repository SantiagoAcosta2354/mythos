from __future__ import annotations

from mythos_core.shared.query_analysis import QueryProfile, expand_phrases, semantic_terms
from mythos_core.shared.types import MemoryItem
from mythos_core.shared.utils import keyword_signature, normalize_text, phrase_in_text, weighted_overlap


class SemanticIndex:
    def rank(self, query: str, items: list[MemoryItem], profile: QueryProfile | None = None) -> list[tuple[MemoryItem, float]]:
        target_phrases = profile.target_phrases if profile else []
        query_terms = semantic_terms(query, target_phrases) or keyword_signature(query, limit=10)
        lowered_query = normalize_text(query).lower()
        expanded_targets = expand_phrases(target_phrases)
        scored: list[tuple[MemoryItem, float]] = []

        for item in items:
            lowered_content = normalize_text(item.content).lower()
            content_terms = semantic_terms(item.content, item.semantic_tags)
            tag_score = max(
                weighted_overlap(query_terms, item.semantic_tags),
                weighted_overlap(query_terms, content_terms),
            )
            phrase_score = 0.0
            coverage = 0.0
            for phrase in expanded_targets:
                lp = phrase.lower()
                if not lp:
                    continue
                if phrase_in_text(lp, lowered_content):
                    phrase_score = max(phrase_score, 0.8)
                    coverage += 1.0
                elif any(term in lowered_content for term in lp.split() if len(term) > 2):
                    phrase_score = max(phrase_score, 0.3)
                    coverage += 0.35

            intent_score = 0.0
            if profile and profile.intent == "definition":
                if any(marker in lowered_content for marker in [" is ", " means ", " happens ", " uses "]):
                    intent_score = 0.15
            elif profile and profile.intent == "comparison":
                matched_targets = 0
                for target in target_phrases:
                    aliases = expand_phrases([target])
                    if any(phrase_in_text(alias, lowered_content) for alias in aliases):
                        matched_targets += 1
                if target_phrases:
                    intent_score = min(matched_targets / len(target_phrases), 1.0) * 0.24
                if any(marker in lowered_content for marker in ["same key", "public key", "private key", "block", "stream"]):
                    intent_score = max(intent_score, 0.16)
            elif profile and profile.intent == "mechanism":
                if any(marker in lowered_content for marker in ["helps", "decides", "depending", "complexity", "cost", "efficient", "work"]):
                    intent_score = 0.18

            direct_query_score = 0.2 if lowered_query in lowered_content else 0.0
            coverage_score = min(coverage / max(len(expanded_targets), 1), 1.0) * 0.2 if expanded_targets else 0.0
            score = min(tag_score + phrase_score + coverage_score + intent_score + direct_query_score, 1.7)
            if score > 0:
                scored.append((item, score))

        scored.sort(key=lambda pair: pair[1], reverse=True)
        return scored
