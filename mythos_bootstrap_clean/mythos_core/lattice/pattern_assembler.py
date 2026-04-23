from __future__ import annotations

from mythos_core.lattice.synthesis import (
    EvidenceAssessment,
    assess_evidence,
    build_evidence,
    choose_primary,
    first_sentence,
    infer_difference,
    infer_example,
    section_snippet,
)
from mythos_core.shared.query_analysis import analyze_query
from mythos_core.shared.types import HabitPattern, MemoryItem
from mythos_core.shared.utils import normalize_text


def _habit_has(habit: HabitPattern | None, section: str) -> bool:
    return bool(habit and section in habit.execution_template)


def _section_plan(profile, habit: HabitPattern | None, evidence_available: bool = True) -> dict[str, bool]:
    return {
        "definition": evidence_available,
        "importance": profile.intent in {"mechanism", "explanation"} or _habit_has(habit, "importance"),
        "example": profile.wants_example or profile.intent == "mechanism" or _habit_has(habit, "example"),
        "steps": profile.wants_steps or profile.wants_reasoning or _habit_has(habit, "steps"),
        "takeaway": _habit_has(habit, "takeaway"),
    }


def _generic_importance(profile) -> str:
    target = profile.target_phrases[0] if profile.target_phrases else "este mecanismo"
    if "routing" in target.lower():
        return "Permite asignar solo el cómputo y la memoria necesarios, lo que reduce costo y mejora la eficiencia del sistema."
    return f"Ayuda a entender por qué {target} importa dentro del sistema y cómo afecta la calidad o el costo de la respuesta."


def _preferred_habit(habits: list[HabitPattern], profile) -> HabitPattern | None:
    validated = [habit for habit in habits if habit.validated]
    if not validated:
        return None
    for habit in validated:
        if profile.intent in habit.trigger_signature:
            return habit
    return validated[0]


def _append_takeaway(lines: list[str], text: str | None) -> None:
    if text:
        lines.append(f"Resumen operativo: {text}")


def _evidence_line(assessment: EvidenceAssessment) -> str | None:
    if assessment.status == "strong":
        return None
    if assessment.status == "partial":
        return "Nota de evidencia: la memoria activa es útil pero parcial; la respuesta evita cerrar más de lo que la evidencia permite."
    if assessment.status == "conflict":
        detail = f" ({len(assessment.conflict_pairs)} pares en conflicto)" if assessment.conflict_pairs else ""
        if "study_source_type_conflict" in assessment.conflicts:
            return (
                "Nota de evidencia: una fuente curada de estudio trae conflicto entre tipos de fuente"
                f"{detail}; priorizo una sÃ­ntesis cauta y dejo la revision humana pendiente."
            )
        if "study_retrieval_competition" in assessment.conflicts:
            return (
                "Nota de evidencia: varias fuentes de estudio recuperadas compiten entre si"
                f"{detail}; presento el desacuerdo con cautela en vez de tratarlo como fuera de base."
            )
        if "persistent_conflict_pair" in assessment.conflicts:
            return (
                "Nota de evidencia: un par conflictivo persistente registrado aparece en la evidencia usada"
                f"{detail}; presento una sÃ­ntesis cauta y marco el conflicto como pendiente de revision."
            )
        if "persistent_conflict_watch" in assessment.conflicts:
            return (
                "Nota de evidencia: hay conflicto persistente registrado para memoria usada en esta respuesta"
                f"{detail}; presento una síntesis cauta y evito una afirmación tajante."
            )
        return f"Nota de evidencia: la memoria activa contiene señales conflictivas{detail}; presento una síntesis cauta."
    return "Nota de evidencia: no hay memoria activa suficientemente fuerte; conviene tratar esta respuesta como provisional."


def _append_evidence_note(lines: list[str], assessment: EvidenceAssessment) -> None:
    note = _evidence_line(assessment)
    if note:
        lines.append(note)


def _study_tag_value(memory: MemoryItem, prefix: str) -> str:
    for tag in memory.semantic_tags:
        raw = str(tag)
        if raw.startswith(prefix):
            return raw.split(prefix, 1)[1]
    return ""


def _source_kind_label(memory: MemoryItem) -> tuple[str, str]:
    subkind = _study_tag_value(memory, "study:source_subkind:")
    if not subkind and str(memory.source_ref or "").startswith("study:"):
        parts = str(memory.source_ref).split(":")
        if len(parts) >= 4:
            subkind = parts[3]
    kind = subkind or _study_tag_value(memory, "study:source_kind:")
    labels = {
        "readme": ("README", "says"),
        "docs": ("docs", "say"),
        "doc": ("docs", "say"),
        "code": ("code", "suggests"),
        "test": ("tests", "indicate"),
        "file": ("code", "suggests"),
        "repo": ("README", "says"),
        "example": ("example", "shows"),
    }
    return labels.get(kind, (kind or "study source", "says"))


def _source_strength_label(memory: MemoryItem | None) -> str:
    if not memory:
        return ""
    label, _verb = _source_kind_label(memory)
    trust = _study_tag_value(memory, "study:trust:")
    cycle_state = _study_tag_value(memory, "study:cycle_state:")
    details = []
    if trust:
        details.append(f"trust={trust}")
    if cycle_state:
        details.append(f"cycle={cycle_state}")
    suffix = f" ({', '.join(details)})" if details else ""
    return f"Fuente actualmente mas fuerte: {label}{suffix}; la mantengo como evidencia principal sin cerrar el conflicto."


def _study_disagreement_lines(memories: list[MemoryItem], assessment: EvidenceAssessment, limit: int = 4) -> list[str]:
    if not memories or assessment.status != "conflict":
        return []
    if not any(conflict in assessment.conflicts for conflict in {"study_retrieval_competition", "study_source_type_conflict"}):
        return []
    lines: list[str] = []
    seen: set[str] = set()
    for memory in memories:
        label, verb = _source_kind_label(memory)
        if label in seen:
            continue
        sentence = normalize_text(first_sentence(memory.content))
        if not sentence:
            continue
        lines.append(f"{label} {verb}: {sentence}")
        seen.add(label)
        if len(lines) >= limit:
            break
    primary = choose_primary(memories, analyze_query(" ".join(memory.content for memory in memories[:1])))
    strength = _source_strength_label(primary)
    if strength:
        lines.append(strength)
    return lines


def _append_study_disagreement(lines: list[str], memories: list[MemoryItem], assessment: EvidenceAssessment) -> None:
    for row in _study_disagreement_lines(memories, assessment):
        lines.append(row)


def _definition_response(
    profile,
    memories: list[MemoryItem],
    habit: HabitPattern | None = None,
    assessment: EvidenceAssessment | None = None,
) -> str:
    evidence = build_evidence(memories, profile)
    if not evidence.primary:
        return "No encontré una definición suficientemente fuerte en memoria activa."
    assessment = assessment or assess_evidence(memories, profile)
    sections = _section_plan(profile, habit, evidence_available=True)

    lines = ["Respuesta sintetizada desde memoria activa:"]
    _append_evidence_note(lines, assessment)
    _append_study_disagreement(lines, memories, assessment)
    lines.append(evidence.snippets[0])

    support_text = section_snippet(memories, profile, role="support", primary=evidence.primary)
    if support_text and normalize_text(support_text).lower() != normalize_text(evidence.snippets[0]).lower():
        lines.append(f"Explicación breve: {support_text}")

    if sections["steps"]:
        lines.append("Paso 1: identifica qué define al concepto.")
        lines.append("Paso 2: separa la propiedad principal del mecanismo específico.")

    example = infer_example([evidence.primary, *evidence.support], profile)
    if sections["example"] and example:
        lines.append(f"Ejemplo: {example}")

    if sections["takeaway"]:
        _append_takeaway(lines, support_text or example)
    return "\n".join(lines)


def _comparison_response(
    profile,
    memories: list[MemoryItem],
    habit: HabitPattern | None = None,
    assessment: EvidenceAssessment | None = None,
) -> str:
    assessment = assessment or assess_evidence(memories, profile)
    sections = _section_plan(profile, habit, evidence_available=bool(memories))
    lines = ["Respuesta comparativa desde memoria activa:"]
    _append_evidence_note(lines, assessment)
    _append_study_disagreement(lines, memories, assessment)
    targets = profile.target_phrases[:2]

    chosen_pairs: list[tuple[str, str]] = []
    for target in targets:
        primary = choose_primary(memories, profile, concept=target)
        text = primary.content.strip() if primary else "Sin evidencia suficiente."
        chosen_pairs.append((target, text))

    if len(chosen_pairs) == 2:
        lines.append(f"{chosen_pairs[0][0]}: {chosen_pairs[0][1]}")
        lines.append(f"{chosen_pairs[1][0]}: {chosen_pairs[1][1]}")
        lines.append(f"Diferencia clave: {infer_difference(chosen_pairs[0][1], chosen_pairs[1][1])}")
    elif chosen_pairs:
        lines.append(chosen_pairs[0][1])

    if sections["steps"]:
        lines.append("Paso 1: identifica qué comparten ambos conceptos.")
        lines.append("Paso 2: ubica la diferencia estructural o de mecanismo.")
        lines.append("Paso 3: asigna un ejemplo o caso de uso a cada uno.")

    if sections["example"]:
        example = infer_example(memories, profile)
        if example:
            lines.append(f"Ejemplo: {example}")
    return "\n".join(lines)


def _mechanism_response(
    profile,
    memories: list[MemoryItem],
    habit: HabitPattern | None = None,
    assessment: EvidenceAssessment | None = None,
) -> str:
    evidence = build_evidence(memories, profile)
    primary = evidence.primary
    target = profile.target_phrases[0] if profile.target_phrases else None
    assessment = assessment or assess_evidence(memories, profile, concept=target)
    sections = _section_plan(profile, habit, evidence_available=primary is not None)
    lines = ["Respuesta explicativa desde memoria activa:"]
    _append_evidence_note(lines, assessment)
    _append_study_disagreement(lines, memories, assessment)

    if sections["definition"] and primary:
        lines.append(evidence.snippets[0])

    importance = None
    if sections["importance"]:
        importance = section_snippet(memories, profile, role="importance", concept=target, primary=primary)
        if importance:
            lines.append(f"Por qué importa: {importance}")
        else:
            lines.append(f"Por qué importa: {_generic_importance(profile)}")

    example = infer_example([primary] + evidence.support if primary else memories, profile)
    if sections["example"] and example:
        lines.append(f"Ejemplo: {example}")

    if sections["steps"]:
        lines.append("Paso 1: detecta la complejidad real de la tarea.")
        lines.append("Paso 2: asigna solo la memoria y el razonamiento necesarios.")
        lines.append("Paso 3: devuelve una respuesta suficiente con menor costo.")

    if sections["takeaway"]:
        _append_takeaway(lines, importance or example)
    return "\n".join(lines)


def _explanation_response(
    profile,
    memories: list[MemoryItem],
    habit: HabitPattern | None = None,
    assessment: EvidenceAssessment | None = None,
) -> str:
    evidence = build_evidence(memories, profile)
    assessment = assessment or assess_evidence(memories, profile)
    sections = _section_plan(profile, habit, evidence_available=bool(evidence.snippets))
    lines = ["Respuesta sintetizada desde memoria activa:"]
    _append_evidence_note(lines, assessment)
    _append_study_disagreement(lines, memories, assessment)
    if evidence.snippets:
        lines.append(evidence.snippets[0])
    support = section_snippet(memories, profile, role="support", primary=evidence.primary)
    if support and (not evidence.snippets or normalize_text(support).lower() != normalize_text(evidence.snippets[0]).lower()):
        lines.append(f"Idea complementaria: {support}")
    importance = section_snippet(memories, profile, role="importance", primary=evidence.primary)
    if sections["importance"] and importance:
        lines.append(f"Por qué importa: {importance}")
    if sections["example"]:
        example = infer_example(memories, profile)
        if example:
            lines.append(f"Ejemplo: {example}")
    if sections["steps"]:
        lines.append("Paso 1: toma la definición base.")
        lines.append("Paso 2: añade la consecuencia o limitación importante.")
        lines.append("Paso 3: convierte eso en un ejemplo práctico.")
    if sections["takeaway"]:
        _append_takeaway(lines, importance or support)
    return "\n".join(lines)


def assemble_response(
    query: str,
    memories: list[MemoryItem],
    habits: list[HabitPattern],
    patch_hint: str | None,
    depth: int,
    evidence_assessment: EvidenceAssessment | None = None,
) -> str:
    profile = analyze_query(query)
    habit = _preferred_habit(habits, profile)
    habit_templates = [habit.execution_template for habit in habits if habit.validated]

    if memories and profile.intent == "definition":
        response = _definition_response(profile, memories, habit=habit, assessment=evidence_assessment)
    elif memories and profile.intent == "comparison":
        response = _comparison_response(profile, memories, habit=habit, assessment=evidence_assessment)
    elif memories and profile.intent == "mechanism":
        response = _mechanism_response(profile, memories, habit=habit, assessment=evidence_assessment)
    elif memories and profile.intent in {"explanation", "example"}:
        response = _explanation_response(profile, memories, habit=habit, assessment=evidence_assessment)
    else:
        lead = "MYTHOS response"
        if memories:
            lead = "Respuesta basada en memoria activa"
        elif patch_hint:
            lead = "Respuesta basada en microcircuito local"
        elif habit_templates:
            lead = "Respuesta guiada por hábito compilado"

        response = f"{lead}:\n"
        if memories:
            top_memory = memories[0].content.strip()
            response += top_memory
            if depth >= 2:
                response += "\nPaso 1: delimita el concepto central."
                response += f"\nPaso 2: toma como base este recuerdo: {top_memory}"
                response += "\nPaso 3: contrasta con casos cercanos o excepciones."
                response += "\nPaso 4: redacta una explicación compacta y una aplicación práctica."
        elif patch_hint:
            response += f"Microcircuit suggestion: {patch_hint}"
        elif habit_templates:
            response += "Plantillas activas: " + ", ".join(habit_templates)
        else:
            if profile.needs_memory:
                response += (
                    "Nota de evidencia: no hay memoria activa suficientemente fuerte; esta respuesta es provisional.\n"
                    "No encontré base local suficiente para una definición confiable, así que conviene ampliar la memoria "
                    "antes de afirmar una respuesta tajante."
                )
            else:
                response += (
                    "No encontré memoria específica suficientemente fuerte; por eso esta respuesta prioriza estructura, "
                    "descomposición del problema y una ruta de explicación reutilizable."
                )

        if memories and evidence_assessment:
            note = _evidence_line(evidence_assessment)
            if note and note not in response:
                response = response.replace(f"{lead}:\n", f"{lead}:\n{note}\n", 1)

    return response
