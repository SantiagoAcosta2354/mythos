# PHASE 20B - MYTHOS

## Objetivo

Refinar la calidad de respuesta cuando Study Mode recupera evidencia en conflicto entre README, docs, code y tests, evitando que el score bruto decida solo y haciendo mas visible la auditoria de competencia en `ask`, replay e inspeccion.

## Cambios principales

- `SupportSnapshot` agrega `evidence_snippets` con `memory_id`, rol, snippet corto, `source_ref`, source kind y trust hint.
- `InferenceResult` y `ask` exponen `retrieval_competition_audit` como dato de primera clase, y el replay persiste esa auditoria junto a `evidence_context` y `lattice_claims`.
- LATTICE refina la seleccion primaria con desempate prudente por source subkind, trust, ciclo cerrado/archivado, conflicto y relevancia explicita al intent.
- `study_policy.json` sube a `phase20b-1` y declara `response_primary_preference` para configurar preferencias README/docs/code/tests, trust y estado de ciclo.
- README ya no gana automaticamente por score bruto cuando code/tests/docs tienen evidencia mas operacional para la query.
- LATTICE agrega resumen explicito por source kind cuando hay competencia real:
  - `README says`
  - `docs say`
  - `code suggests`
  - `tests indicate`
- Las respuestas conflict-aware incluyen una linea compacta de fuente mas fuerte y mantienen incertidumbre cuando el conflicto sigue abierto.
- `inspect-study` agrega vistas PHASE 20B:
  - `--seeded-fixtures`
  - `--support-snapshot-snippets`
  - `--recent-ask-audit`
- Se agrego CLI explicito `seed-study-fixture` para sembrar fixtures curados de Study Mode en roots temporales sin scripts auxiliares.
- `StudyEngine.seed_study_fixture` persiste memoria curada solo con `--apply`, tagueada con proyecto, ciclo, source kind/subkind, trust, governance maturity y `study:seeded_fixture`.
- PRISM agrega senales PHASE 20B:
  - `primary_evidence_selection_quality`
  - `source_kind_disagreement_clarity`
  - `conflict_explanation_quality`
  - `ask_competition_audit_exposure`
  - `support_snapshot_snippet_quality`
  - `seeded_study_validation_operability`

## Fixtures y pruebas

- Nuevo fixture `data/fixtures/study_bridge_phase20b.json` con conflicto README/docs/code/tests y ruido tangencial de systems.
- Nuevos casos PHASE 20B en `data/fixtures/seed_knowledge.json`.
- Nueva suite `tests/test_phase20b_conflict_quality.py`.

## Validaciones

- `python -m unittest tests.test_phase20b_conflict_quality`: OK, 6 tests.
- `python -m unittest tests.test_phase20a_study_ask_bridge tests.test_phase20b_conflict_quality`: OK, 12 tests.
- `python -m unittest discover`: OK, 195 tests en 42.278s.
- `python -m apps.cli.main hardware`: OK, Python 3.11.9, 12 CPUs, 15788 MB RAM total.
- `python -m apps.cli.main benchmark`: OK, 81 benchmarks, `average_wis=0.7287`, regresiones passed.
- `python -m apps.cli.main adapt-memory --dry-run`: OK, `planned=0`, `applied=0`.
- `python -m apps.cli.main consolidate-memory --dry-run`: OK, `planned=0`, `applied=0`.
- `python -m apps.cli.main study-intake --dry-run`: OK, 5 fuentes, 12 claims, 2 conflictos.
- `python -m apps.cli.main seed-study-fixture --fixture data/fixtures/study_bridge_phase20b.json --dry-run`: OK, 5 memorias planificadas, sin escritura.
- Root temporal curado con `seed-study-fixture --apply`: OK, 5 memorias sembradas.
- `ask --text "Should ambiguous requests always use deep reasoning?" --debug`: OK, 4 memorias, 2 claims, evidence `conflict`, policy `conflict_aware`, 1 fila de competencia, 4 snippets y desacuerdo README/docs/code/tests.
- `ask --text "Does the router always use fast path?" --debug`: OK, 4 memorias, 2 claims, evidence `conflict`, policy `conflict_aware`, 1 fila de competencia, 4 snippets y desacuerdo README/code/tests.
- `ask --text "Summarize the disagreement between docs, code and tests for ambiguous requests." --debug`: OK, 3 memorias, 2 claims, evidence `conflict`, policy `conflict_aware`, 3 snippets y desacuerdo docs/code/tests.
- `inspect-study --competition-audit --support-snapshot-snippets --recent-ask-audit --seeded-fixtures --project curated-router --limit 20`: OK, 2 filas de competencia, 11 snippets, 2 auditorias recientes de ask y 1 fila de fixture sembrado.

## Tradeoffs

- El desempate de evidencia primaria sigue siendo heuristico: mejora code/tests/docs frente a README, pero no decide verdad semantica profunda.
- Las respuestas conflict-aware son mas largas porque ahora muestran desacuerdo por source kind y fuente mas fuerte.
- `support_snapshot` crece con snippets; mejora auditoria humana, pero aumenta un poco el payload de debug/replay.
- `seed-study-fixture` facilita validaciones manuales, pero sigue siendo una operacion explicita de fixtures, no un flujo general de ingesta real.
- `average_wis` baja levemente frente a PHASE 20A (`0.7295` -> `0.7287`) por dos casos nuevos y una respuesta mas cauta/explicativa.

## Pendiente para PHASE 21A

- Convertir el resumen de desacuerdo por source kind en una vista mas estructurada dentro de `lattice_claims`.
- Exponer snippets y competencia en reportes Markdown de ask o study-cycle, no solo JSON/replay.
- Hacer configurable la preferencia README/docs/code/tests por proyecto/dominio desde policy/budget.
- Agregar calibracion por path/source_ref para distinguir README normativo frente a README meramente introductorio.
- Mejorar ranking cuando tests y code discrepan entre si, no solo cuando compiten contra README/docs.
- Crear un comando de validacion end-to-end de Study Mode que siembre fixture, ejecute queries y emita un reporte compacto.
