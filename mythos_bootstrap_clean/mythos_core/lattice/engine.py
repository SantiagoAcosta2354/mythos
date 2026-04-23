from __future__ import annotations

from mythos_core.lattice.microcircuits import MicrocircuitStore
from mythos_core.lattice.pattern_assembler import assemble_response
from mythos_core.lattice.resonance import score_resonance
from mythos_core.lattice.synthesis import EvidenceAssessment
from mythos_core.lattice.units import extract_units
from mythos_core.shared.types import CognitivePlan, CognitiveRequest, HabitPattern, MemoryItem


class LatticeEngine:
    def __init__(self, microcircuits: MicrocircuitStore) -> None:
        self.microcircuits = microcircuits

    def process(
        self,
        request: CognitiveRequest,
        plan: CognitivePlan,
        memories: list[MemoryItem],
        habits: list[HabitPattern],
        evidence_assessment: EvidenceAssessment | None = None,
    ) -> str:
        _units = extract_units(request.text)
        _resonance = score_resonance(request.text, memories, habits)
        patch_hint = self.microcircuits.best_hint(request.text)
        return assemble_response(
            query=request.text,
            memories=memories,
            habits=habits,
            patch_hint=patch_hint,
            depth=plan.depth,
            evidence_assessment=evidence_assessment,
        )
