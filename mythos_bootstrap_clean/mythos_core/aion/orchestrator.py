from __future__ import annotations

from mythos_core.aion.budget_policy import choose_budget
from mythos_core.aion.signals import analyze_request
from mythos_core.aion.task_router import choose_route_decision
from mythos_core.shared.logging import record_event
from mythos_core.shared.query_analysis import analyze_query
from mythos_core.shared.types import CognitivePlan, CognitiveRequest, EvidenceContext


class AIONOrchestrator:
    def __init__(self) -> None:
        self.last_trace: dict[str, object] = {}

    def create_plan(self, request: CognitiveRequest) -> CognitivePlan:
        signals = analyze_request(request)
        profile = analyze_query(request.text)
        budget = choose_budget(request.budget_hint)
        decision = choose_route_decision(signals, budget)
        route = decision.route

        memory_mode = "none"
        habit_mode = "basic"
        lattice_mode = "pattern"
        depth = budget.max_depth
        reasons = [decision.reason]

        if route == "memory_augmented":
            memory_mode = "semantic+episodic"
            lattice_mode = "augmented"
        elif route == "deep_reasoning":
            memory_mode = "semantic"
            lattice_mode = "resonance"
            depth = max(depth, 2)
        elif route == "learn_and_answer":
            memory_mode = "semantic+episodic"
            lattice_mode = "resonance"
            habit_mode = "expanded"
            depth = max(depth, 2)

        if profile.intent == "comparison":
            route = "memory_augmented"
            memory_mode = "semantic+episodic"
            lattice_mode = "resonance"
            depth = max(depth, 3)
            reasons.append("comparison requires both targets and deeper contrast")
        elif profile.intent in {"definition", "mechanism"}:
            depth = max(depth, 2)
            reasons.append(f"{profile.intent} gets at least depth 2")
            if route == "reflex":
                route = "memory_augmented"
                memory_mode = "semantic+episodic"
                lattice_mode = "augmented"
                reasons.append("reflex upgraded because intent benefits from memory")

        should_learn = request.allow_learning or route == "learn_and_answer"
        if request.allow_learning:
            reasons.append("learning explicitly allowed")
        elif route == "learn_and_answer":
            reasons.append("route selected learning")

        self.last_trace = {
            "route": route,
            "memory_mode": memory_mode,
            "lattice_mode": lattice_mode,
            "should_learn": should_learn,
            "intent": profile.intent,
            "reasons": reasons,
        }
        record_event("aion", "Created cognitive plan", **self.last_trace)

        return CognitivePlan(
            route=route,
            depth=depth,
            memory_mode=memory_mode,
            habit_mode=habit_mode,
            lattice_mode=lattice_mode,
            budget_tokens=budget.budget_tokens,
            budget_cpu_ms=budget.budget_cpu_ms,
            should_learn=should_learn,
            novelty_score=signals.novelty_score,
            complexity_score=signals.complexity_score,
        )

    def update_epistemic_policy(
        self,
        evidence_status: str,
        conflict_strength: float = 0.0,
        out_of_base_suspicion: float = 0.0,
        evidence_context: EvidenceContext | None = None,
    ) -> str:
        calibration = evidence_context.calibration if evidence_context else None
        threshold = calibration.out_of_base_threshold if calibration else 0.70
        confidence_floor = calibration.confidence_floor if calibration else 0.60
        domain_family = evidence_context.domain_family if evidence_context else "general"
        conflict_pairs = evidence_context.contradiction.conflict_pairs if evidence_context else []
        conflict_names = evidence_context.contradiction.conflicts if evidence_context else []
        has_source_type_conflict = "study_source_type_conflict" in conflict_names if isinstance(conflict_names, list) else False
        policy = "confident"
        if out_of_base_suspicion >= threshold:
            policy = "insufficient_evidence"
        elif evidence_status == "conflict" or conflict_strength >= 0.35 or conflict_pairs or has_source_type_conflict:
            policy = "conflict_aware"
        elif evidence_status == "insufficient":
            policy = "insufficient_evidence"
        elif evidence_status == "partial" or (evidence_context and evidence_context.confidence < confidence_floor):
            policy = "cautious"
        self.last_trace["epistemic_policy"] = policy
        self.last_trace["evidence_status"] = evidence_status
        self.last_trace["conflict_strength"] = round(conflict_strength, 4)
        self.last_trace["out_of_base_suspicion"] = round(out_of_base_suspicion, 4)
        self.last_trace["evidence_domain"] = domain_family
        self.last_trace["calibration"] = calibration.to_dict() if calibration else {}
        self.last_trace["conflict_pairs"] = conflict_pairs[:5] if isinstance(conflict_pairs, list) else []
        self.last_trace["source_type_conflict"] = has_source_type_conflict
        self.last_trace["policy_reason"] = {
            "threshold": round(threshold, 4),
            "confidence_floor": round(confidence_floor, 4),
            "status": evidence_status,
            "conflict_strength": round(conflict_strength, 4),
            "conflict_pair_count": len(conflict_pairs) if isinstance(conflict_pairs, list) else 0,
            "source_type_conflict": has_source_type_conflict,
            "out_of_base_suspicion": round(out_of_base_suspicion, 4),
        }
        record_event("aion", "Updated epistemic policy", **self.last_trace)
        return policy

    def escalate_plan(self, plan: CognitivePlan) -> CognitivePlan:
        new_depth = min(plan.depth + 1, 4)
        return CognitivePlan(
            route="deep_reasoning",
            depth=new_depth,
            memory_mode="semantic+episodic",
            habit_mode="expanded",
            lattice_mode="resonance",
            budget_tokens=plan.budget_tokens + 200,
            budget_cpu_ms=plan.budget_cpu_ms + 200,
            should_learn=plan.should_learn,
            novelty_score=plan.novelty_score,
            complexity_score=min(plan.complexity_score + 0.1, 1.0),
        )
