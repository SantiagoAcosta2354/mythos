from __future__ import annotations

from mythos_core.shared.ids import new_id
from mythos_core.shared.types import HabitPattern


def compile_candidate(candidate: dict[str, object]) -> HabitPattern:
    signature = sorted(set(str(item) for item in candidate.get("trigger_signature", [])))
    wants_stepwise = "stepwise" in signature
    is_comparison = "comparison" in signature
    is_mechanism = "mechanism" in signature
    is_definition = "definition" in signature

    if is_comparison and wants_stepwise:
        template = "compare->difference->steps->example"
    elif is_mechanism and wants_stepwise:
        template = "definition->importance->example->steps->takeaway"
    elif is_mechanism:
        template = "definition->importance->example->takeaway"
    elif is_definition and wants_stepwise:
        template = "definition->support->steps->example"
    elif is_definition:
        template = "definition->support->takeaway"
    else:
        template = "definition->core_points->example"

    confidence = min(0.55 + (float(candidate.get("support_count", 0)) * 0.08), 0.95)
    savings = min(0.20 + (float(candidate.get("support_count", 0)) * 0.06), 0.90)
    is_structured = "structured" in signature
    risk = 0.08 if wants_stepwise else 0.14
    if not is_structured:
        risk += 0.12
    if any(item.startswith("family:") for item in signature):
        risk = max(risk - 0.03, 0.05)
    return HabitPattern(
        habit_id=new_id("habit"),
        habit_type="linguistic",
        trigger_signature=signature,
        execution_template=template,
        confidence=confidence,
        savings_score=savings,
        risk_score=risk,
        validated=False,
        support_count=int(candidate.get("support_count", 0)),
    )
