from __future__ import annotations

import json
from pathlib import Path

from mythos_core.shared.json_io import read_json
from mythos_core.shared.query_analysis import analyze_query, habit_signature
from mythos_core.shared.types import HabitPattern
from mythos_core.shared.utils import keyword_signature, weighted_overlap


class HabitRegistry:
    def __init__(self, habits_dir: Path) -> None:
        self.habits_dir = habits_dir
        self.habits_dir.mkdir(parents=True, exist_ok=True)
        self.last_load_errors: list[str] = []

    def register(self, habit: HabitPattern) -> None:
        habit.trigger_signature = sorted(set(habit.trigger_signature))
        for existing in self.all():
            if sorted(existing.trigger_signature) == sorted(habit.trigger_signature):
                if habit.support_count > existing.support_count or habit.confidence > existing.confidence:
                    habit.habit_id = existing.habit_id
                    path = self.habits_dir / f"{existing.habit_id}.json"
                    path.write_text(json.dumps(habit.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
                return
        path = self.habits_dir / f"{habit.habit_id}.json"
        path.write_text(json.dumps(habit.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")

    def all(self) -> list[HabitPattern]:
        habits: list[HabitPattern] = []
        self.last_load_errors = []
        for path in sorted(self.habits_dir.glob("*.json")):
            raw = read_json(path, default=None, on_error=self.last_load_errors.append)
            if isinstance(raw, dict):
                try:
                    habits.append(HabitPattern(**raw))
                except TypeError:
                    self.last_load_errors.append(f"Skipping invalid habit schema in {path}")
                    continue
        return habits

    def match(self, query: str, limit: int = 3) -> list[HabitPattern]:
        from mythos_core.habit.detector import infer_prompt_signature

        profile = analyze_query(query)
        query_terms = sorted(set(keyword_signature(query, limit=10) + habit_signature(profile) + infer_prompt_signature(query)))
        scored: list[tuple[HabitPattern, float]] = []
        for habit in self.all():
            score = weighted_overlap(query_terms, habit.trigger_signature)
            if profile.intent in habit.trigger_signature:
                score += 0.35
            if profile.wants_steps and "stepwise" in habit.trigger_signature:
                score += 0.20
            if profile.wants_reasoning and "reasoning" in habit.trigger_signature:
                score += 0.15
            if score > 0:
                scored.append((habit, score))
        scored.sort(key=lambda pair: (pair[1], pair[0].confidence, pair[0].support_count), reverse=True)
        return [habit for habit, _ in scored[:limit]]
