from __future__ import annotations


def score_consistency(response_text: str) -> tuple[float, list[str]]:
    issues: list[str] = []
    if not response_text.strip():
        issues.append("empty_response")
        return 0.0, issues

    lines = [line.strip() for line in response_text.splitlines() if line.strip()]
    if len(lines) != len(set(lines)):
        issues.append("repeated_lines")

    score = 1.0
    if "No encontré memoria específica suficientemente fuerte" in response_text and "Respuesta basada en memoria activa" in response_text:
        issues.append("mixed_memory_claim")
        score -= 0.25
    if "empty_response" in issues:
        score = 0.0
    if "repeated_lines" in issues:
        score -= 0.10
    return max(score, 0.0), issues
