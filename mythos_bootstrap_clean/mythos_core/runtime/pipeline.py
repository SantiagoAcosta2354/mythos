from __future__ import annotations

import json
import time

from mythos_core.echo.update_policy import choose_update_action
from mythos_core.glyph.compressor import build_glyph_chunks
from mythos_core.glyph.semantic_chunker import chunk_text
from mythos_core.habit.compiler import compile_candidate
from mythos_core.habit.detector import collect_candidates
from mythos_core.habit.validator import validate_habit
from mythos_core.prism.benchmark_runner import run_internal_benchmarks
from mythos_core.prism.evaluator import evaluate_response
from mythos_core.runtime.adaptation import build_adaptation_signals
from mythos_core.runtime.session import MythosSession
from mythos_core.lattice.synthesis import assess_evidence, build_lattice_claims
from mythos_core.shared.ids import new_id
from mythos_core.shared.logging import recent_events, record_event
from mythos_core.shared.query_analysis import analyze_query
from mythos_core.shared.types import CognitiveRequest, EvidenceSignal, InferenceResult, SupportSnapshot


def ingest_text(session: MythosSession, text: str, source_name: str = "unknown") -> dict[str, object]:
    chunks = chunk_text(text, max_sentences=session.settings.max_chunk_sentences)
    glyph_chunks = build_glyph_chunks(
        text_chunks=chunks,
        source_ref=source_name,
        compression_level=session.quantization_policy.compression_level,
    )
    manifest = session.glyph_storage.write_shard(glyph_chunks, domain="ingest")

    stored = []
    for chunk in glyph_chunks:
        item = session.memory_store.store(
            content=chunk.content,
            memory_type="semantic",
            source_ref=source_name,
            confidence=0.85,
            gravity_score=0.55,
        )
        stored.append(item.memory_id)

    return {
        "source": source_name,
        "chunk_count": len(glyph_chunks),
        "memory_items_created": len(stored),
        "manifest": manifest,
    }


def _record_history(session: MythosSession, request_text: str, response_text: str, report: dict[str, object]) -> None:
    row = {
        "request_text": request_text,
        "response_text": response_text,
        "report": report,
        "timestamp": time.time(),
    }
    with session.paths.history_file.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def run_request(
    session: MythosSession,
    text: str,
    allow_learning: bool = False,
    budget_hint: str = "balanced",
    persist: bool = True,
) -> InferenceResult:
    request = CognitiveRequest(
        request_id=new_id("req"),
        text=text,
        allow_learning=allow_learning,
        budget_hint=budget_hint,
        timestamp=time.time(),
    )

    plan = session.aion.create_plan(request)
    memories = []

    if plan.memory_mode == "none":
        _, probe_score = session.retriever.probe(text, top_k=2)
        if probe_score >= 0.55:
            plan.route = "memory_augmented"
            plan.memory_mode = "semantic+episodic"
            plan.lattice_mode = "augmented"
            plan.depth = max(plan.depth, 2)

    if plan.memory_mode != "none":
        memories = session.retriever.retrieve(
            text,
            top_k=session.settings.top_k_memories,
            include_episodic=True,
            update_access=persist,
        )
    memories = _bridge_retrieval_event_memories(session, text, memories)
    if memories:
        if plan.memory_mode == "none":
            plan.route = "memory_augmented"
            plan.memory_mode = "semantic+episodic"
            plan.lattice_mode = "augmented"
            plan.depth = max(plan.depth, 2)
            session.aion.last_trace["route"] = plan.route
            session.aion.last_trace["memory_mode"] = plan.memory_mode
            session.aion.last_trace["lattice_mode"] = plan.lattice_mode
            session.aion.last_trace.setdefault("reasons", []).append("retrieval bridge found usable support")
        _mark_conflict_watch_from_retrieval(memories)
    rift_details = _latest_rift_details(text)
    query_profile = analyze_query(text)
    evidence_assessment = assess_evidence(memories, query_profile)
    _strengthen_evidence_assessment_from_retrieval(evidence_assessment, rift_details, memories)
    _attach_support_snapshot_snippets(evidence_assessment, rift_details, memories)
    lattice_claims = build_lattice_claims(text, memories, query_profile, assessment=evidence_assessment)
    evidence_assessment.native_claims = lattice_claims
    evidence_context = evidence_assessment.to_context()
    session.aion.update_epistemic_policy(
        evidence_status=evidence_assessment.status,
        conflict_strength=evidence_assessment.conflict_strength,
        out_of_base_suspicion=evidence_assessment.out_of_base_suspicion,
        evidence_context=evidence_context,
    )

    habits = session.habit_registry.match(text, limit=3)
    response_text = session.lattice.process(
        request=request,
        plan=plan,
        memories=memories,
        habits=habits,
        evidence_assessment=evidence_assessment,
    )
    report = evaluate_response(
        text,
        response_text,
        plan,
        memories,
        habits,
        evidence_context=evidence_context,
        native_claims=lattice_claims,
    )
    support_eval = None
    try:
        from mythos_core.shared.evidence import evaluate_support_snapshot

        support_eval = evaluate_support_snapshot(
            evidence_context.support_snapshot,
            evidence_context.signals,
            memories,
            response_text,
            native_claims=lattice_claims,
        )
        adaptation_signals = build_adaptation_signals(text, evidence_context, support_eval, report)
        report.adaptation_recommendations = [signal.to_dict() for signal in adaptation_signals]
    except Exception:
        adaptation_signals = []

    decision = choose_update_action(
        request_text=text,
        response_text=response_text,
        report=report,
        plan=plan,
        memory_count=len(memories),
    )
    retrieval_competition_audit = [
        row for row in rift_details.get("competition_audit", []) if isinstance(row, dict)
    ] if rift_details else []
    if persist:
        session.replay.add(
            {
                "request_text": text,
                "response_text": response_text,
                "report": report.to_dict(),
                "evidence_context": evidence_context.to_dict(),
                "lattice_claims": [claim.to_dict() for claim in lattice_claims],
                "retrieval_competition_audit": retrieval_competition_audit,
                "support_evaluation": support_eval.to_dict() if support_eval else {},
                "adaptation_signals": [signal.to_dict() for signal in adaptation_signals],
                "decision": decision.to_dict(),
            }
        )
        if adaptation_signals:
            session.adaptation_log.append(
                {
                    "request_text": text,
                    "evidence_context": evidence_context.to_dict(),
                    "lattice_claims": [claim.to_dict() for claim in lattice_claims],
                    "support_evaluation": support_eval.to_dict() if support_eval else {},
                    "report": report.to_dict(),
                    "signals": [signal.to_dict() for signal in adaptation_signals],
                }
            )
    if persist and plan.should_learn and decision.action != "no_update":
        session.echo_learner.apply(decision, text, response_text, report)

    if persist:
        _persist_retrieval_competition_audit(session, text, rift_details, memories)
        _record_history(session, text, response_text, report.to_dict())
    return InferenceResult(
        response_text=response_text,
        plan=plan,
        report=report,
        memories=memories,
        habits=habits,
        lattice_claims=lattice_claims,
        retrieval_competition_audit=retrieval_competition_audit,
    )


def _latest_rift_details(query: str | None = None) -> dict[str, object]:
    events = recent_events("rift")
    if not events:
        return {}
    if query:
        for event in reversed(events):
            details = event.details
            if str(details.get("query", "")) == query:
                return details
    return events[-1].details


def _signal_from_dict(row: dict[str, object]) -> EvidenceSignal:
    return EvidenceSignal(
        memory_id=str(row.get("memory_id", "")),
        role=str(row.get("role", "")),
        raw_score=float(row.get("raw_score", 0.0) or 0.0),
        score=float(row.get("score", 0.0) or 0.0),
        coverage=float(row.get("coverage", 0.0) or 0.0),
        target_coverage=float(row.get("target_coverage", 0.0) or 0.0),
        out_of_base_suspicion=float(row.get("out_of_base_suspicion", 0.0) or 0.0),
        intent_alignment=float(row.get("intent_alignment", 0.0) or 0.0),
        semantic_match=float(row.get("semantic_match", 0.0) or 0.0),
        rejection_reason=str(row.get("rejection_reason", "")),
    )


def _snapshot_from_dict(row: dict[str, object]) -> SupportSnapshot:
    rejected = [
        {"memory_id": str(item.get("memory_id", "")), "role": str(item.get("role", "")), "reason": str(item.get("reason", ""))}
        for item in row.get("rejected_evidence", [])
        if isinstance(item, dict)
    ]
    return SupportSnapshot(
        primary_evidence=[str(item) for item in row.get("primary_evidence", []) if str(item)],
        support_evidence=[str(item) for item in row.get("support_evidence", []) if str(item)],
        rejected_evidence=rejected,
        evidence_snippets=[
            item for item in row.get("evidence_snippets", [])
            if isinstance(item, dict)
        ][:8],
    )


def _usable_rift_memory_ids(details: dict[str, object], min_score: float = 0.30) -> list[str]:
    ids: list[str] = []

    def add(memory_id: object) -> None:
        value = str(memory_id or "")
        if value and value not in ids:
            ids.append(value)

    snapshot = details.get("support_snapshot", {})
    if isinstance(snapshot, dict):
        for memory_id in snapshot.get("primary_evidence", []):
            add(memory_id)
        for memory_id in snapshot.get("support_evidence", []):
            add(memory_id)
    for row in details.get("top_matches", []):
        if not isinstance(row, dict):
            continue
        if float(row.get("score", 0.0) or 0.0) >= min_score:
            add(row.get("memory_id"))
    for row in details.get("evidence_roles", []):
        if not isinstance(row, dict):
            continue
        if row.get("rejection_reason"):
            continue
        if str(row.get("role", "")) in {"central", "support"} and float(row.get("score", 0.0) or 0.0) >= min_score:
            add(row.get("memory_id"))
    return ids


def _bridge_retrieval_event_memories(session: MythosSession, query: str, memories: list) -> list:
    details = _latest_rift_details(query)
    if not details:
        return memories
    wanted_ids = _usable_rift_memory_ids(details)
    if not wanted_ids:
        return memories
    existing = {memory.memory_id for memory in memories}
    if all(memory_id in existing for memory_id in wanted_ids):
        return memories
    memory_map = {memory.memory_id: memory for memory in session.memory_store.all_items()}
    bridged = list(memories)
    for memory_id in wanted_ids:
        if memory_id in existing:
            continue
        memory = memory_map.get(memory_id)
        if memory:
            bridged.append(memory)
            existing.add(memory_id)
    return bridged


def _merge_snapshot(left: SupportSnapshot, right: SupportSnapshot) -> SupportSnapshot:
    primary = list(left.primary_evidence)
    support = list(left.support_evidence)
    rejected = list(left.rejected_evidence)
    snippets = list(left.evidence_snippets)
    for memory_id in right.primary_evidence:
        if memory_id not in primary:
            primary.append(memory_id)
    for memory_id in right.support_evidence:
        if memory_id not in support and memory_id not in primary:
            support.append(memory_id)
    known_rejected = {str(item.get("memory_id", "")) for item in rejected if isinstance(item, dict)}
    for item in right.rejected_evidence:
        memory_id = str(item.get("memory_id", ""))
        if memory_id and memory_id not in known_rejected:
            rejected.append(item)
            known_rejected.add(memory_id)
    known_snippets = {str(item.get("memory_id", "")) + ":" + str(item.get("role", "")) for item in snippets if isinstance(item, dict)}
    for item in right.evidence_snippets:
        if not isinstance(item, dict):
            continue
        key = str(item.get("memory_id", "")) + ":" + str(item.get("role", ""))
        if key not in known_snippets:
            snippets.append(item)
            known_snippets.add(key)
    return SupportSnapshot(
        primary_evidence=primary[:4],
        support_evidence=support[:4],
        rejected_evidence=rejected[:4],
        evidence_snippets=snippets[:8],
    )


def _short_snippet(text: str, limit: int = 180) -> str:
    clean = " ".join(str(text).split())
    if len(clean) <= limit:
        return clean
    return clean[: max(0, limit - 3)].rstrip() + "..."


def _memory_tag_value(memory, prefix: str) -> str:
    for tag in getattr(memory, "semantic_tags", []):
        raw = str(tag)
        if raw.startswith(prefix):
            return raw.split(prefix, 1)[1]
    return ""


def _source_kind_from_memory(memory) -> str:
    subkind = _memory_tag_value(memory, "study:source_subkind:")
    if subkind:
        return subkind
    kind = _memory_tag_value(memory, "study:source_kind:")
    if kind:
        return kind
    source_ref = str(getattr(memory, "source_ref", "") or "")
    if source_ref.startswith("study:"):
        parts = source_ref.split(":")
        if len(parts) >= 4:
            return parts[3]
        if len(parts) >= 3:
            return parts[2]
    return ""


def _attach_support_snapshot_snippets(assessment, details: dict[str, object], memories: list) -> None:
    if not memories:
        return
    context = assessment.to_context()
    snapshot = context.support_snapshot
    memory_map = {memory.memory_id: memory for memory in memories}
    role_by_id: dict[str, str] = {}
    for memory_id in snapshot.primary_evidence:
        role_by_id.setdefault(str(memory_id), "primary")
    for memory_id in snapshot.support_evidence:
        role_by_id.setdefault(str(memory_id), "support")
    for item in snapshot.rejected_evidence:
        if isinstance(item, dict):
            role_by_id.setdefault(str(item.get("memory_id", "")), "rejected")
    if not role_by_id:
        rows = details.get("evidence_roles", []) if isinstance(details, dict) else []
        for row in rows:
            if not isinstance(row, dict):
                continue
            memory_id = str(row.get("memory_id", ""))
            role = str(row.get("role", "support"))
            if memory_id and role in {"central", "support"}:
                role_by_id[memory_id] = "primary" if role == "central" else "support"
    snippets: list[dict[str, object]] = list(snapshot.evidence_snippets)
    known = {str(item.get("memory_id", "")) + ":" + str(item.get("role", "")) for item in snippets if isinstance(item, dict)}
    for memory_id, role in role_by_id.items():
        memory = memory_map.get(memory_id)
        if not memory:
            continue
        key = f"{memory_id}:{role}"
        if key in known:
            continue
        snippets.append(
            {
                "memory_id": memory_id,
                "role": role,
                "snippet": _short_snippet(memory.content),
                "source_ref": memory.source_ref,
                "source_kind": _source_kind_from_memory(memory),
                "trust_hint": _memory_tag_value(memory, "study:trust:"),
            }
        )
        known.add(key)
    snapshot.evidence_snippets = snippets[:8]
    context.support_snapshot = snapshot
    assessment.context = context
    if snippets:
        record_event("lattice", "Attached support snapshot snippets", **context.to_dict())


def _strengthen_evidence_assessment_from_retrieval(assessment, details: dict[str, object], memories: list) -> None:
    if not details:
        return
    usable_ids = _usable_rift_memory_ids(details)
    if not usable_ids:
        return

    context = assessment.to_context()
    signals_by_id = {signal.memory_id: signal for signal in context.signals}
    for row in details.get("evidence_roles", []):
        if isinstance(row, dict):
            signal = _signal_from_dict(row)
            if signal.memory_id and signal.memory_id not in signals_by_id:
                context.signals.append(signal)
                signals_by_id[signal.memory_id] = signal

    snapshot_row = details.get("support_snapshot", {})
    if isinstance(snapshot_row, dict):
        context.support_snapshot = _merge_snapshot(context.support_snapshot, _snapshot_from_dict(snapshot_row))

    usable_selected = [
        signal for signal in context.signals
        if signal.memory_id in usable_ids and signal.role in {"central", "support"} and not signal.rejection_reason
    ]
    if memories and usable_selected and assessment.status == "insufficient":
        assessment.status = "partial"
        assessment.confidence = max(assessment.confidence, min(max(signal.score for signal in usable_selected), 0.72))
        assessment.out_of_base_suspicion = min(assessment.out_of_base_suspicion, 0.58)
        assessment.notes = [note for note in assessment.notes if note != "No active memory matched the request."]
        assessment.notes.append("Retrieved study support was bridged into the final evidence context.")

    competition_rows = [row for row in details.get("competition_audit", []) if isinstance(row, dict)]
    if competition_rows:
        if "study_retrieval_competition" not in assessment.conflicts:
            assessment.conflicts.append("study_retrieval_competition")
        for row in competition_rows[:4]:
            pair = {
                "left": str(row.get("winner_memory_id", "")),
                "right": str(row.get("loser_memory_id", "")),
                "reason": "study_retrieval_competition",
            }
            if pair not in assessment.conflict_pairs:
                assessment.conflict_pairs.append(pair)
        assessment.status = "conflict"
        assessment.conflict_strength = max(assessment.conflict_strength, min(0.35 + (0.15 * len(competition_rows)), 1.0))
        assessment.confidence = min(max(assessment.confidence, 0.45), 0.68)
        assessment.out_of_base_suspicion = min(assessment.out_of_base_suspicion, 0.58)
        assessment.notes.append("Retrieved study memories have a visible competition audit.")

    context.status = assessment.status
    context.confidence = round(assessment.confidence, 4)
    context.out_of_base_suspicion = round(assessment.out_of_base_suspicion, 4)
    context.notes = assessment.notes
    context.contradiction.has_conflict = bool(assessment.conflicts or assessment.conflict_pairs)
    context.contradiction.conflicts = assessment.conflicts
    context.contradiction.conflict_pairs = assessment.conflict_pairs
    context.contradiction.conflict_strength = round(assessment.conflict_strength, 4)
    assessment.context = context
    record_event("lattice", "Bridged retrieval evidence", **context.to_dict())


def _tag_value(memory, prefix: str) -> str:
    for tag in memory.semantic_tags:
        raw = str(tag)
        if raw.startswith(prefix):
            return raw.split(prefix, 1)[1]
    return ""


def _persist_retrieval_competition_audit(session: MythosSession, query: str, details: dict[str, object], memories: list) -> None:
    rows = [row for row in details.get("competition_audit", []) if isinstance(row, dict)] if details else []
    if not rows:
        return
    memory_map = {memory.memory_id: memory for memory in session.memory_store.all_items()}
    for memory in memories:
        memory_map[memory.memory_id] = memory
    influences_by_id: dict[str, list[dict[str, object]]] = {}
    for influence in details.get("adaptation_influences", []):
        if isinstance(influence, dict):
            influences_by_id.setdefault(str(influence.get("memory_id", "")), []).append(influence)
    path = session.root / "data" / "runtime" / "study_retrieval_competition_audit.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    now = time.time()
    with path.open("a", encoding="utf-8") as handle:
        for row in rows:
            winner_id = str(row.get("winner_memory_id", ""))
            loser_id = str(row.get("loser_memory_id", ""))
            winner = memory_map.get(winner_id)
            loser = memory_map.get(loser_id)
            project = _tag_value(winner, "study:project:") if winner else ""
            if not project and loser:
                project = _tag_value(loser, "study:project:")
            cycle_id = _tag_value(winner, "study:cycle:") if winner else ""
            if not cycle_id and loser:
                cycle_id = _tag_value(loser, "study:cycle:")
            payload = {
                "event_type": "study_retrieval_competition_audit",
                "timestamp": now,
                "query": query,
                "project": project,
                "cycle_id": cycle_id,
                **row,
                "winner_source_ref": winner.source_ref if winner else "",
                "loser_source_ref": loser.source_ref if loser else "",
                "winner_influences": influences_by_id.get(winner_id, []),
                "loser_influences": influences_by_id.get(loser_id, []),
            }
            handle.write(json.dumps(payload, ensure_ascii=False) + "\n")


def _mark_conflict_watch_from_retrieval(memories) -> None:
    rift_events = recent_events("rift")
    if not rift_events:
        return
    influences = rift_events[-1].details.get("adaptation_influences", [])
    if not isinstance(influences, list):
        return
    watched = {
        str(item.get("memory_id", ""))
        for item in influences
        if isinstance(item, dict) and item.get("reason") == "persistent_conflict_penalty"
    }
    conflict_pair_tags: dict[str, set[str]] = {}
    cycle_governance_tags: dict[str, set[str]] = {}
    for influence in influences:
        if not isinstance(influence, dict):
            continue
        memory_id = str(influence.get("memory_id", ""))
        for pair in influence.get("conflict_pairs", []):
            if not isinstance(pair, dict):
                continue
            pair_id = str(pair.get("conflict_pair_id", ""))
            if pair_id:
                conflict_pair_tags.setdefault(memory_id, set()).add(f"adaptation:conflict_pair:{pair_id}")
        governance = influence.get("cycle_governance", {})
        if isinstance(governance, dict) and memory_id:
            state = str(governance.get("state", "unknown"))
            risk_level = str(governance.get("risk_level", "low"))
            pending = int(governance.get("pending_review_count", 0) or 0)
            tags = cycle_governance_tags.setdefault(memory_id, set())
            tags.add(f"study:cycle_state:{state}")
            tags.add(f"study:cycle_risk:{risk_level}")
            if pending > 0:
                tags.add("study:cycle_pending_review")
            if governance.get("override_active"):
                tags.add("study:cycle_override_active")
    if not watched and not conflict_pair_tags and not cycle_governance_tags:
        return
    for memory in memories:
        if memory.memory_id in watched or memory.memory_id in conflict_pair_tags or memory.memory_id in cycle_governance_tags:
            tags = set(memory.semantic_tags)
            if memory.memory_id in watched:
                tags.add("adaptation:conflict_watch")
            tags.update(conflict_pair_tags.get(memory.memory_id, set()))
            tags.update(cycle_governance_tags.get(memory.memory_id, set()))
            memory.semantic_tags = sorted(tags)


def consolidate_habits(session: MythosSession) -> dict[str, object]:
    candidates = collect_candidates(session.paths.history_file, min_support=session.settings.habit_support_threshold)
    compiled = []
    for candidate in candidates:
        habit = compile_candidate(candidate)
        habit = validate_habit(habit)
        if habit.validated:
            session.habit_registry.register(habit)
            compiled.append(habit.to_dict())
    compact_result = session.glyph_storage.compact()
    return {
        "candidates": len(candidates),
        "compiled": len(compiled),
        "existing_habits": len(session.habit_registry.all()),
        "glyph_compaction": compact_result,
        "habits": compiled,
    }


def run_benchmarks(session: MythosSession, debug: bool = False) -> dict[str, object]:
    return run_internal_benchmarks(session, debug=debug)
