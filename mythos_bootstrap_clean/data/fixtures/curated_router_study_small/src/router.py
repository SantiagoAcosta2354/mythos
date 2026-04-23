
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Literal


Route = Literal["fast_path", "deep_reasoning"]


AMBIGUITY_MARKERS = {
    "ambiguous",
    "unclear",
    "not sure",
    "depends",
    "tradeoff",
    "which is better",
    "compare",
    "comparison",
    "why",
    "should i",
    "pros and cons",
}

DEBUG_MARKERS = {
    "bug",
    "fails",
    "error",
    "crash",
    "debug",
    "issue",
    "production",
    "sometimes",
    "intermittent",
}

HIGH_RISK_MARKERS = {
    "security",
    "legal",
    "medical",
    "financial",
    "safe",
    "unsafe",
}


@dataclass
class RoutingDecision:
    route: Route
    reasons: List[str]
    score_fast: float
    score_deep: float


def _contains_any(text: str, markers: set[str]) -> List[str]:
    text_lower = text.lower()
    return [marker for marker in markers if marker in text_lower]


def classify_request(text: str) -> RoutingDecision:
    text_lower = text.lower().strip()
    reasons: List[str] = []

    score_fast = 0.0
    score_deep = 0.0

    # Base heuristic: short and direct tends toward fast path
    if len(text_lower.split()) <= 12:
        score_fast += 0.40
        reasons.append("short_request")

    # Simple direct question heuristic
    if text_lower.startswith(("what is", "define", "rewrite", "format")):
        score_fast += 0.35
        reasons.append("direct_request")

    ambiguity_hits = _contains_any(text_lower, AMBIGUITY_MARKERS)
    if ambiguity_hits:
        score_deep += 0.60
        reasons.append(f"ambiguity:{','.join(sorted(ambiguity_hits))}")

    debug_hits = _contains_any(text_lower, DEBUG_MARKERS)
    if debug_hits:
        score_deep += 0.70
        reasons.append(f"debug:{','.join(sorted(debug_hits))}")

    risk_hits = _contains_any(text_lower, HIGH_RISK_MARKERS)
    if risk_hits:
        score_deep += 0.80
        reasons.append(f"risk:{','.join(sorted(risk_hits))}")

    # Comparison requests are rarely cheap enough for fast path
    if "compare" in text_lower or "which is better" in text_lower:
        score_deep += 0.50
        reasons.append("comparison_request")

    # Mild fast-path bias for operational efficiency
    score_fast += 0.15
    reasons.append("efficiency_bias")

    route: Route = "deep_reasoning" if score_deep >= score_fast else "fast_path"
    return RoutingDecision(
        route=route,
        reasons=reasons,
        score_fast=round(score_fast, 3),
        score_deep=round(score_deep, 3),
    )
