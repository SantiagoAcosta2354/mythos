# PHASE 18A - MYTHOS

## Objetivo

Abrir el primer Study Mode realmente usable sobre la gobernanza acumulada: reparacion asistida de decision files, query profiles mas expresivos, cleanup batches con expiracion, competencia de evidencia con provenance/trust hints, grouped diffs mas compactos y dashboards CLI agregados.

## Cambios principales

- `study-cycle --suggest-decision-patch` genera sugerencias por item para decision files invalidos:
  - `suggested_fix`
  - `suggested_action`
  - `normalized_status`
  - `missing_fields`
  - `duplicate_resolution_hint`
  - operaciones estilo JSON patch
- El flujo queda patch-aware: export, validate, suggest-patch, revalidate preview temporal y apply explicito.
- Los patches sugeridos no editan automaticamente el archivo humano.
- `study_query_sets.json` sube a `phase18a-1` con jerarquia:
  - global
  - domain
  - project
  - team
  - environment
- Los query profiles soportan cuotas explicitas:
  - `max_per_domain`
  - `max_per_project`
  - `max_per_team`
  - `max_recent`
  - `max_historical`
- `study-impact` puede ejecutar profiles jerarquicos con `--query-team`, `--query-environment` y quotas, siempre dry-run salvo `--apply`.
- Cleanup batches confirmados pero no aplicados pueden inspeccionarse, expirar y limpiarse de forma append-only.
- `inspect-study` agrega:
  - suggested patches
  - cleanup batch lifecycle
  - query profile resolution
  - governance dashboard
  - competition summary
- `compare_cycles` agrega un Markdown compacto de Study Mode para grouped diffs, con filtros persistidos.
- RIFT/LATTICE usan hints de provenance, trust y governance maturity cuando evidencia closed/archived/ungoverned compite realmente en retrieval.
- PRISM agrega metricas:
  - `suggested_patch_quality`
  - `patch_roundtrip_governance`
  - `query_profile_hierarchy_quality`
  - `pending_cleanup_batch_hygiene`
  - `provenance_trust_competition_discipline`
  - `governance_dashboard_quality`

## Fixtures y pruebas

- Nuevo `data/fixtures/study_decision_file_invalid_phase18a.json`.
- Nuevo `data/fixtures/cycle_policy_phase18a.json`.
- Nuevo `data/fixtures/cleanup_batches_phase18a.json`.
- `data/fixtures/study_query_sets.json` actualizado a `phase18a-1`.
- `data/fixtures/study_policy.json` actualizado a `phase18a-1`.
- Nuevos casos PHASE 18A en `data/fixtures/seed_knowledge.json`.
- Nueva suite `tests/test_phase18a_study_mode.py`.

## Validaciones

- `python -m unittest tests.test_phase18a_study_mode`: OK, 6 tests.
- `python -m unittest discover`: OK, 165 tests.
- `python -m apps.cli.main hardware`: OK, Python 3.11.9.
- `python -m apps.cli.main benchmark`: OK, 73 benchmarks, `average_wis=0.7317`.
- `python -m apps.cli.main adapt-memory --dry-run`: OK, `planned=0`, `applied=0`.
- `python -m apps.cli.main consolidate-memory --dry-run`: OK, `planned=0`, `applied=0`.
- `python -m apps.cli.main study-intake --dry-run`: OK, 5 fuentes, 12 claims, 2 conflictos.
- `study-cycle --suggest-decision-patch --revalidate-suggested-patch --dry-run`: OK con root temporal y cola fixture.
- `study-cycle --cleanup-overrides --expire-cleanup-batches --cleanup-batch-age-hours 1 --dry-run`: OK, preview sin mutacion.
- `study-impact --query-set --query-profile router_study_mode --query-team core-study --query-environment local --max-per-team 1 --dry-run`: OK, profile jerarquico ejecutado.
- `inspect-study --governance-dashboard --cleanup-batch-lifecycle --query-resolution`: OK, dashboard y resolucion respondieron estable.

## Tradeoffs

- Los patches sugeridos son asistencia, no auto-reparacion. Esto evita mutaciones peligrosas, pero deja decisiones ambiguas en manos humanas.
- La jerarquia de query profiles es legible y versionable, aunque manual.
- El lifecycle de cleanup batches preserva auditoria append-only, con el costo de mas filas en runtime.
- Los dashboards CLI son JSON estable para scripts/revision, no una UI visual.
- La competencia por provenance/trust es prudente y solo influye cuando esa evidencia aparece; no reemplaza verificacion semantica profunda.
- `average_wis` bajo levemente frente a PHASE 17B por benchmarks nuevos y mayor cautela.

## Pendiente para PHASE 18B

- Exportar un archivo patch-preview opcional generado desde suggested patches, sin tocar el original.
- Aplicar/revalidar patches por lote con reporte de errores restantes.
- Crear dashboards Markdown para revision humana rapida.
- Mejorar query sampling con cuotas por team/environment y ventanas canonicas.
- Agregar cleanup/retention para ledgers de suggested patches, cleanup batch lifecycle y dashboards.
- Afinar pesos de competition policy por source kind, trust hint y madurez de ciclo.
