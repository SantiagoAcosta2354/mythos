# PHASE 21A - MYTHOS

## Objetivo

Convertir el manejo de conflicto entre fuentes de Study Mode en una estructura mas explicita y auditable, haciendo que `lattice_claims`, reportes Markdown, inspeccion y validacion end-to-end expresen mejor el desacuerdo entre README, docs, code y tests.

## Cambios principales

- LATTICE agrega `source_disagreement_claim` como claim estructurado para desacuerdos por source kind.
- Cada disagreement claim incluye `source_kind`, `stance`, `confidence`, `supporting_memory_ids`, `snippet_refs`, intent de query y base de confianza dentro de `provenance`.
- `ask --markdown-report` expone un reporte Markdown con respuesta, disagreement estructurado, snippets del `support_snapshot` y auditoria de competencia.
- `inspect-study` agrega vistas PHASE 21A:
  - `--lattice-disagreement`
  - `--markdown-conflicts`
  - `--source-policy`
  - `--seeded-validation-runs`
- `study_policy.json` sube a `phase21a-1` con preferencias por dominio/proyecto para README/docs/code/tests y calibracion por path.
- `project_budgets.json` sube a `phase21a-1` y agrega preferencias del proyecto `curated-router`, con precedencia sobre policy global/proyecto.
- La seleccion primaria diferencia README introductorio, README normativo, docs operacionales, code y tests de comportamiento.
- Se mejora la disciplina cuando code y tests discrepan entre si, no solo cuando compiten contra README/docs.
- Se agrega CLI `validate-study-fixture` para sembrar fixture curado, ejecutar queries clave, recoger audit/snippets/claims y emitir reporte compacto en dry-run o apply controlado.
- PRISM agrega metricas:
  - `structured_disagreement_quality`
  - `markdown_conflict_audit_quality`
  - `project_source_preference_governance`
  - `readme_path_calibration_quality`
  - `code_test_conflict_resolution_discipline`
  - `end_to_end_validation_operability`

## Fixtures y pruebas

- Nuevo `data/fixtures/study_bridge_phase21a.json` con conflicto README introductorio/normativo, docs operacionales, code, tests y ruido tangencial de systems.
- Nuevos casos PHASE 21A en `data/fixtures/seed_knowledge.json`.
- Nueva suite `tests/test_phase21a_structured_conflict.py`.

## Validaciones

- `python -m unittest tests.test_phase21a_structured_conflict`: OK, 6 tests ejecutados en 2.307s.
- `python -m unittest discover`: OK, 201 tests ejecutados en 46.606s.
- `python -m apps.cli.main hardware`: OK, Python 3.11.9, 12 CPUs, 15788 MB RAM total.
- `python -m apps.cli.main benchmark`: OK, 83 benchmarks, `average_wis=0.7277`.
- `python -m apps.cli.main adapt-memory --dry-run`: OK, `planned=0`, `applied=0`.
- `python -m apps.cli.main consolidate-memory --dry-run`: OK, `planned=0`, `applied=0`.
- `python -m apps.cli.main study-intake --dry-run`: OK, 5 fuentes vistas/seleccionadas, 13 claims extraidos, 6 conflictos detectados, policy `phase21a-1`.
- Root temporal curado con `seed-study-fixture --fixture data/fixtures/study_bridge_phase21a.json --apply`: OK, 7 memorias sembradas.
- `ask --text "Should ambiguous requests always use deep reasoning?" --debug --markdown-report`: OK, 7 memorias, 6 claims, 4 disagreement claims, 6 snippets, evidence `conflict`.
- `ask --text "Does the router always use fast path?" --debug --markdown-report`: OK, 6 memorias, 6 claims, 4 disagreement claims, 5 snippets, evidence `conflict`.
- `ask --text "Summarize the disagreement between docs, code and tests for ambiguous requests." --debug --markdown-report`: OK, 7 memorias, 6 claims, 4 disagreement claims, 6 snippets, evidence `conflict`.
- `inspect-study --competition-audit --support-snapshot-snippets --recent-ask-audit --seeded-fixtures --lattice-disagreement --markdown-conflicts --source-policy --project curated-router --domain systems --limit 20`: OK, 3 filas de competencia, 17 snippets, 12 disagreement claims.
- `validate-study-fixture --fixture data/fixtures/study_bridge_phase21a.json --dry-run --markdown-report`: OK, 3 queries, 3 auditorias de competencia, 12 disagreement claims.
- Categorias PRISM: `definition=0.7317`, `mechanism=0.7141`, `comparison=0.7385`; todas pasaron sus floors.
- Regresiones: global passed, categorias passed, casos passed, metricas secundarias/de disciplina/adaptacion/gobernanza/review/claims/study/local-repo/project-budget/cycle/guardrails/operability/roundtrip/batches/study-mode/polish/guided-flow/bridge/conflict-quality/structured-conflict passed.

## Tradeoffs

- Los disagreement claims son estructura auditable, pero todavia derivan de heuristicas textuales y no prueban verdad semantica profunda.
- `ask --markdown-report` aumenta el payload cuando se pide explicitamente; la salida normal no cambia.
- La preferencia README/docs/code/tests ya puede resolverse por dominio/proyecto/budget, pero sigue siendo configuracion manual.
- La calibracion por path distingue README normativo vs introductorio con marcadores simples; paths ambiguos pueden requerir ajustes futuros.
- `validate-study-fixture` facilita pruebas end-to-end, pero siembra fixtures curados, no reemplaza una ingesta real amplia.
- `average_wis` baja levemente frente a PHASE 20B (`0.7287` -> `0.7277`) por dos casos nuevos y respuestas mas estructuradas/cautas.

## Pendiente para PHASE 21B

- Agregar ids estables y agrupacion mas rica para disagreement claims dentro de `lattice_claims`.
- Exportar reportes Markdown persistibles de ask/study validation con referencias a replay y competition audit.
- Hacer la preferencia README/docs/code/tests configurable tambien por source_ref/path especifico desde budgets.
- Mejorar calibracion de README normativo con metadata explicita en fixtures/ingesta, no solo path markers.
- Afinar ranking cuando tests y code discrepan sobre comportamiento observable y ambos tienen trust alto.
- Crear un comando de validacion end-to-end que compare salida actual contra un baseline guardado por proyecto.
