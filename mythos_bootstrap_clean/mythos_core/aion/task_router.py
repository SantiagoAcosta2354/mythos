from __future__ import annotations

from dataclasses import dataclass

from mythos_core.aion.budget_policy import Budget
from mythos_core.aion.signals import RequestSignals


_MEMORY_FIRST_INTENTS = {"definition", "comparison", "mechanism", "explanation", "example"}


@dataclass
class RouteDecision:
    route: str
    reason: str


def choose_route_decision(signals: RequestSignals, budget: Budget) -> RouteDecision:
    if signals.query_intent in _MEMORY_FIRST_INTENTS and signals.memory_requirement >= 0.18:
        return RouteDecision("memory_augmented", f"{signals.query_intent} intent needs memory evidence")
    if signals.memory_requirement >= 0.20:
        return RouteDecision("memory_augmented", "memory markers crossed retrieval threshold")
    if signals.complexity_score < 0.22 and signals.memory_requirement < 0.18:
        return RouteDecision("reflex", "low complexity and no clear memory requirement")
    if signals.novelty_score > 0.60 and budget.max_depth >= 2:
        return RouteDecision("learn_and_answer", "novel request with enough budget to learn")
    return RouteDecision("deep_reasoning", "moderate complexity without strong memory-first signal")


def choose_route(signals: RequestSignals, budget: Budget) -> str:
    return choose_route_decision(signals, budget).route
