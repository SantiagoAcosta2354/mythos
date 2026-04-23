from __future__ import annotations

import math

from mythos_core.shared.types import CognitivePlan


def estimate_cost(plan: CognitivePlan, memory_count: int, habit_count: int, response_text: str) -> float:
    raw = (
        (plan.depth * 0.30)
        + (memory_count * 0.10)
        + (habit_count * 0.05)
        + (min(len(response_text) / 500.0, 1.0) * 0.20)
    )
    return min(raw, 1.0)


def cost_efficiency(cost: float) -> float:
    return max(1.0 - cost, 0.0)
