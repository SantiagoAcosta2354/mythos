# PHASE 20A - MYTHOS

## Objetivo

Corregir el puente entre Study Mode y la respuesta final de `ask`: cuando RIFT recupera evidencia de estudio util, esa evidencia ahora llega a `EvidenceContext`, `support_snapshot`, `memories_used`, `lattice_claims` y al tono final de LATTICE.

## Cambios principales

- `run_request` ahora hidrata memorias utiles desde el evento RIFT cuando el plan o el filtro dejaban soporte recuperado fuera de la lista final.
- `EvidenceContext` se refuerza con senales y `support_snapshot` de RIFT cuando hay `central`/`support` con score suficiente.
- Si hay `competition_audit`, la evidencia final pasa a modo conflict-aware en vez de caer en `insufficient` u out-of-base automatico.
- La auditoria de competencia se persiste en `data/runtime/study_retrieval_competition_audit.jsonl` durante `ask` persistente.
- `inspect-study --competition-audit` ahora lee auditoria persistida y muestra filas recientes con ganador, perdedor, senales, source kind, trust/governance/cycle hints y `score_delta`.
- `query_analysis` reconoce mejor preguntas de estudio como:
  - `Should ambiguous requests always use deep reasoning?`
  - `Does the router always use fast path?`
  - `Summarize the disagreement between docs, code and tests for ambiguous requests.`
- La calibracion de evidencia clasifica esas queries como dominio `systems` en vez de degradarlas a `generic/general`.
- LATTICE agrega una nota especifica cuando hay competencia real entre fuentes de estudio recuperadas.
- PRISM agrega senales PHASE 20A:
  - `study_to_ask_bridge_quality`
  - `grounded_support_snapshot_quality`
  - `conflict_aware_answer_quality`
  - `competition_audit_visibility`
  - `evidence_handoff_integrity`
  - `retrieval_to_response_alignment`

## Fixtures y pruebas

- Nuevo fixture `data/fixtures/study_bridge_phase20a.json` con memorias curadas de `curated-router`.
- Nuevos casos PHASE 20A en `data/fixtures/seed_knowledge.json`.
- Nueva suite `tests/test_phase20a_study_ask_bridge.py`.

## Validaciones

- `python -m unittest tests.test_phase20a_study_ask_bridge`: OK, 6 tests.
- `python -m unittest tests.test_phase19b_guided_workflow tests.test_phase20a_study_ask_bridge`: OK, 12 tests.
- `python -m unittest discover`: OK, 189 tests ejecutados en 42.949s.
- `python -m apps.cli.main hardware`: OK, Python 3.11.9, 12 CPUs, 15788 MB RAM total.
- `python -m apps.cli.main benchmark`: OK, 79 benchmarks, `average_wis=0.7295`.
- `python -m apps.cli.main adapt-memory --dry-run`: OK, `planned=0`, `applied=0`.
- `python -m apps.cli.main consolidate-memory --dry-run`: OK, `planned=0`, `applied=0`.
- `python -m apps.cli.main study-intake --dry-run`: OK, 5 fuentes, 12 claims, 2 conflictos.
- Root temporal curado para `ask --debug`:
  - `Should ambiguous requests always use deep reasoning?`: 4 memorias, 2 claims, evidence `conflict`, policy `conflict_aware`, competition audit 1.
  - `Does the router always use fast path?`: 3 memorias, 2 claims, evidence `conflict`, policy `conflict_aware`, competition audit 1.
  - `Summarize the disagreement between docs, code and tests for ambiguous requests.`: 3 memorias, 2 claims, evidence `conflict`, policy `conflict_aware`.
  - `inspect-study --competition-audit --project curated-router --limit 20`: OK, 2 filas persistidas visibles.

## Tradeoffs

- El bridge solo recupera memorias con roles `central`/`support` y score suficiente; evidencia rechazada o distractora sigue sin entrar al ensamblado final.
- La auditoria se persiste solo en ejecuciones `ask` persistentes; `--no-persist` mantiene el comportamiento sin escritura.
- La mejora semantica de queries de estudio es heuristica y enfocada en sistemas/router; no sustituye un parser general de dominio.
- El tono conflict-aware evita out-of-base falso, pero no decide automaticamente cual fuente debe ganar en conflictos docs/code/tests.
- `average_wis` queda estable frente a PHASE 19A (`0.7281` -> `0.7295`) pese a dos casos nuevos y metricas adicionales.

## Pendiente para PHASE 20B

- Mejorar la seleccion de evidencia primaria cuando una fuente README con score alto compite contra tests/codigo mas confiables.
- Hacer que LATTICE explique el desacuerdo docs/code/tests con secciones mas explicitas por source kind.
- Exponer `competition_audit` tambien en replay/reportes de ask, no solo en runtime ledger e inspect.
- Agregar una forma CLI de sembrar/activar fixtures de Study Mode para validaciones manuales sin scripts auxiliares.
- Ajustar thresholds por dominio/proyecto para evitar que memoria tangencial de sistemas entre como distractor dominante en roots grandes.
- Crear una vista compacta de `support_snapshot` con snippets por memoria, no solo ids.
