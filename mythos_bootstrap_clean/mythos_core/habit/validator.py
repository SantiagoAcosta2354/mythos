from __future__ import annotations

from mythos_core.shared.types import HabitPattern


def validate_habit(habit: HabitPattern) -> HabitPattern:
    has_intent = any(
        item in habit.trigger_signature
        for item in ["definition", "comparison", "mechanism", "explanation", "example"]
    )
    habit.validated = habit.support_count >= 3 and habit.risk_score <= 0.30 and has_intent
    return habit
