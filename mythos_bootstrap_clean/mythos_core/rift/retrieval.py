from __future__ import annotations

import time

from mythos_core.rift.episodic_index import EpisodicIndex
from mythos_core.rift.gravity_ranker import GravityRanker
from mythos_core.rift.memory_store import MemoryStore
from mythos_core.rift.semantic_index import SemanticIndex
from mythos_core.shared.logging import record_event
from mythos_core.shared.evidence import aggregate_out_of_base, calibration_for, classify_signal, support_snapshot
from mythos_core.shared.json_io import iter_jsonl, read_json
from mythos_core.shared.query_analysis import analyze_query, expand_phrases, semantic_terms
from mythos_core.shared.types import EvidenceSignal, MemoryItem
from mythos_core.shared.utils import normalize_text, phrase_in_text


DISTRACTOR_TERMS = {"banana", "bananas", "weather", "recipe", "football", "unrelated", "irrelevant"}
CONFLICT_PENALTY_THRESHOLD = 2


def _coverage(item: MemoryItem, query: str, target_phrases: list[str]) -> float:
    content = normalize_text(item.content).lower()
    query_terms = [term for term in semantic_terms(query, target_phrases) if len(term) > 2]
    if not query_terms:
        return 0.0
    matched = sum(1 for term in query_terms if term in content)
    return matched / max(len(query_terms), 1)


def _target_coverage(item: MemoryItem, target_phrases: list[str]) -> float:
    if not target_phrases:
        return 0.0
    content = normalize_text(item.content).lower()
    matched = 0
    for phrase in target_phrases:
        aliases = expand_phrases([phrase])
        if any(phrase_in_text(alias, content) for alias in aliases):
            matched += 1
    return matched / len(target_phrases)


def _evidence_role(item: MemoryItem, query: str, profile) -> str:
    content = normalize_text(item.content).lower()
    coverage = _coverage(item, query, profile.target_phrases)
    target_coverage = _target_coverage(item, profile.target_phrases)
    has_distractor = any(term in content for term in DISTRACTOR_TERMS)
    calibration = calibration_for(profile)
    return classify_signal(
        memory_id=item.memory_id,
        raw_score=item.gravity_score,
        coverage=coverage,
        target_coverage=target_coverage,
        semantic_match=coverage,
        calibration=calibration,
        has_distractor=has_distractor,
    ).role


def _adaptation_summary_path(store: MemoryStore):
    return store.items_dir.parent.parent / "runtime" / "adaptation_summary.json"


def _memory_policy_adjustment(summary: dict[str, object], memory_id: str) -> tuple[float, dict[str, object]]:
    memory_summary = summary.get("memory_summary", {})
    if not isinstance(memory_summary, dict):
        return 0.0, {}
    item = memory_summary.get(memory_id, {})
    if not isinstance(item, dict):
        return 0.0, {}
    conflicts = int(item.get("conflicts", 0) or 0)
    state = str(item.get("state", "neutral"))
    adjustment = 0.0
    reason = ""
    if state == "conflict_watch" or conflicts >= CONFLICT_PENALTY_THRESHOLD:
        adjustment -= min(0.06, 0.02 * max(conflicts, 1))
        reason = "persistent_conflict_penalty"
    elif state == "degradable":
        adjustment -= 0.025
        reason = "adaptation_degradation_candidate"
    elif state == "promotable":
        adjustment += 0.015
        reason = "adaptation_promotion_candidate"
    if adjustment == 0.0:
        return 0.0, {}
    conflict_pairs = [
        pair for pair in summary.get("conflict_pairs", [])
        if isinstance(pair, dict) and memory_id in {pair.get("memory_id_a"), pair.get("memory_id_b")}
    ]
    return adjustment, {
        "memory_id": memory_id,
        "adjustment": round(adjustment, 4),
        "reason": reason,
        "state": state,
        "conflicts": conflicts,
        "conflict_pairs": conflict_pairs[:3],
        "net_support": item.get("net_support", 0),
    }


def _study_source_adjustment(item: MemoryItem) -> tuple[float, dict[str, object]]:
    tags = set(str(tag) for tag in item.semantic_tags)
    if not any(tag.startswith("study:") for tag in tags):
        return 0.0, {}
    adjustment = 0.0
    reason = ""
    if "study:source_conflict" in tags:
        adjustment -= 0.035
        reason = "study_source_type_conflict"
    elif any(tag.startswith("study:global_conflict:") for tag in tags):
        adjustment -= 0.02
        reason = "study_global_conflict_bridge"
    elif "study:source_subkind:test" in tags or "study:source_subkind:docs" in tags:
        adjustment += 0.01
        reason = "study_curated_source_hint"
    if adjustment == 0.0:
        return 0.0, {}
    return adjustment, {
        "memory_id": item.memory_id,
        "adjustment": round(adjustment, 4),
        "reason": reason,
        "source_ref": item.source_ref,
        "study_tags": sorted(tag for tag in tags if tag.startswith("study:"))[:10],
    }


def _study_cycles_path(store: MemoryStore):
    return store.items_dir.parent.parent / "runtime" / "study_cycles.jsonl"


def _study_policy_path(store: MemoryStore):
    return store.items_dir.parent.parent / "fixtures" / "study_policy.json"


def _study_project_budgets_path(store: MemoryStore):
    return store.items_dir.parent.parent / "fixtures" / "project_budgets.json"


def _merge_weight_dict(base: dict[str, object], override: dict[str, object]) -> dict[str, object]:
    merged = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge_weight_dict(merged.get(key, {}), value)
        else:
            merged[key] = value
    return merged


def _study_project_for_item(item: MemoryItem) -> str:
    for tag in item.semantic_tags:
        raw = str(tag)
        if raw.startswith("study:project:"):
            return raw.split("study:project:", 1)[1]
    return ""


def _study_project_budget_weights(store: MemoryStore, project: str | None = None) -> dict[str, object]:
    if not project:
        return {}
    budgets = read_json(_study_project_budgets_path(store), default={})
    if not isinstance(budgets, dict):
        return {}
    default = budgets.get("default", {}) if isinstance(budgets.get("default", {}), dict) else {}
    projects = budgets.get("projects", {}) if isinstance(budgets.get("projects", {}), dict) else {}
    project_budget = projects.get(project, {}) if isinstance(projects.get(project, {}), dict) else {}
    weights = {}
    if isinstance(default.get("competition_weights", {}), dict):
        weights = _merge_weight_dict(weights, default.get("competition_weights", {}))
    if isinstance(project_budget.get("competition_weights", {}), dict):
        weights = _merge_weight_dict(weights, project_budget.get("competition_weights", {}))
    return weights


def _study_competition_weights(store: MemoryStore, project: str | None = None) -> dict[str, object]:
    policy = read_json(_study_policy_path(store), default={})
    if not isinstance(policy, dict):
        return {}
    cycle = policy.get("cycle_governance", {}) if isinstance(policy.get("cycle_governance", {}), dict) else {}
    competition = cycle.get("competition_policy", {}) if isinstance(cycle.get("competition_policy", {}), dict) else {}
    weights = competition.get("weights", {}) if isinstance(competition.get("weights", {}), dict) else {}
    budget_weights = _study_project_budget_weights(store, project)
    return _merge_weight_dict(dict(weights), budget_weights) if budget_weights else weights


def _cycle_ids_for_item(item: MemoryItem) -> list[str]:
    return [
        str(tag).split("study:cycle:", 1)[1]
        for tag in item.semantic_tags
        if str(tag).startswith("study:cycle:")
    ]


def _study_cycle_governance(store: MemoryStore) -> dict[str, dict[str, object]]:
    summaries: dict[str, dict[str, object]] = {}
    for row in iter_jsonl(_study_cycles_path(store)):
        cycle_id = str(row.get("cycle_id", ""))
        if not cycle_id:
            continue
        summary = summaries.setdefault(
            cycle_id,
            {
                "cycle_id": cycle_id,
                "state": "open",
                "pending_review_count": 0,
                "risk_score": 0,
                "risk_level": "low",
                "override_active": False,
            },
        )
        event = str(row.get("cycle_event", ""))
        event_summary = row.get("summary", {}) if isinstance(row.get("summary", {}), dict) else {}
        if event == "state_transition":
            summary["state"] = str(row.get("state_to", event_summary.get("state_to", summary.get("state", "open"))))
        elif event == "intake":
            queue = event_summary.get("review_queue", {}) if isinstance(event_summary.get("review_queue", {}), dict) else {}
            summary["pending_review_count"] = max(int(summary.get("pending_review_count", 0) or 0), int(queue.get("pending", 0) or 0))
            risk = event_summary.get("prechange_risk_preview", {}) if isinstance(event_summary.get("prechange_risk_preview", {}), dict) else {}
            if str(risk.get("risk_level", "")) == "high":
                summary["risk_score"] = max(int(summary.get("risk_score", 0) or 0), 3)
        elif event == "review_decision":
            summary["pending_review_count"] = min(int(summary.get("pending_review_count", 0) or 0), int(event_summary.get("pending", 0) or 0))
        elif event == "budget_override":
            summary["override_active"] = True
            summary["risk_score"] = int(summary.get("risk_score", 0) or 0) + 1
        elif event in {"tombstone", "guardrail_block", "guardrail_bypass"}:
            summary["risk_score"] = int(summary.get("risk_score", 0) or 0) + 1
    for summary in summaries.values():
        risk_score = int(summary.get("risk_score", 0) or 0)
        summary["risk_level"] = "high" if risk_score >= 3 else "medium" if risk_score else "low"
    return summaries


def _study_cycle_state_for_item(item: MemoryItem) -> str:
    for tag in item.semantic_tags:
        raw = str(tag)
        if raw.startswith("study:cycle_state:"):
            return raw.split("study:cycle_state:", 1)[1]
    if any(str(tag).startswith("study:cycle:") for tag in item.semantic_tags):
        return "governed"
    return "ungoverned"


def _study_trust_hint_for_item(item: MemoryItem) -> str:
    for tag in item.semantic_tags:
        raw = str(tag)
        if raw.startswith("study:trust:"):
            return raw.split("study:trust:", 1)[1]
    return "unknown"


def _study_source_kind_for_item(item: MemoryItem) -> str:
    for tag in item.semantic_tags:
        raw = str(tag)
        if raw.startswith("study:source_kind:"):
            return raw.split("study:source_kind:", 1)[1]
    return "unknown"


def _study_governance_maturity_for_item(item: MemoryItem) -> str:
    for tag in item.semantic_tags:
        raw = str(tag)
        if raw.startswith("study:governance_maturity:"):
            return raw.split("study:governance_maturity:", 1)[1]
    state = _study_cycle_state_for_item(item)
    return state if state in {"closed", "archived"} else "ungoverned"


def _study_retrieval_competition_audit(
    selected: list[tuple[MemoryItem, float]],
    evidence_notes: list[EvidenceSignal],
    adaptation_influences: list[dict[str, object]],
) -> list[dict[str, object]]:
    if len(selected) < 2:
        return []
    signal_map = {signal.memory_id: signal for signal in evidence_notes}
    influence_map: dict[str, list[dict[str, object]]] = {}
    for influence in adaptation_influences:
        if isinstance(influence, dict):
            influence_map.setdefault(str(influence.get("memory_id", "")), []).append(influence)
    contenders = []
    for item, score in selected:
        tags = {str(tag) for tag in item.semantic_tags}
        if not any(tag.startswith("study:") for tag in tags):
            continue
        contenders.append(
            {
                "item": item,
                "score": float(score),
                "cycle_state": _study_cycle_state_for_item(item),
                "trust_hint": _study_trust_hint_for_item(item),
                "source_kind": _study_source_kind_for_item(item),
                "governance_maturity": _study_governance_maturity_for_item(item),
                "signal": signal_map.get(item.memory_id),
                "influences": influence_map.get(item.memory_id, []),
            }
        )
    if len(contenders) < 2:
        return []
    winner = contenders[0]
    loser = contenders[1]
    if winner["cycle_state"] == loser["cycle_state"] and winner["trust_hint"] == loser["trust_hint"] and winner["source_kind"] == loser["source_kind"]:
        return []
    winning_signal = "semantic_score"
    for influence in winner["influences"]:
        reason = str(influence.get("reason", ""))
        if reason:
            winning_signal = reason
            break
    if winning_signal == "semantic_score" and winner["cycle_state"] == "closed":
        winning_signal = "cycle_state_closed_bonus"
    elif winning_signal == "semantic_score" and winner["trust_hint"] == "high":
        winning_signal = "trust_high_bonus"
    losing_signal = "lower_score"
    if loser["cycle_state"] == "archived":
        losing_signal = "cycle_state_archived_penalty"
    elif loser["cycle_state"] == "ungoverned":
        losing_signal = "ungoverned_competition_penalty"
    elif loser["trust_hint"] in {"low", "unknown"}:
        losing_signal = "low_trust_penalty"
    return [
        {
            "winner_memory_id": winner["item"].memory_id,
            "loser_memory_id": loser["item"].memory_id,
            "winner_score": round(float(winner["score"]), 4),
            "loser_score": round(float(loser["score"]), 4),
            "winning_signal": winning_signal,
            "losing_signal": losing_signal,
            "winner_cycle_state": winner["cycle_state"],
            "loser_cycle_state": loser["cycle_state"],
            "winner_trust_hint": winner["trust_hint"],
            "loser_trust_hint": loser["trust_hint"],
            "winner_source_kind": winner["source_kind"],
            "loser_source_kind": loser["source_kind"],
            "winner_governance_maturity": winner["governance_maturity"],
            "loser_governance_maturity": loser["governance_maturity"],
            "score_delta": round(float(winner["score"] - loser["score"]), 4),
        }
    ]


def _study_cycle_adjustment(item: MemoryItem, cycle_summaries: dict[str, dict[str, object]], weights: dict[str, object] | None = None) -> tuple[float, dict[str, object]]:
    cycle_ids = _cycle_ids_for_item(item)
    if not cycle_ids:
        return 0.0, {}
    cycle_id = cycle_ids[-1]
    governance = cycle_summaries.get(cycle_id, {"cycle_id": cycle_id, "state": "unknown", "risk_level": "low", "pending_review_count": 0, "override_active": False})
    state = str(governance.get("state", "unknown"))
    risk_level = str(governance.get("risk_level", "low"))
    pending = int(governance.get("pending_review_count", 0) or 0)
    weights = weights or {}
    source_weights = weights.get("source_kind", {}) if isinstance(weights.get("source_kind", {}), dict) else {}
    trust_weights = weights.get("trust_hint", {}) if isinstance(weights.get("trust_hint", {}), dict) else {}
    maturity_weights = weights.get("governance_maturity", {}) if isinstance(weights.get("governance_maturity", {}), dict) else {}
    state_weights = weights.get("cycle_state", {}) if isinstance(weights.get("cycle_state", {}), dict) else {}
    adjustment = 0.0
    reason = ""
    if state == "closed":
        adjustment += float(state_weights.get("closed", 0.015) or 0.015)
        reason = "study_cycle_closed_confidence_hint"
        if (
            "study:trust:high" in item.semantic_tags
            or "study:governance_maturity:closed" in item.semantic_tags
            or "study:source_kind:test" in item.semantic_tags
            or "study:source_kind:doc" in item.semantic_tags
        ):
            adjustment += float(trust_weights.get("high", 0.008) or 0.008)
            reason = "study_cycle_closed_trust_hint"
    elif state == "archived":
        adjustment += float(state_weights.get("archived", -0.012) or -0.012)
        reason = "study_cycle_archived_operational_caution"
        if "study:trust:low" in item.semantic_tags or "study:provenance:unknown" in item.semantic_tags:
            adjustment += float(trust_weights.get("low", -0.008) or -0.008)
            reason = "study_cycle_archived_low_trust_caution"
    elif state == "reviewed":
        adjustment += 0.006
        reason = "study_cycle_reviewed_hint"
    if pending > 0 or risk_level == "high":
        adjustment -= 0.025 if risk_level == "high" else 0.015
        reason = "study_cycle_pending_or_risky"
    if "study:approved" in item.semantic_tags and not any(str(tag).startswith("study:cycle_state:") for tag in item.semantic_tags):
        if "study:trust:low" in item.semantic_tags or "study:provenance:unknown" in item.semantic_tags:
            adjustment += float(trust_weights.get("ungoverned_low", -0.006) or -0.006)
            reason = "study_ungoverned_low_trust_caution"
    for tag in item.semantic_tags:
        if str(tag).startswith("study:source_kind:"):
            source_kind = str(tag).split("study:source_kind:", 1)[1]
            adjustment += float(source_weights.get(source_kind, 0.0) or 0.0)
        if str(tag).startswith("study:governance_maturity:"):
            maturity = str(tag).split("study:governance_maturity:", 1)[1]
            adjustment += float(maturity_weights.get(maturity, 0.0) or 0.0)
    if adjustment == 0.0:
        return 0.0, {}
    return adjustment, {
        "memory_id": item.memory_id,
        "adjustment": round(adjustment, 4),
        "reason": reason,
        "source_ref": item.source_ref,
        "cycle_governance": governance,
        "competition_weights": weights,
    }


class Retriever:
    def __init__(self, store: MemoryStore) -> None:
        self.store = store
        self.semantic_index = SemanticIndex()
        self.episodic_index = EpisodicIndex()
        self.gravity_ranker = GravityRanker()

    def probe(self, query: str, top_k: int = 3) -> tuple[list[tuple[MemoryItem, float]], float]:
        scored = self.retrieve_scored(query=query, top_k=top_k, include_episodic=False, update_access=False)
        max_score = max((score for _, score in scored), default=0.0)
        return scored, max_score

    def _diversify(self, scored: list[tuple[MemoryItem, float]], query: str, top_k: int) -> list[tuple[MemoryItem, float]]:
        profile = analyze_query(query)
        selected: list[tuple[MemoryItem, float]] = []
        seen_sentences: set[str] = set()
        covered_phrases: set[str] = set()

        for item, score in scored:
            signature = normalize_text(item.content).split(".")[0].lower()
            if signature in seen_sentences:
                continue
            selected.append((item, score))
            seen_sentences.add(signature)
            lowered_content = normalize_text(item.content).lower()
            for phrase in profile.target_phrases:
                if phrase and any(phrase_in_text(alias, lowered_content) for alias in expand_phrases([phrase])):
                    covered_phrases.add(phrase.lower())
            if len(selected) >= top_k:
                break

        if profile.intent == "comparison" and len(covered_phrases) < len(profile.target_phrases):
            for item, score in scored:
                lowered_content = normalize_text(item.content).lower()
                missing = [p for p in profile.target_phrases if p.lower() not in covered_phrases]
                if not missing:
                    break
                if any(phrase_in_text(alias, lowered_content) for m in missing for alias in expand_phrases([m])):
                    signature = normalize_text(item.content).split(".")[0].lower()
                    if signature in seen_sentences:
                        continue
                    selected.append((item, score))
                    seen_sentences.add(signature)
                    for phrase in missing:
                        if any(phrase_in_text(alias, lowered_content) for alias in expand_phrases([phrase])):
                            covered_phrases.add(phrase.lower())
                if len(selected) >= top_k + 1:
                    break

        return selected[: max(top_k, len(selected))]

    def _rerank_and_filter(
        self,
        scored: list[tuple[MemoryItem, float]],
        query: str,
    ) -> tuple[list[tuple[MemoryItem, float]], list[EvidenceSignal], list[dict[str, object]]]:
        profile = analyze_query(query)
        reranked: list[tuple[MemoryItem, float]] = []
        evidence_notes: list[EvidenceSignal] = []
        adaptation_summary = read_json(_adaptation_summary_path(self.store), default={})
        if not isinstance(adaptation_summary, dict):
            adaptation_summary = {}
        adaptation_influences: list[dict[str, object]] = []
        calibration = calibration_for(profile, text=query)
        cycle_summaries = _study_cycle_governance(self.store)
        competition_weights = _study_competition_weights(self.store)
        for item, score in scored:
            coverage = _coverage(item, query, profile.target_phrases)
            target_coverage = _target_coverage(item, profile.target_phrases)
            content = normalize_text(item.content).lower()
            item_tags = set(str(tag) for tag in item.semantic_tags)
            signal = classify_signal(
                memory_id=item.memory_id,
                raw_score=score,
                coverage=coverage,
                target_coverage=target_coverage,
                semantic_match=coverage,
                calibration=calibration,
                has_distractor=any(term in content for term in DISTRACTOR_TERMS),
            )
            if "study:tombstoned" in item_tags:
                signal.score = 0.0
                signal.rejection_reason = "study_tombstoned"
                evidence_notes.append(signal)
                adaptation_influences.append(
                    {
                        "memory_id": item.memory_id,
                        "adjustment": -1.0,
                        "reason": "study_tombstoned",
                        "source_ref": item.source_ref,
                    }
                )
                continue
            adjustment, influence = _memory_policy_adjustment(adaptation_summary, item.memory_id)
            if adjustment:
                signal.score = round(max(signal.score + adjustment, 0.0), 4)
                adaptation_influences.append(influence)
            study_adjustment, study_influence = _study_source_adjustment(item)
            if study_adjustment:
                signal.score = round(max(signal.score + study_adjustment, 0.0), 4)
                adaptation_influences.append(study_influence)
            item_project = _study_project_for_item(item)
            item_competition_weights = _study_competition_weights(self.store, item_project) if item_project else competition_weights
            cycle_adjustment, cycle_influence = _study_cycle_adjustment(item, cycle_summaries, item_competition_weights)
            if cycle_adjustment:
                signal.score = round(max(signal.score + cycle_adjustment, 0.0), 4)
                adaptation_influences.append(cycle_influence)
            evidence_notes.append(signal)
            if signal.rejection_reason:
                continue
            reranked.append((item, signal.score))
        reranked.sort(key=lambda pair: pair[1], reverse=True)
        return reranked, evidence_notes, adaptation_influences

    def retrieve_scored(
        self,
        query: str,
        top_k: int = 5,
        include_episodic: bool = True,
        update_access: bool = True,
    ) -> list[tuple[MemoryItem, float]]:
        items = self.store.all_items()
        profile = analyze_query(query)
        semantic_ranked = self.semantic_index.rank(query, items, profile=profile)
        scored: list[tuple[MemoryItem, float]] = []

        for item, semantic_score in semantic_ranked:
            score = self.gravity_ranker.score(item=item, semantic_match=semantic_score, profile=profile)
            scored.append((item, score))

        if include_episodic and not scored:
            for item in self.episodic_index.rank(items)[:top_k]:
                scored.append((item, self.gravity_ranker.score(item=item, semantic_match=0.1, profile=profile)))

        scored.sort(key=lambda pair: pair[1], reverse=True)
        reranked, evidence_notes, adaptation_influences = self._rerank_and_filter(scored, query=query)
        selected = self._diversify(reranked, query=query, top_k=top_k)
        calibration = calibration_for(profile, text=query)
        snapshot = support_snapshot(evidence_notes)
        competition_audit = _study_retrieval_competition_audit(selected, evidence_notes, adaptation_influences)
        record_event(
            "rift",
            "Retrieved memories",
            query=query,
            scored=len(scored),
            reranked=len(reranked),
            selected=len(selected),
            intent=profile.intent,
            domain_family=calibration.domain_family,
            calibration=calibration.to_dict(),
            out_of_base_suspicion=aggregate_out_of_base(evidence_notes, calibration),
            support_snapshot=snapshot.to_dict(),
            adaptation_influences=adaptation_influences[:8],
            competition_audit=competition_audit,
            evidence_roles=[signal.to_dict() for signal in evidence_notes[:8]],
            top_matches=[
                {
                    "memory_id": item.memory_id,
                    "score": round(score, 4),
                    "source_ref": item.source_ref,
                    "role": _evidence_role(item, query, profile),
                }
                for item, score in selected[:top_k]
            ],
        )
        if update_access:
            for item, score in selected:
                item.last_access_at = time.time()
                item.gravity_score = score
                item.access_count += 1
                self.store.update(item)
        return selected

    def retrieve(
        self,
        query: str,
        top_k: int = 5,
        include_episodic: bool = True,
        update_access: bool = True,
    ) -> list[MemoryItem]:
        return [
            item
            for item, _ in self.retrieve_scored(
                query=query,
                top_k=top_k,
                include_episodic=include_episodic,
                update_access=update_access,
            )
        ]
