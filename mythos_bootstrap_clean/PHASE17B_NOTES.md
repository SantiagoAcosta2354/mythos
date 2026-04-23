# PHASE 17B - MYTHOS

## Objetivo

Convertir la gobernanza operativa de PHASE 17A en una capa mas robusta para lotes grandes: validacion incremental de decision files, hints de correccion, query profiles con herencia, sampling balanceado, cleanup por batches confirmables, grouped diffs compactos e inspeccion historica agregada.

## Cambios principales

- Decision files:
  - `study-cycle --validate-decision-file` acepta `--validate-block-size`, `--validate-block`, `--validate-range`, `--validate-review-id` y `--validate-max-items`.
  - `study-cycle --apply-decision-file` puede aplicar el mismo subset validado en dry-run o apply explicito.
  - La salida agrega `incremental`, `errors_by_item` y `correction_hints`.
- Correction hints:
  - ids inexistentes reciben sugerencia de id cercano cuando hay match razonable.
  - conflictos approve/reject/reopen indican limpiar la decision duplicada.
  - reviewer/comentario faltante indica donde completar metadata.
  - estados invalidos devuelven opciones permitidas por policy.
- Query profiles:
  - `data/fixtures/study_query_sets.json` sube a `phase17b-1`.
  - Se agrega `extends` para herencia entre profiles.
  - `load_query_sets` reporta `inheritance_audit` y `resolved_overrides`.
- Sampling balanceado:
  - `study-impact --sample-history --balance-history` permite balancear por `purpose`, `project`, `age` u otro campo simple.
  - `--history-max-per-bucket` limita el tamano por bucket.
  - No se escribe nada salvo `--apply`.
- Cleanup por batch:
  - `study-cycle --cleanup-overrides --confirm-cleanup` crea un batch confirmable con `batch_id` y `confirm_token`.
  - `study-cycle --cleanup-overrides --cleanup-batch-id ... --cleanup-confirm-token ... --apply` aplica el batch.
  - El apply genera reporte post-apply con overrides limpiados, proyectos/ciclos afectados, riesgo antes/despues y warnings.
- Grouped diff:
  - `compare_cycles` produce Markdown compacto por source, reviewer, prioridad y estado.
  - Los comentarios anteriores/posteriores aparecen lado a lado.
- Inspeccion historica:
  - `inspect-study --history-window --history-aggregate` agrega conteos por ventana.
  - Incluye bypass, cleanup, decision file applies, query set runs y top proyectos/ciclos/reviewers.
- Cycle-aware competition:
  - LATTICE detecta cuando evidencia de ciclo cerrado compite con memoria de estudio no gobernada de score alto.
  - La sintesis conserva cautela solo cuando esa competencia aparece en retrieval real.
- PRISM:
  - `incremental_decision_validation_quality`
  - `decision_correction_hint_quality`
  - `query_profile_inheritance_quality`
  - `balanced_history_sampling_quality`
  - `cleanup_batch_operability`
  - `aggregated_historical_inspection_quality`

## Fixtures y pruebas

- Nuevo `data/fixtures/study_decision_file_large_phase17b.json`.
- Nuevo `data/fixtures/cycle_policy_phase17b.json`.
- `data/fixtures/study_query_sets.json` actualizado a `phase17b-1`.
- Nuevos casos benchmark PHASE 17B en `data/fixtures/seed_knowledge.json`.
- Nueva suite `tests/test_phase17b_operable_batches.py`.

## Validaciones

- `python -m unittest tests.test_phase17b_operable_batches`: OK, 6 tests.
- `python -m unittest discover`: OK, 159 tests.
- `python -m apps.cli.main benchmark`: OK, 71 benchmarks, `average_wis=0.7336`.
- `python -m apps.cli.main hardware`: OK, Python 3.11.9.
- `python -m apps.cli.main adapt-memory --dry-run`: OK, `planned=0`, `applied=0`.
- `python -m apps.cli.main consolidate-memory --dry-run`: OK, `planned=0`, `applied=0`.
- `python -m apps.cli.main study-intake --dry-run`: OK, 5 fuentes, 12 claims, 2 conflictos.
- Dry-runs nuevos: validacion incremental, apply de decision file, cleanup confirmable, query profile balanceado, historia agregada y grouped diff compacto: OK.

## Tradeoffs

- La validacion incremental evita revisar todo un archivo grande, pero introduce seleccion manual de bloques/rangos.
- Los hints no corrigen automaticamente: orientan al humano y mantienen apply explicito.
- La herencia de query profiles es simple y legible, pero todavia manual.
- El cleanup por batch agrega una confirmacion extra para evitar mutaciones accidentales.
- La politica de competencia no promueve ni degrada memoria por si sola; solo ajusta cautela cuando la evidencia compite en retrieval.

## Pendiente para PHASE 18A

- Generar patches JSON sugeridos para decision files invalidos.
- Agregar expiracion/cleanup de batches de cleanup confirmados pero no aplicados.
- Balancear query sets por dominio/proyecto con cuotas mas expresivas.
- Mejorar la competencia entre evidencia cerrada y no gobernada con provenance/trust hints mas finos.
- Exportar grouped diffs con filtros persistidos y formatos mas compactos para revision humana.
- Agregar agregados historicos por periodo con comparativas entre ventanas.
