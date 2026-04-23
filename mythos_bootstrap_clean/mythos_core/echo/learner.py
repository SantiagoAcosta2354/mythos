from __future__ import annotations

from mythos_core.echo.patch_planner import plan_patch
from mythos_core.lattice.microcircuits import MicrocircuitStore
from mythos_core.rift.memory_store import MemoryStore
from mythos_core.shared.types import EvaluationReport, UpdateDecision


class EchoLearner:
    def __init__(self, memory_store: MemoryStore, microcircuits: MicrocircuitStore) -> None:
        self.memory_store = memory_store
        self.microcircuits = microcircuits

    def apply(
        self,
        decision: UpdateDecision,
        request_text: str,
        response_text: str,
        report: EvaluationReport,
    ) -> dict[str, object]:
        if decision.action == "store_memory_only":
            item = self.memory_store.store(
                content=f"Learned episode: {request_text}\n{response_text}",
                memory_type="episodic",
                source_ref="echo",
                confidence=max(0.55, report.final_wis),
                gravity_score=0.45,
            )
            return {"action": decision.action, "memory_id": item.memory_id}

        if decision.action == "patch_local_route":
            patch = plan_patch(request_text, response_text)
            registered = self.microcircuits.register_patch(signature=patch["signature"], hint=str(patch["hint"]))
            return {"action": decision.action, "patch": registered}

        if decision.action == "propose_crystallization":
            return {"action": decision.action, "status": "queued_for_habit_compilation"}

        return {"action": decision.action}
