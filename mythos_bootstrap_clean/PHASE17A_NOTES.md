# PHASE 17A - MYTHOS

## Objetivo

Cerrar el round-trip operativo de decision files y subir la gobernanza cycle-aware a una capa mas usable: generar, editar, validar y aplicar decision files; perfilar query sets por proyecto/dominio; cleanup asistido con impacto previo; politicas mas finas cuando compiten evidencias gobernadas y no gobernadas; diffs claim/source mas compactos; e inspeccion historica por ventanas temporales.

## Cambios principales

- `study-cycle --export-decision-file` ahora genera archivos `phase17a-1` con politica de validacion embebida, comentarios, reviewers y prioridades.
- `study-cycle --validate-decision-file` valida decision files antes de aplicar:
  - ids inexistentes
  - estados invalidos
  - duplicados
  - conflictos approve/reject/reopen
  - reviewer faltante
  - comentario faltante en rechazos cuando la policy lo exige
- `study-cycle --apply-decision-file` aplica decision files validados sobre colas/ciclos, con dry-run por defecto y ledger `study_decision_file_apply.jsonl` solo bajo apply real.
- `study_query_sets.json` sube a `phase17a-1` con perfiles versionables por proyecto/dominio/proposito (`local_router_safety`, `systems_default`).
- `study-impact` agrega seleccion por `--query-profile`, `--domain` y sampling explicito desde historial con `--sample-history`.
- `cleanup_budget_overrides` agrega `impact_preview` con proyectos/ciclos afectados, overrides candidatos y riesgo operativo antes de limpiar.
- `compare_cycles` agrega grouped diff por source, reviewer, prioridad y estado, con export Markdown dry-run/apply.
- `inspect-study` agrega ventanas historicas con `--history-window`, `--history-kind`, `--history-since-days`, y vistas de grouped diff/query profile.
- LATTICE detecta competencia real entre evidencia de ciclo `closed`, `archived` y memoria de estudio no gobernada; la respuesta queda cauta solo cuando esa evidencia entra en retrieval.
- PRISM agrega:
  - `decision_file_roundtrip_quality`
  - `decision_validation_quality`
  - `query_profile_audit_quality`
  - `cleanup_impact_preview_quality`
  - `cycle_evidence_competition_discipline`
  - `historical_governance_inspection_quality`

## Fixtures y pruebas

- Nuevo `data/fixtures/cycle_policy_phase17a.json`.
- Nuevo `data/fixtures/study_decision_file_valid_phase17a.json`.
- Nuevo `data/fixtures/study_decision_file_invalid_phase17a.json`.
- `data/fixtures/study_query_sets.json` incluye perfiles y dominios.
- Nuevos casos PHASE 17A en `data/fixtures/seed_knowledge.json`.
- Nueva suite `tests/test_phase17a_roundtrip_governance.py`.

## Validaciones

- `python -m unittest tests.test_phase17a_roundtrip_governance`: OK, 7 tests.
- `python -m unittest discover`: OK, 153 tests.
- `python -m apps.cli.main hardware`: OK, Python 3.11.9.
- `python -m apps.cli.main benchmark`: OK, 69 benchmarks, `average_wis=0.7341`.
- `python -m apps.cli.main adapt-memory --dry-run`: OK, `planned=0`, `applied=0`.
- `python -m apps.cli.main consolidate-memory --dry-run`: OK, `planned=0`, `applied=0`.
- `python -m apps.cli.main study-intake --dry-run`: OK, 5 fuentes, 12 claims, 2 conflictos.
- `study-cycle --validate-decision-file --dry-run`: OK con root temporal y cola fixture, `valid=true`.
- `study-cycle --apply-decision-file --dry-run`: OK con root temporal y cola fixture, `planned=2`, `applied=0`.
- `study-cycle --cleanup-overrides --cleanup-age-hours 1 --dry-run`: OK, impact preview sin mutacion.
- `study-impact --query-set --query-profile local_router_safety --sample-history --dry-run`: OK, query profile ejecutado sin escritura.
- `inspect-study --history-window ...`: OK, ventana historica estable.
- `study-cycle --diff --grouped-diff --export-grouped-diff --dry-run`: OK, Markdown de grouped diff generado sin persistir.
- `study-cycle --export-decision-file --dry-run`: OK, decision file preview `phase17a-1`.
- `study-cycle --export-report --dry-run`: OK, reporte incluye bloque PHASE 17A.

## Tradeoffs

- La validacion estricta hace mas seguro el apply, pero obliga a corregir archivos humanos con duplicados o decisiones ambiguas.
- El sampling desde historial es explicito y no invasivo; si no hubo queries registradas con apply real, puede devolver cero muestras.
- El cleanup impact preview es operacional y ligero, no una prueba semantica del efecto de cada override.
- La competencia cycle-aware mejora cautela cuando closed/archived/no-gobernado aparecen juntos, pero no resuelve verdad automaticamente.
- Los grouped diffs son utiles y exportables, aunque siguen siendo Markdown/JSON y no una UI interactiva.

## Pendiente para PHASE 17B

- Validacion incremental y sugerencias de correccion para decision files grandes.
- Query profiles con herencia mas rica por dominio/proyecto y sampling balanceado desde historial real.
- Cleanup asistido con confirmacion por lote y reporte posterior al apply.
- Politicas mas finas cuando evidencia cerrada compite con memoria no gobernada de alto score.
- Diff Markdown mas compacto con comentarios lado a lado por source/reviewer/prioridad.
- Inspeccion historica agregada por ventana temporal, no solo listado filtrado.
