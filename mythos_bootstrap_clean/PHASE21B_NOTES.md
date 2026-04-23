# PHASE 21B - MYTHOS

## Objetivo

Volver mas estable, reusable y comparable el manejo de conflicto estructurado en Study Mode, y corregir el bloqueo de fixtures custom para que estudios pequenos propios puedan sembrarse sin depender de fixtures internos de fases previas.

## Cambios principales

- `seed-study-fixture` ahora usa un loader explicito compatible con `utf-8-sig`, por lo que acepta fixtures custom con BOM sin caer en `{}` silencioso.
- El seed de fixtures custom valida esquema y memorias antes de planificar. Si algo falta, devuelve errores claros con `scope`, `index`, `field` y `error`.
- `data/fixtures/study_bridge_router_small.json` queda como fixture custom funcional para `curated-router-small`, con 7 memorias sembrables.
- Se agrego `data/fixtures/study_bridge_router_small_invalid.json` para validar errores explicitos de fixtures invalidos.
- El schema aceptado para fixtures custom incluye:
  - top-level requerido: `version`, `project`, `cycle_id`, `queries`, `memories`
  - top-level opcional: `domain`
  - memoria requerida: `content`, `source_ref`, `source_kind`, `source_subkind`, `trust`
  - memoria opcional: `gravity_score`, `confidence`, `metadata`, `readme_role`, `tags`
- Los `source_disagreement_claim` ahora tienen ids estables (`source_disagreement_*`) y `conflict_cluster_id` deterministico por query family, source kind, stance family y source refs.
- LATTICE agrupa disagreement claims por source kind + stance family para reducir duplicacion ruidosa.
- `ask --markdown-report --export-markdown-report` y `validate-study-fixture --export-markdown-report` pueden persistir reportes Markdown con referencias a snippets, audit y disagreement claim ids.
- `validate-study-fixture` puede escribir/comparar baseline por proyecto con `--write-baseline` y `--compare-baseline`.
- `inspect-study` agrega vistas PHASE 21B:
  - `--disagreement-ids`
  - `--grouped-disagreements`
  - `--markdown-reports`
  - `--source-ref-policy`
  - `--baseline-comparison`
  - `--custom-fixture-status`
  - `--fixture-validation-errors`
- La preferencia README/docs/code/tests se puede afinar por `source_ref`, `path_ref` y patrones de path desde `study_policy.json` y `project_budgets.json`.
- `project_budgets.json` agrega politica especifica para `curated-router-small`, incluyendo preferencias por source/path y pesos de competencia.
- La calibracion README normativo vs introductorio usa metadata explicita `readme_role` cuando existe, ademas de los marcadores de path/source_ref.
- `inspect-study --competition-audit --project ...` ahora incluye filas donde el proyecto aparece en el ganador o en el perdedor, no solo en el campo principal de la fila.
- PRISM agrega metricas:
  - `disagreement_id_stability`
  - `grouped_conflict_compactness`
  - `markdown_report_persistence_quality`
  - `source_ref_policy_resolution_quality`
  - `normative_readme_calibration_quality`
  - `project_baseline_regression_operability`
  - `custom_fixture_seed_operability`
  - `fixture_validation_clarity`

## Ejemplo minimo de fixture custom

```json
{
  "version": "custom-1",
  "project": "curated-router-small",
  "cycle_id": "cycle_router_small_v1",
  "domain": "systems",
  "queries": [
    "Should ambiguous requests always use deep reasoning?"
  ],
  "memories": [
    {
      "content": "Docs say ambiguous requests should use deep reasoning when evidence conflicts.",
      "source_ref": "study:router_small_docs:doc:docs:docs/routing.md#claim=ambiguity",
      "source_kind": "doc",
      "source_subkind": "docs",
      "trust": "high",
      "gravity_score": 0.82,
      "confidence": 0.86
    }
  ]
}
```

## Validaciones

- `python -m py_compile apps\cli\main.py mythos_core\runtime\study.py mythos_core\lattice\synthesis.py mythos_core\prism\evaluator.py mythos_core\prism\benchmark_runner.py mythos_core\shared\types.py tests\test_phase21b_custom_fixture_governance.py`: OK.
- `python -m unittest tests.test_phase20b_conflict_quality tests.test_phase21a_structured_conflict tests.test_phase21b_custom_fixture_governance`: OK, 18 tests ejecutados.
- `python -m unittest tests.test_phase21b_custom_fixture_governance`: OK, 6 tests ejecutados.
- `python -m unittest discover`: OK, 207 tests ejecutados.
- `python -m apps.cli.main hardware`: OK, Python 3.11.9, 12 CPUs, 15788 MB RAM total.
- `python -m apps.cli.main benchmark`: OK, 85 benchmarks, `average_wis=0.7269`.
- `python -m apps.cli.main adapt-memory --dry-run`: OK, `planned=0`, `applied=0`.
- `python -m apps.cli.main consolidate-memory --dry-run`: OK, `planned=0`, `applied=0`.
- `python -m apps.cli.main study-intake --dry-run`: OK, 5 fuentes vistas/seleccionadas, 13 claims extraidos, 6 conflictos detectados, policy `phase21b-1`.
- Root temporal: `seed-study-fixture --fixture data/fixtures/study_bridge_phase21a.json --apply`: OK, 7 memorias sembradas.
- Root temporal: `seed-study-fixture --fixture data/fixtures/study_bridge_router_small.json --apply`: OK, 7 memorias sembradas para `curated-router-small`.
- Root temporal: `seed-study-fixture --fixture data/fixtures/study_bridge_router_small_invalid.json --dry-run`: OK, fixture rechazado con errores explicitos por memoria.
- Root temporal: `inspect-study --seeded-fixtures --project curated-router-small --limit 20`: OK, `study_memories=7`.
- Root temporal: `ask --text "Should ambiguous requests always use deep reasoning?" --debug --markdown-report`: OK, 8 memorias usadas, 7 claims, 5 disagreement claims, 6 snippets, evidence `conflict`.
- Root temporal: `ask --text "Summarize the disagreement between docs, code and tests for ambiguous requests." --debug --markdown-report`: OK, 8 memorias usadas, 8 claims, 6 disagreement claims, 7 snippets, evidence `conflict`, 1 fila de competencia.
- Root temporal: `ask --text "Does the router always use fast path?" --debug --markdown-report`: OK, 9 memorias usadas, 8 claims, 6 disagreement claims, 7 snippets, evidence `conflict`, 1 fila de competencia.
- Root temporal: `inspect-study --competition-audit --support-snapshot-snippets --recent-ask-audit --project curated-router-small --domain systems --limit 20`: OK, `study_memories=7`, 1 fila de competencia y 20 snippets visibles.
- Root temporal: `validate-study-fixture --fixture data/fixtures/study_bridge_router_small.json --dry-run --markdown-report --compare-baseline`: OK, 3 queries, 16 disagreement claims, 2 filas de competencia.
- Root temporal: `validate-study-fixture --fixture data/fixtures/study_bridge_router_small.json --apply --markdown-report --export-markdown-report --write-baseline`: OK, reporte Markdown persistido y baseline escrito.
- Categorias PRISM: `definition=0.7311`, `mechanism=0.7131`, `comparison=0.7385`; todas pasaron sus floors.
- Regresiones: global passed, categorias passed, casos passed, metricas secundarias/de disciplina/adaptacion/gobernanza/review/claims/study/local-repo/project-budget/cycle/guardrails/operability/roundtrip/batches/study-mode/polish/guided-flow/bridge/conflict-quality/structured-conflict/custom-fixtures passed.

## Tradeoffs

- El schema custom es deliberadamente pequeno y estricto; evita fallos silenciosos, pero obliga a completar campos minimos por memoria.
- Los ids estables dependen de query family/source refs/stance family; son robustos ante reruns razonables del mismo fixture, pero cambiar source refs cambia ids.
- Los reportes Markdown persistidos son auditables y simples, no una UI visual.
- La calibracion README normativo/introductorio mejora con `readme_role`, aunque sigue teniendo fallback heuristico por path.
- La auditoria de competencia por proyecto ahora incluye ganador o perdedor, pero el campo principal `project` de la fila se conserva para compatibilidad.
- `average_wis` baja levemente frente a PHASE 21A (`0.7277` -> `0.7269`) por dos casos nuevos y validaciones mas estrictas.

## Pendiente para PHASE 22A

- Formalizar schema de fixtures custom en documentacion de usuario y validar con versionado semantico.
- Agregar export de baseline Markdown comparativo, no solo resumen JSON.
- Permitir aplicar fixtures custom desde paquetes/directorios con manifest, no solo un JSON plano.
- Hacer que `recent_ask_audit` tambien pueda filtrar por proyecto ganador o perdedor, igual que competition audit persistida.
- Afinar disagreement clusters para fusionar claims equivalentes entre reruns con source refs migrados.
- Agregar una validacion de CI/smoke que siembre `study_bridge_router_small.json`, ejecute queries canonicas y compare baseline.
