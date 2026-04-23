from __future__ import annotations

import re


def mine_patterns(text: str) -> list[str]:
    lowered = text.lower()
    patterns: set[str] = set()

    if "?" in text:
        patterns.add("question")
    if re.search(r"\b\d+\.", lowered):
        patterns.add("numbered_steps")
    if any(marker in lowered for marker in ["define", "definición", "definition", "es ", "is "]):
        patterns.add("definition_like")
    if any(marker in lowered for marker in ["example", "ejemplo"]):
        patterns.add("example_like")
    if "```" in text or "class " in lowered or "def " in lowered:
        patterns.add("code_like")
    if any(marker in lowered for marker in ["compare", "vs", "versus", "diferencia"]):
        patterns.add("comparison_like")

    return sorted(patterns)
