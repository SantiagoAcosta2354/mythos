from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Budget:
    budget_tokens: int
    budget_cpu_ms: int
    max_depth: int


def choose_budget(hint: str) -> Budget:
    if hint == "low":
        return Budget(budget_tokens=300, budget_cpu_ms=300, max_depth=1)
    if hint == "high":
        return Budget(budget_tokens=1200, budget_cpu_ms=1400, max_depth=4)
    return Budget(budget_tokens=700, budget_cpu_ms=700, max_depth=2)
