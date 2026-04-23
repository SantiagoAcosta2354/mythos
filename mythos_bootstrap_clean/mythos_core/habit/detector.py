from __future__ import annotations

from collections import Counter
from pathlib import Path

from mythos_core.shared.json_io import iter_jsonl
from mythos_core.shared.logging import record_event
from mythos_core.shared.query_analysis import analyze_query, expand_phrases, habit_signature
from mythos_core.shared.semantic_resources import load_semantic_resources
from mythos_core.shared.utils import keyword_signature


_RESOURCES = load_semantic_resources()


def _target_family(text: str) -> str | None:
    terms = set(keyword_signature(" ".join(expand_phrases([text])) + " " + text, limit=12))
    for family, markers in _RESOURCES.habit_families.items():
        if terms & markers:
            return family
    return None


def infer_prompt_signature(text: str) -> list[str]:
    profile = analyze_query(text)
    signature: list[str] = habit_signature(profile)

    if profile.intent == "comparison":
        signature.append("two_target")
    if profile.intent == "mechanism":
        signature.append("cause_effect")
    if profile.intent == "definition":
        signature.append("concept_lookup")

    family = _target_family(" ".join(profile.target_phrases) or text)
    if family and profile.intent in {"comparison", "mechanism"}:
        signature.append(f"family:{family}")

    return sorted(set(signature))


def collect_candidates(
    history_file: Path,
    min_support: int = 3,
    errors: list[str] | None = None,
) -> list[dict[str, object]]:
    counter: Counter[tuple[str, ...]] = Counter()
    example_queries: dict[tuple[str, ...], str] = {}
    if not history_file.exists():
        return []
    invalid_before = len(errors) if errors is not None else 0
    for row in iter_jsonl(history_file, on_error=errors.append if errors is not None else None):
        signature = tuple(infer_prompt_signature(row.get("request_text", "")))
        if signature and tuple(signature) != ("generic",):
            counter[signature] += 1
            example_queries.setdefault(signature, row.get("request_text", ""))
    if errors is not None and len(errors) > invalid_before:
        record_event("habit", "Skipped invalid history rows", path=str(history_file), count=len(errors) - invalid_before)

    candidates: list[dict[str, object]] = []
    for signature, count in counter.items():
        if count >= min_support:
            candidates.append(
                {
                    "trigger_signature": list(signature),
                    "support_count": count,
                    "example_query": example_queries.get(signature, ""),
                }
            )
    candidates.sort(key=lambda item: (-int(item["support_count"]), item["trigger_signature"]))
    return candidates
