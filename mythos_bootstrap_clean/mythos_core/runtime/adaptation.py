from __future__ import annotations

import json
import hashlib
import time
from collections import Counter, defaultdict
from pathlib import Path

from mythos_core.rift.memory_store import MemoryStore
from mythos_core.shared.json_io import iter_jsonl, read_json
from mythos_core.shared.logging import record_event
from mythos_core.shared.types import AdaptationSignal, ConflictPairRecord, EvaluationReport, EvidenceContext, SupportEvaluation


ADAPTATION_POLICY = {
    "version": "fallback-phase12a",
    "min_support": 2,
    "max_adjustments_per_run": 12,
    "max_delta_per_memory": 0.04,
    "gravity_step": 0.015,
    "confidence_step": 0.012,
    "min_confidence": 0.20,
    "max_confidence": 0.98,
    "min_gravity": 0.05,
    "max_gravity": 0.98,
    "compact_keep_latest": 200,
    "conflict_penalty_threshold": 2,
    "consolidation_max_items": 12,
    "consolidation_gravity_step": 0.01,
    "consolidation_confidence_step": 0.008,
    "domain_batch_limits": {
        "cryptography": 3,
        "systems": 4,
        "learning": 5,
        "general": 3,
    },
    "intent_batch_limits": {
        "definition": 6,
        "mechanism": 4,
        "comparison": 2,
        "generic": 3,
    },
    "promotion_rules": {
        "min_net_support": 2,
        "min_claim_support": 1,
        "block_conflict_pairs": True,
    },
    "degradation_rules": {
        "min_negative_support": 2,
        "min_claim_failures": 1,
    },
    "conflict_watch_rules": {
        "active_occurrences": 2,
        "stale_after_days": 45,
    },
}

GOVERNANCE_POLICY_FILE = "governance_policy.json"


def _merged_governance_policy(payload: object | None = None) -> dict[str, object]:
    policy = json.loads(json.dumps(ADAPTATION_POLICY))
    if not isinstance(payload, dict):
        return policy
    source = payload.get("adaptation_policy", payload)
    if not isinstance(source, dict):
        return policy
    for key, value in source.items():
        if isinstance(value, dict) and isinstance(policy.get(key), dict):
            merged = dict(policy[key])
            merged.update(value)
            policy[key] = merged
        else:
            policy[key] = value
    if "version" in payload and "version" not in source:
        policy["version"] = payload["version"]
    return policy


def load_governance_policy(path: Path | None = None) -> dict[str, object]:
    candidate = path or Path(__file__).resolve().parents[2] / "data" / "fixtures" / GOVERNANCE_POLICY_FILE
    if candidate.exists():
        try:
            payload = json.loads(candidate.read_text(encoding="utf-8"))
            return _merged_governance_policy(payload)
        except (OSError, json.JSONDecodeError):
            pass
    return _merged_governance_policy()


def reinforce_memory(memory_id: str, reason: str, score: float) -> AdaptationSignal:
    return AdaptationSignal(action="reinforce_memory", memory_id=memory_id, reason=reason, score=round(score, 4))


def degrade_memory(memory_id: str, reason: str, score: float) -> AdaptationSignal:
    return AdaptationSignal(action="degrade_memory", memory_id=memory_id, reason=reason, score=round(score, 4))


def flag_conflict(memory_id_a: str, memory_id_b: str, reason: str) -> AdaptationSignal:
    return AdaptationSignal(
        action="flag_conflict",
        memory_id_a=memory_id_a,
        memory_id_b=memory_id_b,
        reason=reason,
        score=1.0,
    )


def mark_out_of_base(query: str, reason: str, score: float) -> AdaptationSignal:
    return AdaptationSignal(action="mark_out_of_base", query=query, reason=reason, score=round(score, 4))


class AdaptationLog:
    def __init__(
        self,
        path: Path,
        ledger_path: Path | None = None,
        summary_path: Path | None = None,
        consolidation_ledger_path: Path | None = None,
        memory_store: MemoryStore | None = None,
    ) -> None:
        self.path = path
        self.ledger_path = ledger_path or path.with_name("adaptation_ledger.jsonl")
        self.summary_path = summary_path or path.with_name("adaptation_summary.json")
        self.summary_history_path = self.summary_path.with_name("adaptation_summary_history.jsonl")
        self.consolidation_ledger_path = consolidation_ledger_path or path.with_name("consolidation_ledger.jsonl")
        self.review_queue_path = self.consolidation_ledger_path.with_name("consolidation_review_queue.jsonl")
        self.governance_policy_path = self.path.parent.parent / "fixtures" / GOVERNANCE_POLICY_FILE
        self.memory_store = memory_store
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            self.path.write_text("", encoding="utf-8")
        if not self.ledger_path.exists():
            self.ledger_path.write_text("", encoding="utf-8")
        if not self.summary_path.exists():
            self.summary_path.write_text("{}", encoding="utf-8")
        if not self.summary_history_path.exists():
            self.summary_history_path.write_text("", encoding="utf-8")
        if not self.consolidation_ledger_path.exists():
            self.consolidation_ledger_path.write_text("", encoding="utf-8")
        if not self.review_queue_path.exists():
            self.review_queue_path.write_text("", encoding="utf-8")

    def governance_policy(self) -> dict[str, object]:
        return load_governance_policy(self.governance_policy_path)

    def append(self, event: dict[str, object]) -> None:
        row = {"timestamp": time.time(), **event}
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        record_event("adaptation", "Recorded adaptation feedback", **row)

    def inspect(
        self,
        include_ledger: bool = False,
        include_summary: bool = False,
        include_candidates: bool = False,
        include_consolidation: bool = False,
        include_history: bool = False,
        include_review_queues: bool = False,
        limit: int = 20,
        memory_id: str | None = None,
        run_id: str | None = None,
        action: str | None = None,
        event_type: str | None = None,
        include_memory: bool = False,
        domain: str | None = None,
        intent: str | None = None,
        since_seconds: float | None = None,
    ) -> dict[str, object]:
        summary = read_json(self.summary_path, default={})
        if not isinstance(summary, dict):
            summary = {}

        payload: dict[str, object] = {
            "filters": {
                "limit": limit,
                "memory_id": memory_id,
                "run_id": run_id,
                "action": action,
                "event_type": event_type,
                "include_memory": include_memory,
                "domain": domain,
                "intent": intent,
                "since_seconds": since_seconds,
            }
        }

        if include_summary:
            payload["summary"] = summary

        if include_candidates:
            payload["candidates"] = {
                "promotion": _filter_candidates(summary.get("memory_promotion_candidates", []), memory_id=memory_id, limit=limit),
                "degradation": _filter_candidates(summary.get("memory_degradation_candidates", []), memory_id=memory_id, limit=limit),
                "conflict_watch": _filter_candidates(summary.get("memory_conflict_watchlist", []), memory_id=memory_id, limit=limit),
            }

        if include_ledger:
            rows = _filter_rows(
                list(iter_jsonl(self.ledger_path)),
                limit=limit,
                memory_id=memory_id,
                run_id=run_id,
                action=action,
                event_type=event_type,
            )
            payload["ledger"] = rows

        if include_consolidation:
            rows = _filter_rows(
                list(iter_jsonl(self.consolidation_ledger_path)),
                limit=limit,
                memory_id=memory_id,
                run_id=run_id,
                action=action,
                event_type=event_type,
            )
            payload["consolidation_ledger"] = rows

        if include_review_queues:
            rows = _filter_rows(
                list(iter_jsonl(self.review_queue_path)),
                limit=limit,
                memory_id=memory_id,
                run_id=run_id,
                action=action,
                event_type=event_type,
            )
            payload["review_queues"] = rows

        if include_history:
            rows = _filter_history_rows(
                list(iter_jsonl(self.summary_history_path)),
                limit=limit,
                memory_id=memory_id,
                run_id=run_id,
                domain=domain,
                intent=intent,
                since_seconds=since_seconds,
            )
            payload["summary_history"] = rows

        if not any([include_summary, include_candidates, include_ledger, include_consolidation, include_history, include_review_queues]):
            payload["summary"] = summary
            payload["candidates"] = {
                "promotion": _filter_candidates(summary.get("memory_promotion_candidates", []), memory_id=memory_id, limit=limit),
                "degradation": _filter_candidates(summary.get("memory_degradation_candidates", []), memory_id=memory_id, limit=limit),
                "conflict_watch": _filter_candidates(summary.get("memory_conflict_watchlist", []), memory_id=memory_id, limit=limit),
            }
        if include_memory and memory_id:
            payload["memory"] = self._memory_inspection(memory_id=memory_id, summary=summary, limit=limit)
        return payload

    def _memory_inspection(self, memory_id: str, summary: dict[str, object], limit: int = 20) -> dict[str, object]:
        memory_payload: dict[str, object] = {
            "memory_id": memory_id,
            "found": False,
            "content_preview": "",
            "scores": {},
            "semantic_tags": [],
            "source_ref": None,
            "summary": {},
            "conflict_pairs": [],
            "adaptation_history": [],
            "consolidation_history": [],
        }
        if self.memory_store is not None:
            for item in self.memory_store.all_items():
                if item.memory_id != memory_id:
                    continue
                memory_payload.update(
                    {
                        "found": True,
                        "content_preview": _preview(item.content),
                        "scores": {
                            "gravity_score": item.gravity_score,
                            "confidence": item.confidence,
                            "access_count": item.access_count,
                        },
                        "semantic_tags": item.semantic_tags,
                        "source_ref": item.source_ref,
                        "memory_type": item.memory_type,
                    }
                )
                break
        memory_summary = summary.get("memory_summary", {})
        if isinstance(memory_summary, dict):
            memory_payload["summary"] = memory_summary.get(memory_id, {})
        conflict_pairs = summary.get("conflict_pairs", [])
        if isinstance(conflict_pairs, list):
            memory_payload["conflict_pairs"] = [
                pair for pair in conflict_pairs
                if isinstance(pair, dict) and memory_id in {pair.get("memory_id_a"), pair.get("memory_id_b")}
            ][:limit]
        memory_payload["adaptation_history"] = _filter_rows(list(iter_jsonl(self.ledger_path)), limit=limit, memory_id=memory_id)
        memory_payload["consolidation_history"] = _filter_rows(list(iter_jsonl(self.consolidation_ledger_path)), limit=limit, memory_id=memory_id)
        return memory_payload

    def compact_feedback(self, keep_latest: int | None = None) -> dict[str, object]:
        policy = self.governance_policy()
        keep = keep_latest if keep_latest is not None else int(policy["compact_keep_latest"])
        rows = list(iter_jsonl(self.path))
        ledger_rows = list(iter_jsonl(self.ledger_path))
        consolidation_rows = list(iter_jsonl(self.consolidation_ledger_path))
        compacted_rows = rows[-keep:] if keep > 0 else rows
        with self.path.open("w", encoding="utf-8") as handle:
            for row in compacted_rows:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        summary = self._build_summary(
            rows=compacted_rows,
            all_rows=rows,
            ledger_rows=ledger_rows,
            consolidation_rows=consolidation_rows,
            policy=policy,
        )
        summary.update({
            "updated_at": time.time(),
            "raw_events_before": len(rows),
            "raw_events_after": len(compacted_rows),
        })
        self.summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        _append_jsonl(self.summary_history_path, _summary_history_row(summary))
        return summary

    def _build_summary(
        self,
        rows: list[dict[str, object]],
        all_rows: list[dict[str, object]],
        ledger_rows: list[dict[str, object]],
        consolidation_rows: list[dict[str, object]] | None = None,
        policy: dict[str, object] | None = None,
    ) -> dict[str, object]:
        policy = policy or self.governance_policy()
        consolidation_rows = consolidation_rows or []
        aggregate = _aggregate_signals(all_rows)
        memory_summary: dict[str, dict[str, object]] = {}
        query_summary: dict[str, dict[str, object]] = {}
        conflict_by_memory: Counter[str] = Counter()
        conflict_records = _conflict_pair_records(aggregate["conflicts"], aggregate.get("conflict_meta", {}), policy=policy)
        ledger_by_memory: dict[str, list[dict[str, object]]] = defaultdict(list)
        for row in ledger_rows:
            memory_id = str(row.get("memory_id", ""))
            if memory_id:
                ledger_by_memory[memory_id].append(row)

        for record in conflict_records:
            conflict_by_memory[record.memory_id_a] += record.occurrences
            conflict_by_memory[record.memory_id_b] += record.occurrences

        for memory_id, counters in aggregate["memory"].items():
            reinforce = int(counters.get("reinforce_memory", 0))
            degrade = int(counters.get("degrade_memory", 0))
            conflict_count = int(conflict_by_memory.get(memory_id, 0))
            net = reinforce - degrade
            min_support = int(policy.get("min_support", ADAPTATION_POLICY["min_support"]))
            promotion_rules = policy.get("promotion_rules", {})
            degradation_rules = policy.get("degradation_rules", {})
            min_claim_support = int(promotion_rules.get("min_claim_support", 1)) if isinstance(promotion_rules, dict) else 1
            min_claim_failures = int(degradation_rules.get("min_claim_failures", 1)) if isinstance(degradation_rules, dict) else 1
            claim_support = int(counters.get("claim_support", 0))
            claim_failures = int(counters.get("claim_failures", 0))
            if conflict_count >= int(policy.get("conflict_penalty_threshold", ADAPTATION_POLICY["conflict_penalty_threshold"])):
                state = "conflict_watch"
            elif (net >= min_support or claim_support >= min_claim_support) and conflict_count == 0:
                state = "promotable"
            elif -net >= min_support or claim_failures >= min_claim_failures:
                state = "degradable"
            else:
                state = "neutral"
            reasons = counters.get("reasons", set())
            domains = sorted(counters.get("domains", set())) if isinstance(counters.get("domains", set()), set) else []
            intents = sorted(counters.get("intents", set())) if isinstance(counters.get("intents", set()), set) else []
            memory_summary[memory_id] = {
                "reinforce": reinforce,
                "degrade": degrade,
                "net_support": net,
                "conflicts": conflict_count,
                "claim_support": claim_support,
                "claim_failures": claim_failures,
                "total_support": reinforce + degrade + conflict_count,
                "state": state,
                "reasons": sorted(reasons) if isinstance(reasons, set) else [],
                "domains": domains,
                "intents": intents,
                "primary_domain": domains[0] if domains else "general",
                "primary_intent": intents[0] if intents else "generic",
                "last_run_id": _last_run_id(ledger_by_memory.get(memory_id, [])),
                "last_adjustment": _last_adjustment(ledger_by_memory.get(memory_id, [])),
                "revertible": _is_revertible(ledger_by_memory.get(memory_id, [])),
            }

        for memory_id, conflict_count in conflict_by_memory.items():
            if memory_id in memory_summary:
                continue
            memory_summary[memory_id] = {
                "reinforce": 0,
                "degrade": 0,
                "net_support": 0,
                "conflicts": int(conflict_count),
                "claim_support": 0,
                "claim_failures": 0,
                "total_support": int(conflict_count),
                "state": "conflict_watch" if conflict_count >= int(policy.get("conflict_penalty_threshold", ADAPTATION_POLICY["conflict_penalty_threshold"])) else "neutral",
                "reasons": ["persistent_conflict"],
                "domains": [],
                "intents": [],
                "primary_domain": "general",
                "primary_intent": "generic",
                "last_run_id": _last_run_id(ledger_by_memory.get(memory_id, [])),
                "last_adjustment": _last_adjustment(ledger_by_memory.get(memory_id, [])),
                "revertible": _is_revertible(ledger_by_memory.get(memory_id, [])),
            }

        for query, count in aggregate["out_of_base"].items():
            query_summary[query] = {"out_of_base": int(count), "state": "needs_memory" if count >= 2 else "observed"}

        last_adjustments = [
            row for row in ledger_rows
            if row.get("event_type", "adjustment") == "adjustment" and not row.get("dry_run")
        ][-10:]
        last_consolidations = [
            row for row in consolidation_rows
            if row.get("event_type", "consolidation") == "consolidation" and not row.get("dry_run")
        ][-10:]
        domain_summary: dict[str, Counter] = defaultdict(Counter)
        intent_summary: dict[str, Counter] = defaultdict(Counter)
        for item in memory_summary.values():
            domain = str(item.get("primary_domain", "general") or "general")
            intent = str(item.get("primary_intent", "generic") or "generic")
            state = str(item.get("state", "neutral"))
            domain_summary[domain][state] += 1
            intent_summary[intent][state] += 1

        return {
            "signal_counts": dict(Counter(_signal_key(signal) for row in all_rows for signal in row.get("signals", []) if isinstance(signal, dict))),
            "memory_summary": memory_summary,
            "query_summary": query_summary,
            "domain_summary": {key: dict(value) for key, value in domain_summary.items()},
            "intent_summary": {key: dict(value) for key, value in intent_summary.items()},
            "governance_policy": {
                "version": policy.get("version", "fallback"),
                "source": str(self.governance_policy_path) if self.governance_policy_path.exists() else "fallback",
                "domain_batch_limits": policy.get("domain_batch_limits", {}),
                "intent_batch_limits": policy.get("intent_batch_limits", {}),
                "promotion_rules": policy.get("promotion_rules", {}),
                "degradation_rules": policy.get("degradation_rules", {}),
                "conflict_watch_rules": policy.get("conflict_watch_rules", {}),
                "conflict_penalty_threshold": policy.get("conflict_penalty_threshold", ADAPTATION_POLICY["conflict_penalty_threshold"]),
            },
            "memory_promotion_candidates": [
                {"memory_id": memory_id, **summary}
                for memory_id, summary in memory_summary.items()
                if summary["state"] == "promotable"
            ],
            "memory_degradation_candidates": [
                {"memory_id": memory_id, **summary}
                for memory_id, summary in memory_summary.items()
                if summary["state"] == "degradable" or int(summary.get("degrade", 0)) >= int(policy.get("min_support", ADAPTATION_POLICY["min_support"]))
            ],
            "memory_conflict_watchlist": [
                {"memory_id": memory_id, **summary}
                for memory_id, summary in memory_summary.items()
                if summary["state"] == "conflict_watch"
            ],
            "conflict_pairs": [record.to_dict() for record in conflict_records],
            "last_adjustments": last_adjustments,
            "last_consolidations": last_consolidations,
        }

    def apply_memory_adaptation(
        self,
        dry_run: bool = False,
        min_support: int | None = None,
        max_adjustments: int | None = None,
    ) -> dict[str, object]:
        if self.memory_store is None:
            return {"applied": 0, "dry_run": dry_run, "error": "memory_store_not_configured"}
        policy = self.governance_policy()
        support_required = min_support if min_support is not None else int(policy["min_support"])
        max_count = max_adjustments if max_adjustments is not None else int(policy["max_adjustments_per_run"])
        rows = list(iter_jsonl(self.path))
        aggregate = _aggregate_signals(rows)
        memories = {item.memory_id: item for item in self.memory_store.all_items()}
        run_id = f"adapt_{int(time.time() * 1000)}"
        adjustments: list[dict[str, object]] = []
        conflicts = 0
        out_of_base_marks = 0

        for memory_id, counters in aggregate["memory"].items():
            if memory_id not in memories or len(adjustments) >= max_count:
                continue
            reinforce = counters.get("reinforce_memory", 0)
            degrade = counters.get("degrade_memory", 0)
            net = reinforce - degrade
            if abs(net) < support_required:
                continue
            item = memories[memory_id]
            direction = "reinforce" if net > 0 else "degrade"
            magnitude = min(abs(net), 3)
            gravity_delta = float(policy["gravity_step"]) * magnitude * (1 if net > 0 else -1)
            confidence_delta = float(policy["confidence_step"]) * magnitude * (1 if net > 0 else -1)
            gravity_delta = max(min(gravity_delta, float(policy["max_delta_per_memory"])), -float(policy["max_delta_per_memory"]))
            confidence_delta = max(min(confidence_delta, float(policy["max_delta_per_memory"])), -float(policy["max_delta_per_memory"]))
            before = {
                "gravity_score": item.gravity_score,
                "confidence": item.confidence,
                "semantic_tags": list(item.semantic_tags),
            }
            after_gravity = min(max(item.gravity_score + gravity_delta, float(policy["min_gravity"])), float(policy["max_gravity"]))
            after_confidence = min(max(item.confidence + confidence_delta, float(policy["min_confidence"])), float(policy["max_confidence"]))
            adjustment = {
                "event_type": "adjustment",
                "run_id": run_id,
                "memory_id": memory_id,
                "action": direction,
                "before": before,
                "after": {
                    "gravity_score": round(after_gravity, 4),
                    "confidence": round(after_confidence, 4),
                    "semantic_tags": sorted(set(item.semantic_tags) | {f"adapted:{direction}"}),
                },
                "delta": {"gravity_score": round(after_gravity - item.gravity_score, 4), "confidence": round(after_confidence - item.confidence, 4)},
                "support": {"reinforce": reinforce, "degrade": degrade, "net": net},
                "reasons": sorted(counters.get("reasons", [])),
                "timestamp": time.time(),
                "dry_run": dry_run,
            }
            adjustments.append(adjustment)
            if not dry_run:
                item.gravity_score = round(after_gravity, 4)
                item.confidence = round(after_confidence, 4)
                item.semantic_tags = list(adjustment["after"]["semantic_tags"])
                self.memory_store.update(item)
                _append_jsonl(self.ledger_path, adjustment)

        for _pair, count in aggregate["conflicts"].items():
            if count >= support_required:
                conflicts += 1
        for _query, count in aggregate["out_of_base"].items():
            if count >= support_required:
                out_of_base_marks += 1

        compacted = self.compact_feedback()
        summary = {
            "run_id": run_id,
            "dry_run": dry_run,
            "policy": policy,
            "applied": 0 if dry_run else len(adjustments),
            "planned": len(adjustments),
            "reinforced": sum(1 for item in adjustments if item["action"] == "reinforce"),
            "degraded": sum(1 for item in adjustments if item["action"] == "degrade"),
            "conflicts_marked": conflicts,
            "out_of_base_marked": out_of_base_marks,
            "compacted_events": compacted,
            "adjustments": adjustments,
        }
        record_event("adaptation", "Applied memory adaptation", **summary)
        return summary

    def revert_memory_adaptation(
        self,
        run_id: str | None = None,
        last_run: bool = False,
        dry_run: bool = False,
    ) -> dict[str, object]:
        if self.memory_store is None:
            return {"reverted": 0, "dry_run": dry_run, "error": "memory_store_not_configured"}
        ledger_rows = list(iter_jsonl(self.ledger_path))
        adjustment_rows = [
            row for row in ledger_rows
            if row.get("event_type", "adjustment") == "adjustment" and not row.get("dry_run")
        ]
        reverted_runs = {
            str(row.get("reverted_run_id", ""))
            for row in ledger_rows
            if row.get("event_type") == "revert" and not row.get("dry_run")
        }
        target_run = run_id
        if last_run or not target_run:
            for row in reversed(adjustment_rows):
                candidate = str(row.get("run_id", ""))
                if candidate and candidate not in reverted_runs:
                    target_run = candidate
                    break
        if not target_run:
            return {"reverted": 0, "dry_run": dry_run, "error": "no_revertible_run_found"}
        if target_run in reverted_runs and not dry_run:
            return {"reverted": 0, "dry_run": dry_run, "run_id": target_run, "error": "run_already_reverted"}

        memories = {item.memory_id: item for item in self.memory_store.all_items()}
        targets = [row for row in adjustment_rows if str(row.get("run_id", "")) == target_run]
        revert_run_id = f"revert_{int(time.time() * 1000)}"
        reverted: list[dict[str, object]] = []
        skipped: list[dict[str, object]] = []

        for row in reversed(targets):
            memory_id = str(row.get("memory_id", ""))
            before = row.get("before", {})
            if memory_id not in memories:
                skipped.append({"memory_id": memory_id, "reason": "memory_not_found"})
                continue
            if not isinstance(before, dict) or "gravity_score" not in before or "confidence" not in before:
                skipped.append({"memory_id": memory_id, "reason": "missing_before_values"})
                continue
            item = memories[memory_id]
            current = {
                "gravity_score": item.gravity_score,
                "confidence": item.confidence,
                "semantic_tags": list(item.semantic_tags),
            }
            restored = {
                "gravity_score": round(float(before["gravity_score"]), 4),
                "confidence": round(float(before["confidence"]), 4),
            }
            if isinstance(before.get("semantic_tags"), list):
                restored["semantic_tags"] = list(before["semantic_tags"])
            event = {
                "event_type": "revert",
                "run_id": revert_run_id,
                "reverted_run_id": target_run,
                "memory_id": memory_id,
                "before": current,
                "after": restored,
                "reason": "explicit_revert",
                "timestamp": time.time(),
                "dry_run": dry_run,
            }
            reverted.append(event)
            if not dry_run:
                item.gravity_score = restored["gravity_score"]
                item.confidence = restored["confidence"]
                if "semantic_tags" in restored:
                    item.semantic_tags = list(restored["semantic_tags"])
                else:
                    tags = {tag for tag in item.semantic_tags if not str(tag).startswith("adapted:")}
                    tags.add("adapted:reverted")
                    item.semantic_tags = sorted(tags)
                self.memory_store.update(item)
                _append_jsonl(self.ledger_path, event)

        summary = {
            "run_id": revert_run_id,
            "reverted_run_id": target_run,
            "dry_run": dry_run,
            "reverted": 0 if dry_run else len(reverted),
            "planned": len(reverted),
            "skipped": skipped,
            "events": reverted,
        }
        record_event("adaptation", "Reverted memory adaptation", **summary)
        self.compact_feedback()
        return summary

    def consolidate_memory(
        self,
        dry_run: bool = False,
        max_items: int | None = None,
        candidate_type: str = "all",
        domain: str | None = None,
        intent: str | None = None,
        review_only: bool = False,
        approved_ids: list[str] | None = None,
    ) -> dict[str, object]:
        if self.memory_store is None:
            return {"applied": 0, "dry_run": dry_run, "error": "memory_store_not_configured"}
        compacted = self.compact_feedback()
        policy = self.governance_policy()
        memories = {item.memory_id: item for item in self.memory_store.all_items()}
        max_count = max_items if max_items is not None else int(policy["consolidation_max_items"])
        run_id = f"consolidate_{int(time.time() * 1000)}"
        events: list[dict[str, object]] = []
        approved_set = {item for item in (approved_ids or []) if item}
        omitted: list[dict[str, object]] = []
        suggested_items: list[dict[str, object]] = []
        domain_counts: Counter[str] = Counter()
        intent_counts: Counter[str] = Counter()

        candidates: list[tuple[str, dict[str, object]]] = []
        for item in compacted.get("memory_promotion_candidates", []):
            if isinstance(item, dict) and candidate_type in {"all", "promote"}:
                candidates.append(("promote", item))
        for item in compacted.get("memory_degradation_candidates", []):
            if isinstance(item, dict) and candidate_type in {"all", "degrade"}:
                candidates.append(("degrade", item))
        for item in compacted.get("memory_conflict_watchlist", []):
            if isinstance(item, dict) and candidate_type in {"all", "conflict"}:
                candidates.append(("watch_conflict", item))

        seen: set[tuple[str, str]] = set()
        for action, candidate in candidates:
            memory_id = str(candidate.get("memory_id", ""))
            key = (action, memory_id)
            if not memory_id or memory_id not in memories or key in seen:
                continue
            suggested_items.append({"memory_id": memory_id, "action": action, "candidate": candidate})
            if domain and str(candidate.get("primary_domain", "")) != domain and domain not in candidate.get("domains", []):
                omitted.append({"memory_id": memory_id, "action": action, "reason": "domain_filter"})
                continue
            if intent and str(candidate.get("primary_intent", "")) != intent and intent not in candidate.get("intents", []):
                omitted.append({"memory_id": memory_id, "action": action, "reason": "intent_filter"})
                continue
            if approved_set and memory_id not in approved_set:
                omitted.append({"memory_id": memory_id, "action": action, "reason": "not_approved"})
                continue
            candidate_domain = _candidate_domain(candidate)
            candidate_intent = _candidate_intent(candidate)
            if domain_counts[candidate_domain] >= _domain_batch_limit(candidate_domain, policy=policy):
                omitted.append({"memory_id": memory_id, "action": action, "reason": "domain_batch_limit", "domain": candidate_domain})
                continue
            if intent_counts[candidate_intent] >= _intent_batch_limit(candidate_intent, policy=policy):
                omitted.append({"memory_id": memory_id, "action": action, "reason": "intent_batch_limit", "intent": candidate_intent})
                continue
            promotion_rules = policy.get("promotion_rules", {})
            block_conflicts = bool(promotion_rules.get("block_conflict_pairs", True)) if isinstance(promotion_rules, dict) else True
            if action == "promote" and block_conflicts and int(candidate.get("conflicts", 0) or 0) > 0:
                omitted.append({"memory_id": memory_id, "action": action, "reason": "promotion_blocked_by_conflict_pair"})
                continue
            seen.add(key)
            if len(events) >= max_count:
                omitted.append({"memory_id": memory_id, "action": action, "reason": "max_items"})
                break
            domain_counts[candidate_domain] += 1
            intent_counts[candidate_intent] += 1
            item = memories[memory_id]
            before = {
                "gravity_score": item.gravity_score,
                "confidence": item.confidence,
                "semantic_tags": list(item.semantic_tags),
            }
            gravity_delta = 0.0
            confidence_delta = 0.0
            tag = f"consolidated:{action}"
            if action == "promote":
                gravity_delta = float(policy["consolidation_gravity_step"])
                confidence_delta = float(policy["consolidation_confidence_step"])
            elif action == "degrade":
                gravity_delta = -float(policy["consolidation_gravity_step"])
                confidence_delta = -float(policy["consolidation_confidence_step"])
            elif action == "watch_conflict":
                confidence_delta = -float(policy["consolidation_confidence_step"]) / 2.0
                tag = "consolidated:conflict_watch"

            after_gravity = min(max(item.gravity_score + gravity_delta, float(policy["min_gravity"])), float(policy["max_gravity"]))
            after_confidence = min(max(item.confidence + confidence_delta, float(policy["min_confidence"])), float(policy["max_confidence"]))
            after_tags = sorted(set(item.semantic_tags) | {tag})
            event = {
                "event_type": "consolidation",
                "run_id": run_id,
                "memory_id": memory_id,
                "action": action,
                "before": before,
                "after": {
                    "gravity_score": round(after_gravity, 4),
                    "confidence": round(after_confidence, 4),
                    "semantic_tags": after_tags,
                },
                "delta": {
                    "gravity_score": round(after_gravity - item.gravity_score, 4),
                    "confidence": round(after_confidence - item.confidence, 4),
                },
                "candidate": candidate,
                "review": {
                    "review_only": review_only,
                    "content_preview": _preview(item.content),
                    "domain_filter": domain,
                    "intent_filter": intent,
                    "candidate_type_filter": candidate_type,
                    "approved_by_id": bool(approved_set),
                },
                "timestamp": time.time(),
                "dry_run": dry_run or review_only,
            }
            events.append(event)
            if not dry_run and not review_only:
                item.gravity_score = event["after"]["gravity_score"]
                item.confidence = event["after"]["confidence"]
                item.semantic_tags = list(after_tags)
                self.memory_store.update(item)
                _append_jsonl(self.consolidation_ledger_path, event)

        summary = {
            "run_id": run_id,
            "dry_run": dry_run or review_only,
            "review_only": review_only,
            "filters": {
                "candidate_type": candidate_type,
                "domain": domain,
                "intent": intent,
                "max_items": max_count,
                "approved_ids": sorted(approved_set),
            },
            "governance_policy": {
                "version": policy.get("version", "fallback"),
                "domain_batch_limits": policy.get("domain_batch_limits", {}),
                "intent_batch_limits": policy.get("intent_batch_limits", {}),
                "promotion_rules": policy.get("promotion_rules", {}),
                "degradation_rules": policy.get("degradation_rules", {}),
                "conflict_watch_rules": policy.get("conflict_watch_rules", {}),
            },
            "suggested": len(candidates),
            "suggested_items": suggested_items,
            "approved": len(events),
            "rejected": [],
            "omitted": omitted,
            "domain_counts": dict(domain_counts),
            "intent_counts": dict(intent_counts),
            "planned": len(events),
            "applied": 0 if dry_run or review_only else len(events),
            "promoted": sum(1 for item in events if item["action"] == "promote"),
            "degraded": sum(1 for item in events if item["action"] == "degrade"),
            "conflict_watch_marked": sum(1 for item in events if item["action"] == "watch_conflict"),
            "events": events,
            "summary": compacted,
        }
        record_event("adaptation", "Consolidated memory candidates", **summary)
        if not dry_run:
            self.compact_feedback()
        return summary

    def create_consolidation_review_queue(
        self,
        max_items: int | None = None,
        candidate_type: str = "all",
        domain: str | None = None,
        intent: str | None = None,
        dry_run: bool = False,
    ) -> dict[str, object]:
        plan = self.consolidate_memory(
            dry_run=True,
            max_items=max_items,
            candidate_type=candidate_type,
            domain=domain,
            intent=intent,
            review_only=True,
        )
        queue_token = f"review_{int(time.time() * 1000)}"
        suggested: list[dict[str, object]] = []
        for index, event in enumerate(plan.get("events", []), start=1):
            if not isinstance(event, dict):
                continue
            memory_id = str(event.get("memory_id", ""))
            review = event.get("review", {}) if isinstance(event.get("review", {}), dict) else {}
            candidate = event.get("candidate", {}) if isinstance(event.get("candidate", {}), dict) else {}
            suggested.append(
                {
                    "review_id": _review_id(memory_id, index),
                    "memory_id": memory_id,
                    "action": event.get("action", ""),
                    "candidate": candidate,
                    "content_preview": review.get("content_preview", ""),
                    "status": "suggested",
                    "reason": "candidate_from_adaptation_summary",
                }
            )
        row = {
            "event_type": "review_queue",
            "queue_token": queue_token,
            "run_id": queue_token,
            "timestamp": time.time(),
            "dry_run": dry_run,
            "filters": plan.get("filters", {}),
            "governance_policy": plan.get("governance_policy", {}),
            "suggested": suggested,
            "rejected": [],
            "omitted": plan.get("omitted", []),
            "summary": {
                "suggested": len(suggested),
                "omitted": len(plan.get("omitted", [])) if isinstance(plan.get("omitted", []), list) else 0,
            },
        }
        if not dry_run:
            _append_jsonl(self.review_queue_path, row)
        return row

    def apply_review_queue(
        self,
        queue_token: str,
        approve_review_ids: list[str] | None = None,
        reject_review_ids: list[str] | None = None,
        approve_all: bool = False,
        dry_run: bool = True,
        max_items: int | None = None,
    ) -> dict[str, object]:
        queues = [
            row for row in iter_jsonl(self.review_queue_path)
            if row.get("event_type") == "review_queue" and str(row.get("queue_token", "")) == queue_token
        ]
        if not queues:
            return {"dry_run": dry_run, "applied": 0, "error": "review_queue_not_found", "queue_token": queue_token}
        queue = queues[-1]
        suggested = [item for item in queue.get("suggested", []) if isinstance(item, dict)]
        approve_set = {item for item in (approve_review_ids or []) if item}
        reject_set = {item for item in (reject_review_ids or []) if item}
        approved_items: list[dict[str, object]] = []
        rejected_items: list[dict[str, object]] = []
        omitted_review_items: list[dict[str, object]] = []

        for item in suggested:
            review_id = str(item.get("review_id", ""))
            if review_id in reject_set:
                rejected = dict(item)
                rejected["status"] = "rejected"
                rejected["reason"] = "explicit_review_reject"
                rejected_items.append(rejected)
            elif approve_all or review_id in approve_set:
                approved = dict(item)
                approved["status"] = "approved"
                approved["reason"] = "explicit_review_approval"
                approved_items.append(approved)
            else:
                omitted = dict(item)
                omitted["status"] = "omitted"
                omitted["reason"] = "not_approved_from_review_queue"
                omitted_review_items.append(omitted)

        filters = queue.get("filters", {}) if isinstance(queue.get("filters", {}), dict) else {}
        approved_memory_ids = [str(item.get("memory_id", "")) for item in approved_items if item.get("memory_id")]
        result = self.consolidate_memory(
            dry_run=dry_run,
            max_items=max_items if max_items is not None else int(filters.get("max_items", 0) or 0) or None,
            candidate_type=str(filters.get("candidate_type", "all") or "all"),
            domain=str(filters.get("domain") or "") or None,
            intent=str(filters.get("intent") or "") or None,
            review_only=False,
            approved_ids=approved_memory_ids,
        )
        result["review_queue"] = {
            "queue_token": queue_token,
            "approve_all": approve_all,
            "approved_review_ids": [item.get("review_id", "") for item in approved_items],
            "rejected_review_ids": [item.get("review_id", "") for item in rejected_items],
            "omitted_review_ids": [item.get("review_id", "") for item in omitted_review_items],
            "approved": approved_items,
            "rejected": rejected_items,
            "omitted": omitted_review_items,
        }
        result["approved"] = len(approved_items)
        result["rejected"] = rejected_items
        if not dry_run:
            _append_jsonl(
                self.review_queue_path,
                {
                    "event_type": "review_decision",
                    "queue_token": queue_token,
                    "run_id": result.get("run_id", ""),
                    "timestamp": time.time(),
                    "dry_run": False,
                    "approved": approved_items,
                    "rejected": rejected_items,
                    "omitted": omitted_review_items,
                    "consolidation_run_id": result.get("run_id", ""),
                },
            )
        return result

    def revert_consolidation(
        self,
        run_id: str | None = None,
        last_run: bool = False,
        dry_run: bool = False,
    ) -> dict[str, object]:
        if self.memory_store is None:
            return {"reverted": 0, "dry_run": dry_run, "error": "memory_store_not_configured"}
        ledger_rows = list(iter_jsonl(self.consolidation_ledger_path))
        consolidation_rows = [
            row for row in ledger_rows
            if row.get("event_type", "consolidation") == "consolidation" and not row.get("dry_run")
        ]
        reverted_runs = {
            str(row.get("reverted_run_id", ""))
            for row in ledger_rows
            if row.get("event_type") == "consolidation_revert" and not row.get("dry_run")
        }
        target_run = run_id
        if last_run or not target_run:
            for row in reversed(consolidation_rows):
                candidate = str(row.get("run_id", ""))
                if candidate and candidate not in reverted_runs:
                    target_run = candidate
                    break
        if not target_run:
            return {"reverted": 0, "dry_run": dry_run, "error": "no_revertible_consolidation_found"}
        if target_run in reverted_runs and not dry_run:
            return {"reverted": 0, "dry_run": dry_run, "run_id": target_run, "error": "consolidation_already_reverted"}

        memories = {item.memory_id: item for item in self.memory_store.all_items()}
        targets = [row for row in consolidation_rows if str(row.get("run_id", "")) == target_run]
        revert_run_id = f"consolidation_revert_{int(time.time() * 1000)}"
        reverted: list[dict[str, object]] = []
        skipped: list[dict[str, object]] = []

        for row in reversed(targets):
            memory_id = str(row.get("memory_id", ""))
            before = row.get("before", {})
            if memory_id not in memories:
                skipped.append({"memory_id": memory_id, "reason": "memory_not_found"})
                continue
            if not isinstance(before, dict) or "gravity_score" not in before or "confidence" not in before:
                skipped.append({"memory_id": memory_id, "reason": "missing_before_values"})
                continue
            item = memories[memory_id]
            restored = {
                "gravity_score": round(float(before["gravity_score"]), 4),
                "confidence": round(float(before["confidence"]), 4),
                "semantic_tags": list(before.get("semantic_tags", item.semantic_tags)) if isinstance(before.get("semantic_tags", []), list) else list(item.semantic_tags),
            }
            event = {
                "event_type": "consolidation_revert",
                "run_id": revert_run_id,
                "reverted_run_id": target_run,
                "memory_id": memory_id,
                "before": {
                    "gravity_score": item.gravity_score,
                    "confidence": item.confidence,
                    "semantic_tags": list(item.semantic_tags),
                },
                "after": restored,
                "reason": "explicit_consolidation_revert",
                "timestamp": time.time(),
                "dry_run": dry_run,
            }
            reverted.append(event)
            if not dry_run:
                item.gravity_score = restored["gravity_score"]
                item.confidence = restored["confidence"]
                item.semantic_tags = list(restored["semantic_tags"])
                self.memory_store.update(item)
                _append_jsonl(self.consolidation_ledger_path, event)

        summary = {
            "run_id": revert_run_id,
            "reverted_run_id": target_run,
            "dry_run": dry_run,
            "reverted": 0 if dry_run else len(reverted),
            "planned": len(reverted),
            "skipped": skipped,
            "events": reverted,
        }
        record_event("adaptation", "Reverted memory consolidation", **summary)
        self.compact_feedback()
        return summary

    def cleanup_consolidation_ledger(
        self,
        keep_latest: int | None = None,
        max_age_seconds: float | None = None,
        max_bytes: int | None = None,
        dry_run: bool = True,
    ) -> dict[str, object]:
        rows = list(iter_jsonl(self.consolidation_ledger_path))
        now = time.time()
        retained = list(rows)
        removed_reasons: Counter[str] = Counter()

        if max_age_seconds and max_age_seconds > 0:
            fresh: list[dict[str, object]] = []
            for row in retained:
                timestamp = float(row.get("timestamp", now) or now)
                if now - timestamp > max_age_seconds:
                    removed_reasons["age"] += 1
                else:
                    fresh.append(row)
            retained = fresh

        if keep_latest and keep_latest > 0 and len(retained) > keep_latest:
            removed_reasons["count"] += len(retained) - keep_latest
            retained = retained[-keep_latest:]

        if max_bytes and max_bytes > 0:
            while retained and _jsonl_size(retained) > max_bytes:
                retained.pop(0)
                removed_reasons["size"] += 1

        summary = {
            "dry_run": dry_run,
            "before": len(rows),
            "after": len(retained),
            "removed": len(rows) - len(retained),
            "removed_reasons": dict(removed_reasons),
            "keep_latest": keep_latest,
            "max_age_seconds": max_age_seconds,
            "max_bytes": max_bytes,
        }
        if not dry_run:
            with self.consolidation_ledger_path.open("w", encoding="utf-8") as handle:
                for row in retained:
                    handle.write(json.dumps(row, ensure_ascii=False) + "\n")
            self.compact_feedback()
        record_event("adaptation", "Cleaned consolidation ledger", **summary)
        return summary

    def cleanup_adaptation_history(
        self,
        keep_latest: int | None = None,
        max_age_seconds: float | None = None,
        max_bytes: int | None = None,
        dry_run: bool = True,
    ) -> dict[str, object]:
        ledger_result = _cleanup_jsonl_rows(
            self.ledger_path,
            keep_latest=keep_latest,
            max_age_seconds=max_age_seconds,
            max_bytes=max_bytes,
            dry_run=dry_run,
        )
        summary_history_result = _cleanup_jsonl_rows(
            self.summary_history_path,
            keep_latest=keep_latest,
            max_age_seconds=max_age_seconds,
            max_bytes=max_bytes,
            dry_run=dry_run,
        )
        summary = {
            "dry_run": dry_run,
            "adaptation_ledger": ledger_result,
            "summary_history": summary_history_result,
        }
        record_event("adaptation", "Cleaned adaptation history", **summary)
        return summary

    def reinforce_memory(self, memory_id: str, reason: str, score: float) -> AdaptationSignal:
        return reinforce_memory(memory_id, reason, score)

    def degrade_memory(self, memory_id: str, reason: str, score: float) -> AdaptationSignal:
        return degrade_memory(memory_id, reason, score)

    def flag_conflict(self, memory_id_a: str, memory_id_b: str, reason: str) -> AdaptationSignal:
        return flag_conflict(memory_id_a, memory_id_b, reason)

    def mark_out_of_base(self, query: str, reason: str, score: float) -> AdaptationSignal:
        return mark_out_of_base(query, reason, score)


def build_adaptation_signals(
    query: str,
    context: EvidenceContext,
    support_eval: SupportEvaluation,
    report: EvaluationReport,
) -> list[AdaptationSignal]:
    signals: list[AdaptationSignal] = []

    for memory_id in context.support_snapshot.primary_evidence:
        if support_eval.primary_evidence_quality == "primary_correct":
            signals.append(reinforce_memory(memory_id, "primary_evidence_supported_response", report.primary_evidence_quality))
        elif support_eval.primary_evidence_quality in {"primary_weak", "primary_misleading"}:
            signals.append(degrade_memory(memory_id, support_eval.primary_evidence_quality, 1.0 - report.primary_evidence_quality))

    for memory_id in context.support_snapshot.support_evidence:
        if support_eval.support_evidence_quality == "support_helpful":
            signals.append(reinforce_memory(memory_id, "support_evidence_helpful", report.support_snapshot_quality))

    claim_rows = support_eval.native_claim_grounding or support_eval.explicit_claim_grounding
    claim_signal_count = 0
    for row in claim_rows:
        if claim_signal_count >= 4:
            break
        best = float(row.get("best", 0.0) or 0.0)
        if best < 0.18:
            continue
        winner = str(row.get("winner", ""))
        winner_memory_id = str(row.get("winner_memory_id", ""))
        primary_memory_id = str(row.get("primary_memory_id", ""))
        support_memory_id = str(row.get("support_memory_id", ""))
        primary_score = float(row.get("primary", 0.0) or 0.0)
        support_score = float(row.get("support", 0.0) or 0.0)
        source = "native_claim" if row.get("source") == "native_lattice" else "claim"
        if winner == "primary" and winner_memory_id:
            signals.append(reinforce_memory(winner_memory_id, f"{source}_supported", best))
            claim_signal_count += 1
        elif winner == "support" and winner_memory_id:
            signals.append(reinforce_memory(winner_memory_id, f"support_won_{source}", best))
            claim_signal_count += 1
            if primary_memory_id and primary_score + 0.12 < support_score:
                signals.append(degrade_memory(primary_memory_id, f"primary_lost_{source}", min(support_score - primary_score, 1.0)))
                claim_signal_count += 1
        elif support_memory_id and support_score >= 0.22:
            signals.append(reinforce_memory(support_memory_id, f"support_claim_evidence", support_score))
            claim_signal_count += 1

    for rejected in context.support_snapshot.rejected_evidence:
        memory_id = str(rejected.get("memory_id", ""))
        if memory_id:
            signals.append(degrade_memory(memory_id, str(rejected.get("reason", "rejected_evidence")), 0.35))

    for pair in context.contradiction.conflict_pairs:
        left = pair.get("left")
        right = pair.get("right")
        if left and right:
            signals.append(flag_conflict(left, right, pair.get("reason", "retrieval_conflict")))

    if context.out_of_base_suspicion >= 0.65:
        signals.append(mark_out_of_base(query, "evidence_context_out_of_base", context.out_of_base_suspicion))

    if report.used_tangential_contamination > 0:
        signals.append(mark_out_of_base(query, "tangential_evidence_used", report.used_tangential_contamination))

    return signals


def _signal_key(signal: dict[str, object]) -> str:
    return "|".join(
        str(signal.get(part, ""))
        for part in ["action", "memory_id", "memory_id_a", "memory_id_b", "query", "reason"]
    )


def _aggregate_signals(rows: list[dict[str, object]]) -> dict[str, object]:
    memory: dict[str, Counter] = defaultdict(Counter)
    conflicts: Counter[str] = Counter()
    conflict_meta: dict[str, dict[str, object]] = {}
    out_of_base: Counter[str] = Counter()
    for row in rows:
        context = row.get("evidence_context", {})
        domain = "general"
        intent = "generic"
        if isinstance(context, dict):
            domain = str(context.get("domain_family", "general") or "general")
            intent = str(context.get("intent", "generic") or "generic")
        query_family = f"{domain}:{intent}"
        timestamp = float(row.get("timestamp", time.time()) or time.time())
        for signal in row.get("signals", []):
            if not isinstance(signal, dict):
                continue
            action = str(signal.get("action", ""))
            reason = str(signal.get("reason", ""))
            memory_id = str(signal.get("memory_id") or "")
            if action in {"reinforce_memory", "degrade_memory"} and memory_id:
                memory[memory_id][action] += 1
                reasons = memory[memory_id].setdefault("reasons", set())
                if isinstance(reasons, set):
                    reasons.add(reason)
                domains = memory[memory_id].setdefault("domains", set())
                intents = memory[memory_id].setdefault("intents", set())
                if isinstance(domains, set):
                    domains.add(domain)
                if isinstance(intents, set):
                    intents.add(intent)
                if "claim" in reason:
                    if action == "reinforce_memory":
                        memory[memory_id]["claim_support"] += 1
                    elif action == "degrade_memory":
                        memory[memory_id]["claim_failures"] += 1
            elif action == "flag_conflict":
                left = str(signal.get("memory_id_a", ""))
                right = str(signal.get("memory_id_b", ""))
                pair = "|".join(sorted([left, right]))
                conflicts[pair] += 1
                meta = conflict_meta.setdefault(
                    pair,
                    {
                        "reasons": set(),
                        "domains": set(),
                        "intents": set(),
                        "query_families": set(),
                        "last_seen": 0.0,
                    },
                )
                if isinstance(meta.get("reasons"), set):
                    meta["reasons"].add(reason)
                if isinstance(meta.get("domains"), set):
                    meta["domains"].add(domain)
                if isinstance(meta.get("intents"), set):
                    meta["intents"].add(intent)
                if isinstance(meta.get("query_families"), set):
                    meta["query_families"].add(query_family)
                meta["last_seen"] = max(float(meta.get("last_seen", 0.0)), timestamp)
            elif action == "mark_out_of_base":
                out_of_base[str(signal.get("query", ""))] += 1
    return {"memory": memory, "conflicts": conflicts, "conflict_meta": conflict_meta, "out_of_base": out_of_base}


def _filter_rows(
    rows: list[dict[str, object]],
    limit: int = 20,
    memory_id: str | None = None,
    run_id: str | None = None,
    action: str | None = None,
    event_type: str | None = None,
) -> list[dict[str, object]]:
    filtered: list[dict[str, object]] = []
    for row in rows:
        if memory_id and memory_id not in _row_memory_ids(row):
            continue
        if run_id and str(row.get("run_id", "")) != run_id and str(row.get("reverted_run_id", "")) != run_id:
            continue
        if action and str(row.get("action", "")) != action:
            continue
        if event_type and str(row.get("event_type", "")) != event_type:
            continue
        filtered.append(row)
    if limit > 0:
        return filtered[-limit:]
    return filtered


def _row_memory_ids(row: dict[str, object]) -> set[str]:
    ids = {str(row.get("memory_id", ""))} if row.get("memory_id") else set()
    for key in ["suggested", "approved", "rejected", "omitted", "events"]:
        items = row.get(key, [])
        if not isinstance(items, list):
            continue
        for item in items:
            if isinstance(item, dict) and item.get("memory_id"):
                ids.add(str(item["memory_id"]))
    return ids


def _filter_history_rows(
    rows: list[dict[str, object]],
    limit: int = 20,
    memory_id: str | None = None,
    run_id: str | None = None,
    domain: str | None = None,
    intent: str | None = None,
    since_seconds: float | None = None,
) -> list[dict[str, object]]:
    filtered: list[dict[str, object]] = []
    cutoff = time.time() - since_seconds if since_seconds and since_seconds > 0 else None
    for row in rows:
        if cutoff is not None and float(row.get("timestamp", 0.0) or 0.0) < cutoff:
            continue
        if run_id and str(row.get("run_id", "")) != run_id and str(row.get("summary_id", "")) != run_id:
            continue
        if memory_id:
            memory_ids = row.get("memory_ids", [])
            if not isinstance(memory_ids, list) or memory_id not in {str(item) for item in memory_ids}:
                continue
        if domain:
            domains = row.get("domains", [])
            if not isinstance(domains, list) or domain not in {str(item) for item in domains}:
                continue
        if intent:
            intents = row.get("intents", [])
            if not isinstance(intents, list) or intent not in {str(item) for item in intents}:
                continue
        filtered.append(row)
    if limit > 0:
        return filtered[-limit:]
    return filtered


def _conflict_pair_records(
    conflicts: Counter[str],
    conflict_meta: object,
    policy: dict[str, object] | None = None,
) -> list[ConflictPairRecord]:
    policy = policy or ADAPTATION_POLICY
    meta_map = conflict_meta if isinstance(conflict_meta, dict) else {}
    records: list[ConflictPairRecord] = []
    watch_rules = policy.get("conflict_watch_rules", {})
    active_occurrences = int(watch_rules.get("active_occurrences", policy.get("conflict_penalty_threshold", 2))) if isinstance(watch_rules, dict) else 2
    stale_after_days = float(watch_rules.get("stale_after_days", 45)) if isinstance(watch_rules, dict) else 45.0
    now = time.time()
    for pair_key, count in conflicts.items():
        parts = [part for part in pair_key.split("|") if part]
        if len(parts) != 2:
            continue
        meta = meta_map.get(pair_key, {}) if isinstance(meta_map, dict) else {}
        domains = sorted(meta.get("domains", set())) if isinstance(meta, dict) and isinstance(meta.get("domains", set()), set) else []
        intents = sorted(meta.get("intents", set())) if isinstance(meta, dict) and isinstance(meta.get("intents", set()), set) else []
        query_families = sorted(meta.get("query_families", set())) if isinstance(meta, dict) and isinstance(meta.get("query_families", set()), set) else []
        reasons = sorted(meta.get("reasons", set())) if isinstance(meta, dict) and isinstance(meta.get("reasons", set()), set) else []
        last_seen = float(meta.get("last_seen", 0.0)) if isinstance(meta, dict) else 0.0
        stale = bool(last_seen and stale_after_days > 0 and (now - last_seen) > stale_after_days * 86400)
        status = "active" if count >= active_occurrences and not stale else "stale" if stale else "observed"
        relevance_hints = []
        if domains:
            relevance_hints.append(f"domain:{domains[0]}")
        if intents:
            relevance_hints.append(f"intent:{intents[0]}")
        relevance_hints.extend(reasons[:2])
        records.append(
            ConflictPairRecord(
                conflict_pair_id=_conflict_pair_id(parts[0], parts[1]),
                memory_id_a=parts[0],
                memory_id_b=parts[1],
                support_count=int(count),
                occurrences=int(count),
                last_seen=last_seen,
                status=status,
                domain_family=domains[0] if domains else "general",
                intent=intents[0] if intents else "generic",
                reasons=reasons,
                related_domains=domains,
                related_intents=intents,
                relevance_hints=relevance_hints[:5],
                last_query_family=query_families[-1] if query_families else (f"{domains[0]}:{intents[0]}" if domains and intents else ""),
                recency_status="stale" if stale else "recent",
            )
        )
    records.sort(key=lambda item: (item.status != "active", -item.occurrences, item.conflict_pair_id))
    return records


def _conflict_pair_id(left: str, right: str) -> str:
    raw = "|".join(sorted([left, right]))
    return "conflict_" + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def _filter_candidates(
    candidates: object,
    memory_id: str | None = None,
    limit: int = 20,
) -> list[dict[str, object]]:
    if not isinstance(candidates, list):
        return []
    result = [
        item for item in candidates
        if isinstance(item, dict) and (not memory_id or str(item.get("memory_id", "")) == memory_id)
    ]
    if limit > 0:
        return result[:limit]
    return result


def _candidate_domain(candidate: dict[str, object]) -> str:
    domains = candidate.get("domains", [])
    if isinstance(domains, list) and domains:
        return str(domains[0])
    return str(candidate.get("primary_domain", "general") or "general")


def _candidate_intent(candidate: dict[str, object]) -> str:
    intents = candidate.get("intents", [])
    if isinstance(intents, list) and intents:
        return str(intents[0])
    return str(candidate.get("primary_intent", "generic") or "generic")


def _domain_batch_limit(domain: str, policy: dict[str, object] | None = None) -> int:
    source = policy or ADAPTATION_POLICY
    limits = source.get("domain_batch_limits", {})
    if isinstance(limits, dict):
        return int(limits.get(domain, limits.get("general", 3)))
    return 3


def _intent_batch_limit(intent: str, policy: dict[str, object] | None = None) -> int:
    source = policy or ADAPTATION_POLICY
    limits = source.get("intent_batch_limits", {})
    if isinstance(limits, dict):
        return int(limits.get(intent, limits.get("generic", 3)))
    return 3


def _review_id(memory_id: str, index: int) -> str:
    suffix = hashlib.sha1(f"{index}:{memory_id}".encode("utf-8")).hexdigest()[:6]
    return f"rq_{index:03d}_{suffix}"


def _preview(text: str, limit: int = 180) -> str:
    normalized = " ".join(str(text).split())
    if len(normalized) <= limit:
        return normalized
    return normalized[: max(limit - 3, 0)].rstrip() + "..."


def _last_adjustment(rows: list[dict[str, object]]) -> dict[str, object]:
    for row in reversed(rows):
        if row.get("event_type", "adjustment") == "adjustment" and not row.get("dry_run"):
            return {
                "run_id": row.get("run_id", ""),
                "action": row.get("action", ""),
                "delta": row.get("delta", {}),
                "timestamp": row.get("timestamp", 0.0),
            }
    return {}


def _last_run_id(rows: list[dict[str, object]]) -> str:
    adjustment = _last_adjustment(rows)
    return str(adjustment.get("run_id", "")) if adjustment else ""


def _is_revertible(rows: list[dict[str, object]]) -> bool:
    adjustment_runs = [
        str(row.get("run_id", ""))
        for row in rows
        if row.get("event_type", "adjustment") == "adjustment" and not row.get("dry_run")
    ]
    reverted = {
        str(row.get("reverted_run_id", ""))
        for row in rows
        if row.get("event_type") == "revert" and not row.get("dry_run")
    }
    return any(run_id and run_id not in reverted for run_id in adjustment_runs)


def _append_jsonl(path: Path, row: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def _jsonl_size(rows: list[dict[str, object]]) -> int:
    return sum(len(json.dumps(row, ensure_ascii=False)) + 1 for row in rows)


def _summary_history_row(summary: dict[str, object]) -> dict[str, object]:
    memory_summary = summary.get("memory_summary", {})
    memory_ids = sorted(memory_summary.keys()) if isinstance(memory_summary, dict) else []
    domain_summary = summary.get("domain_summary", {})
    intent_summary = summary.get("intent_summary", {})
    governance_policy = summary.get("governance_policy", {})
    updated_at = float(summary.get("updated_at", time.time()) or time.time())
    return {
        "timestamp": time.time(),
        "updated_at": updated_at,
        "summary_id": f"summary_{int(updated_at * 1000)}",
        "run_id": f"summary_{int(updated_at * 1000)}",
        "memory_count": len(summary.get("memory_summary", {})) if isinstance(summary.get("memory_summary"), dict) else 0,
        "query_count": len(summary.get("query_summary", {})) if isinstance(summary.get("query_summary"), dict) else 0,
        "memory_ids": memory_ids[:80],
        "domains": sorted(domain_summary.keys()) if isinstance(domain_summary, dict) else [],
        "intents": sorted(intent_summary.keys()) if isinstance(intent_summary, dict) else [],
        "promotion_candidates": len(summary.get("memory_promotion_candidates", [])) if isinstance(summary.get("memory_promotion_candidates"), list) else 0,
        "degradation_candidates": len(summary.get("memory_degradation_candidates", [])) if isinstance(summary.get("memory_degradation_candidates"), list) else 0,
        "conflict_watch": len(summary.get("memory_conflict_watchlist", [])) if isinstance(summary.get("memory_conflict_watchlist"), list) else 0,
        "conflict_pairs": len(summary.get("conflict_pairs", [])) if isinstance(summary.get("conflict_pairs"), list) else 0,
        "domain_summary": domain_summary if isinstance(domain_summary, dict) else {},
        "intent_summary": intent_summary if isinstance(intent_summary, dict) else {},
        "governance_policy_version": governance_policy.get("version", "fallback") if isinstance(governance_policy, dict) else "fallback",
        "signal_counts": summary.get("signal_counts", {}),
    }


def _cleanup_jsonl_rows(
    path: Path,
    keep_latest: int | None = None,
    max_age_seconds: float | None = None,
    max_bytes: int | None = None,
    dry_run: bool = True,
) -> dict[str, object]:
    rows = list(iter_jsonl(path))
    now = time.time()
    retained = list(rows)
    removed_reasons: Counter[str] = Counter()

    if max_age_seconds and max_age_seconds > 0:
        fresh: list[dict[str, object]] = []
        for row in retained:
            timestamp = float(row.get("timestamp", now) or now)
            if now - timestamp > max_age_seconds:
                removed_reasons["age"] += 1
            else:
                fresh.append(row)
        retained = fresh

    if keep_latest and keep_latest > 0 and len(retained) > keep_latest:
        removed_reasons["count"] += len(retained) - keep_latest
        retained = retained[-keep_latest:]

    if max_bytes and max_bytes > 0:
        while retained and _jsonl_size(retained) > max_bytes:
            retained.pop(0)
            removed_reasons["size"] += 1

    if not dry_run:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as handle:
            for row in retained:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    return {
        "path": str(path),
        "before": len(rows),
        "after": len(retained),
        "removed": len(rows) - len(retained),
        "removed_reasons": dict(removed_reasons),
    }
