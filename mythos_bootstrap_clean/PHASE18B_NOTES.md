# PHASE 18B - MYTHOS

## Objetivo

Pulir y cerrar la primera version usable de Study Mode: patch previews exportables, revalidacion/aplicacion por lote de patches sugeridos, dashboards Markdown, sampling con ventanas canonicas, retention de ledgers operativos y pesos configurables para competencia de evidencia.

## Cambios principales

- `study-cycle --export-patch-preview` genera un archivo preview separado desde suggested patches sin tocar el decision file original.
- `study-cycle --apply-suggested-patches` revalida el preview generado y reporta items corregidos, items aun invalidos y errores restantes por item; sigue en dry-run salvo `--apply`.
- `study-cycle --dashboard-markdown` genera dashboard Markdown legible ademas del JSON, con top proyectos, ciclos con bypass, cleanup batches, query runs y actividad de patches.
- `study-impact` agrega `--canonical-window`, `--max-per-environment` y `--max-per-window` para sampling explicito por ventanas y cuotas mas finas.
- `study_query_sets.json` sube a `phase18b-1` con ventanas canonicas por proyecto/global: `last_7d`, `last_30d`, `release_window` y `audit_window`.
- `study-cycle --retention-cleanup` agrega preview/apply para retention de ledgers operativos: patch suggestions, patch previews, batch patch applications, cleanup lifecycle y dashboard history.
- `inspect-study` agrega vistas para patch previews, batch patch status, dashboard Markdown, resolucion de ventana canonica, retention preview y pesos activos de competition policy.
- `study_policy.json` sube a `phase18b-1` con politica de patch previews, batch patch apply, retention y pesos configurables por `source_kind`, `trust_hint`, `governance_maturity` y `cycle_state`.
- RIFT usa esos pesos configurables solo cuando las memorias de estudio entran en retrieval real.
- PRISM agrega senales PHASE 18B:
  - `patch_preview_operability`
  - `batch_patch_governance_quality`
  - `markdown_dashboard_quality`
  - `canonical_window_sampling_quality`
  - `ledger_retention_hygiene`
  - `configurable_competition_weight_quality`

## Fixtures y pruebas

- Nuevo `data/fixtures/study_mode_phase18b.json`.
- Nuevo `data/fixtures/competition_weights_phase18b.json`.
- `data/fixtures/seed_knowledge.json` agrega dos casos PHASE 18B.
- Nueva suite `tests/test_phase18b_study_mode_polish.py`.
- Se ajusto `tests/test_phase18a_study_mode.py` para aceptar que el resolver de query sets ahora reporte `phase18b` cuando usa el fixture actualizado.

## Validaciones

- `python -m unittest tests.test_phase18b_study_mode_polish`: OK, 6 tests.
- `python -m unittest tests.test_phase17b_operable_batches tests.test_phase18b_study_mode_polish`: OK, 12 tests.
- `python -m unittest discover`: OK, 171 tests.
- `python -m apps.cli.main hardware`: OK, Python 3.11.9.
- `python -m apps.cli.main benchmark`: OK, 75 benchmarks, `average_wis=0.7299`.
- `python -m apps.cli.main adapt-memory --dry-run`: OK, `planned=0`, `applied=0`.
- `python -m apps.cli.main consolidate-memory --dry-run`: OK, `planned=0`, `applied=0`.
- `python -m apps.cli.main study-intake --dry-run`: OK, 5 fuentes, 12 claims, 2 conflictos, politica `phase18b-1`.
- `study-cycle --export-patch-preview --dry-run`: OK, 9 patches sugeridos, preview revalidado, sin escritura.
- `study-cycle --apply-suggested-patches --dry-run`: OK, 9 items corregidos en preview, 0 invalidos restantes en ese caso, sin aplicar.
- `study-cycle --dashboard-markdown --dry-run`: OK, Markdown generado con seccion `Patch Activity`, sin persistir.
- `study-cycle --retention-cleanup --retention-ledger patch_previews --retention-retain 1 --dry-run`: OK, preview de retention sin mutacion.
- `study-impact --query-set --canonical-window release_window --dry-run`: OK, ventana canonica resuelta y query profile ejecutado.
- `inspect-study --markdown-dashboard --retention-preview --competition-weights --canonical-window release_window`: OK, inspeccion extendida estable.

## Tradeoffs

- Patch preview exporta un archivo separado y auditable; eso protege el original, pero agrega un artefacto mas para revisar.
- Batch patch apply sigue siendo conservador: si el preview no revalida, no aplica y obliga a corregir el decision file humano.
- Los dashboards Markdown son rapidos de leer, pero no reemplazan una UI interactiva.
- La retention es append-only y explicita; reduce ledgers cuando se aplica, pero la auditoria de retention tambien genera historial.
- Las ventanas canonicas y cuotas son configuracion JSON manual; son repetibles, no auto-descubiertas.
- Los pesos de competencia son pequenos por diseno; ayudan en ranking/tono cuando hay competencia real, no resuelven verdad semantica.

## Pendiente para PHASE 19A

- Agregar un comando de apply seguro para escribir patch previews a una ubicacion revisada y luego promoverlos como decision file oficial.
- Crear dashboards Markdown agregados por periodo con enlaces a reportes/diffs relacionados.
- Agregar compaction con snapshots resumidos para ledgers de retention y dashboards.
- Afinar query sampling con ventanas canonicas por release real y perfiles por dominio/proyecto mas expresivos.
- Agregar policy de pesos por source_kind/trust configurable desde project budgets, no solo study policy global.
- Empezar a convertir Study Mode en flujo guiado de trabajo: intake, review, decision patch, query audit, cleanup y report en un solo comando dry-run.
