from __future__ import annotations

from mythos_core.shared.types import HabitPattern, MemoryItem
from mythos_core.shared.utils import keyword_signature, weighted_overlap


def score_resonance(query: str, memories: list[MemoryItem], habits: list[HabitPattern]) -> dict[str, float]:
    query_terms = keyword_signature(query, limit=10)
    memory_score = 0.0
    if memories:
        memory_score = sum(weighted_overlap(query_terms, memory.semantic_tags) for memory in memories) / len(memories)
    habit_score = 0.0
    if habits:
        habit_score = sum(weighted_overlap(query_terms, habit.trigger_signature) for habit in habits) / len(habits)
    return {
        "memory_resonance": memory_score,
        "habit_resonance": habit_score,
        "combined": (memory_score * 0.7) + (habit_score * 0.3),
    }
