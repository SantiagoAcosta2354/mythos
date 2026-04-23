from __future__ import annotations

from mythos_core.shared.utils import keyword_signature


def build_concept_edges(text: str) -> list[tuple[str, str, str]]:
    lowered = text.lower()
    keywords = keyword_signature(text, limit=6)
    edges: list[tuple[str, str, str]] = []

    if len(keywords) >= 2:
        head = keywords[0]
        for keyword in keywords[1:]:
            edges.append((head, "related_to", keyword))

    if " is " in lowered:
        left, right = lowered.split(" is ", 1)
        left_terms = keyword_signature(left, limit=1)
        right_terms = keyword_signature(right, limit=2)
        if left_terms and right_terms:
            edges.append((left_terms[0], "is_a", right_terms[0]))

    if " es " in lowered:
        left, right = lowered.split(" es ", 1)
        left_terms = keyword_signature(left, limit=1)
        right_terms = keyword_signature(right, limit=2)
        if left_terms and right_terms:
            edges.append((left_terms[0], "es_un", right_terms[0]))

    return edges
