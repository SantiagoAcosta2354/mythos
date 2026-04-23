# PHASE 15A NOTES - Project Budgets, Retrieval Impact Audit, Governance Cycles

## Resumen

PHASE 15A sube el Study Engine de gobernanza por item/repo a gobernanza por proyecto y por ciclo. La fase introduce budgets versionables, `cycle_id`, auditoria de impacto sobre retrieval, risk preview antes de cambios, inspeccion centrada por proyecto y reportes humanos por ciclo.

## Project Budgets

- El archivo `data/fixtures/project_budgets.json` define budgets versionados por proyecto.
- Cada budget puede declarar dominio, perfil de politica preferido, nivel de riesgo y limites por ciclo:
  - `max_sources_per_cycle`
  - `max_claims_per_cycle`
  - `max_ingestions_per_cycle`
  - `max_tombstones_per_cycle`
  - `allowed_license_status`
  - `allowed_domains`
- `study-intake` aplica budgets por proyecto y deja `budget_summary.omitted` con razones como `max_claims_per_cycle`, `license_status_not_allowed:*` o `domain_not_allowed:*`.

## Governance Cycles

- `study-intake --cycle-id <id>` agrupa la operacion bajo un ciclo explicito.
- Si no se pasa `cycle_id`, MYTHOS genera ids `study_cycle_<timestamp>`.
- El ledger runtime `study_cycles.jsonl` registra eventos de ciclo para intake, revision, ingesta, tombstone/restore, snapshots y reportes.
- La ingesta sin `--cycle-id` crea un ciclo operacional nuevo y conserva `parent_cycle_id` cuando viene de una cola previa.

## Retrieval Impact Audit

- `study-impact --dry-run` audita memoria de estudio por proyecto, cola, fuente, claim, memory id o query.
- La salida reporta:
  - memorias activas/tombstoned
  - proyectos/fuentes afectadas
  - conflictos asociados
  - `risk_preview`
  - `top_impacted`
- `inspect-study --retrieval-impact` expone el mismo resumen dentro de la vista de inspeccion.

## Pre-change Risk Preview

- `study-intake` incluye `prechange_risk_preview` cuando budgets omiten claims o fuentes.
- `study-memory --tombstone/--restore --dry-run` incluye `risk_preview` y `retrieval_impact` antes de aplicar.
- Esto mantiene mutaciones explicitas y permite revisar impacto antes de tocar memoria RIFT.

## Inspect By Project

- `inspect-study --project <name> --cycles --memories --retrieval-impact` permite revisar un proyecto concreto.
- `project_summary` resume budget, fuentes, claims, memorias derivadas y ultimo ciclo visto.
- Las memorias de estudio agregan `cycle_ids` y `governance_state` para distinguir activo, tombstoned, restored, conflicto de claim, licencia desconocida y source watch.

## Snapshot And Cycle Diffs

- `export_snapshot` puede incluir `cycle_id`, tombstones y eventos de ciclo.
- `compare_snapshots` reporta decisiones cambiadas, tombstones/restores agregados y contexto de ciclo.
- `compare_cycles` compara proyectos y eventos entre dos ciclos.
- `study-cycle --export-report --dry-run` genera Markdown por ciclo.

## PRISM

Se agregaron senales PHASE 15A:

- `project_budget_governance`
- `retrieval_impact_audit_quality`
- `governance_cycle_traceability`
- `license_budget_discipline`
- `prechange_risk_signal_quality`
- `project_diff_auditability`

Los benchmarks agregan fixtures de project budgets y retrieval impact audit con floors estables.

## Validaciones

- `python -m unittest discover`: OK, 128 tests ejecutados en 28.551s.
- `python -m apps.cli.main hardware`: OK.
- `python -m apps.cli.main benchmark`: OK, 61 benchmarks, `average_wis=0.7397`.
- `python -m apps.cli.main adapt-memory --dry-run`: OK, `planned=0`, `applied=0`.
- `python -m apps.cli.main consolidate-memory --dry-run`: OK, `planned=0`, `applied=0`.
- `python -m apps.cli.main study-intake --dry-run`: OK.
- `python -m apps.cli.main study-intake --dry-run --repo-manifest data/fixtures/local_repo_manifest.json --allowlist data/fixtures/local_repo_allowlist.json --review-queue --cycle-id cycle_cli_dryrun`: OK.
- `python -m apps.cli.main study-impact --dry-run --project local-router --query "ambiguous requests deep reasoning"`: OK.
- `python -m apps.cli.main study-memory --project local-router --tombstone --dry-run`: OK.
- `python -m apps.cli.main study-cycle --cycle-id cycle_cli_dryrun --export-report --dry-run`: OK.
- `python -m apps.cli.main inspect-study --cycle-diff --cycle-id-a cycle_cli_dryrun --cycle-id-b study_cycle_missing`: OK.

## Tradeoffs

- Los budgets bajos priorizan control y trazabilidad sobre recall.
- El audit de retrieval es heuristico; sirve para previsualizar riesgo, no como verificacion semantica profunda.
- Los ciclos operacionales pueden separarse del ciclo de intake si no se pasa `--cycle-id` en cada comando.
- Los reportes Markdown son revisables y versionables, pero no interactivos.
- La disciplina de licencia/dominio sigue siendo ligera y requiere revision humana.

## Preparado Para PHASE 15B

- Cierre formal de ciclos con estados.
- Conteos acumulados por ciclo completo.
- Diffs humanos ciclo contra ciclo.
- Audit de retrieval con queries historicas y before/after real.
- Overrides temporales de budget auditables.
- Flujo interactivo de revision humana sobre cycles sin romper CLI.
