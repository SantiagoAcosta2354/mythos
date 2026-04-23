# PHASE 16B - MYTHOS

## Objetivo

Convertir la gobernanza por ciclos en una capa mas operativa y repetible: guardrails configurables, cleanup programable de overrides vencidos, query sets canonicos por proyecto, diffs humanos filtrables y generacion de decision files desde reportes/ciclos.

## Cambios principales

- `study_policy.json` sube a `phase16b-1` y declara politica de cierre configurable:
  - `require_bypass_if_pending_reviews`
  - `require_bypass_if_active_conflicts`
  - `require_bypass_if_high_risk`
  - `require_reason_min_length`
- `study-cycle --close` evalua la politica efectiva y mantiene bypass explicito/auditable con `--bypass-guardrails` y `--guardrail-reason`.
- `study-cycle --cleanup-overrides` acepta `--cleanup-age-hours` para preview/apply de cleanup programable por ciclo/proyecto/edad, sin editar filas antiguas.
- Se agrega `data/fixtures/study_query_sets.json` para queries canonicas por proyecto y proposito:
  - `retrieval_impact`
  - `before_after_tombstone`
  - `before_after_restore`
  - `cycle_audit`
- `study-impact --query-set --query-purpose ...` ejecuta esos sets sin escribir por defecto.
- `compare_cycles` y `inspect-study --claim-source-diff` aceptan filtros por reviewer, prioridad, proyecto, source kind y estado de claim/review.
- `study-cycle --export-decision-file` genera un JSON editable con review ids, listas approve/reject/reopen, comentarios, reviewers y prioridades.
- `inspect-study` agrega vistas para query sets, cleanup preview, bypass history, decision files generados y diffs filtrados.
- Los reportes de ciclo incluyen un bloque PHASE 16B con politica efectiva, bypasses, cleanup candidates, query sets y decision files.
- RIFT/LATTICE reconocen mejor ciclos `closed` y `archived`: cerrado da un hint positivo pequeno; archivado reduce prioridad operativa y activa cautela si aparece como evidencia real.
- PRISM agrega metricas:
  - `configurable_guardrail_governance`
  - `override_cleanup_operability`
  - `canonical_query_audit_quality`
  - `filtered_human_diff_quality`
  - `cycle_state_policy_discipline`
  - `decision_file_export_quality`

## Fixtures y pruebas

- Nuevo `data/fixtures/study_query_sets.json`.
- Nuevo `data/fixtures/cycle_policy_phase16b.json`.
- Nuevos casos PHASE 16B en `data/fixtures/seed_knowledge.json`.
- Nueva suite `tests/test_phase16b_operable_cycle_governance.py`.

## Validaciones

- `python -m unittest tests.test_phase16b_operable_cycle_governance`: OK, 6 tests.
- `python -m unittest discover`: OK, 146 tests.
- `python -m apps.cli.main hardware`: OK, Python 3.11.9.
- `python -m apps.cli.main benchmark`: OK, 67 benchmarks, `average_wis=0.7351`.
- `python -m apps.cli.main adapt-memory --dry-run`: OK, `planned=0`, `applied=0`.
- `python -m apps.cli.main consolidate-memory --dry-run`: OK, `planned=0`, `applied=0`.
- `python -m apps.cli.main study-intake --dry-run`: OK, 5 fuentes, 12 claims, 2 conflictos.
- `study-cycle --close --dry-run`: OK, bloqueo por guardrail cuando falta razon.
- `study-cycle --cleanup-overrides --cleanup-age-hours 1 --dry-run`: OK, preview sin mutacion.
- `study-impact --query-set --query-purpose before_after_tombstone --dry-run`: OK, query set canonico ejecutado.
- `study-cycle --export-decision-file --dry-run`: OK, preview JSON generado sin persistir.
- `inspect-study` extendido y `cycle-diff` filtrado: OK.

## Tradeoffs

- El minimo de longitud de razon queda configurable, pero el default se mantiene bajo para no romper flujos historicos; los bloqueos fuertes viven en pending reviews, active conflicts y high risk.
- El cleanup programable es explicito y append-only; conserva trazabilidad pero el ledger sigue creciendo.
- Los query sets canonicos son simples y editables, pero aun manuales por proyecto.
- El decision file export evita NLP pesado: produce un JSON utilizable, no interpreta Markdown libre.
- La politica `archived` en retrieval es deliberadamente pequena; afecta tono/ranking solo cuando esa evidencia entra realmente al retrieval.

## Pendiente para PHASE 17A

- Round-trip completo de decision files: generar, editar, validar, aplicar y reportar errores por item.
- Query sets por perfil/proyecto/dominio con muestreo controlado desde historial real.
- Cleanup asistido con reporte de impacto previo y confirmacion explicita por lote.
- Politicas cycle-aware mas finas cuando evidencia cerrada/archivada compite con evidencia no gobernada.
- Diff Markdown dedicado con agrupacion por source, reviewer y prioridad.
- Inspeccion historica de bypasses y cleanup por ventanas temporales.
