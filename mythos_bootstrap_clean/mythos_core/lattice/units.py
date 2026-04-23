from __future__ import annotations

from dataclasses import dataclass

from mythos_core.shared.utils import keyword_signature


@dataclass
class CognitiveUnits:
    token_units: list[str]
    concept_units: list[str]
    pattern_units: list[str]


def extract_units(text: str) -> CognitiveUnits:
    concepts = keyword_signature(text, limit=10)
    patterns = []
    lowered = text.lower()
    if "paso a paso" in lowered or "step by step" in lowered:
        patterns.append("stepwise")
    if "compare" in lowered or "diferencia" in lowered:
        patterns.append("comparison")
    if "example" in lowered or "ejemplo" in lowered:
        patterns.append("example")
    return CognitiveUnits(
        token_units=text.split(),
        concept_units=concepts,
        pattern_units=patterns,
    )
