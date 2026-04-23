# PHASE 19A - MYTHOS

## Objetivo

Convertir Study Mode en un flujo guiado y casi operativo de punta a punta: promocion segura de patch previews, dashboards por periodo, compaction con snapshots, sampling por release/proyecto/dominio, pesos de competencia por project budget y un comando guiado que encadene intake, review, patch, audit, cleanup y report en dry-run.

## Cambios principales

- `study-cycle --promote-patch-preview` promueve patch previews revisados a decision files oficiales.
- La promocion valida antes de escribir, no toca el decision file original y audita preview, destino, reviewer, razon, run id y resultado.
- `study-cycle --period-dashboard` genera dashboards Markdown/JSON por `day`, `week`, `canonical` o `project`.
- `study-cycle --compact-ledgers` compacta ledgers operativos con snapshot resumido previo.
- `study-mode` crea un flujo guiado en preview: intake, review queue, decision patch, query audit, cleanup preview, report export y dashboard.
- `inspect-study` agrega vistas de promoted previews, period dashboards, compaction snapshots, guided runs y pesos efectivos de competencia.
- `study_query_sets.json` sube a `phase19a-1` con `router_guided_release` y ventana `release_2026_04`.
- `project_budgets.json` sube a `phase19a-1` con `competition_weights` por proyecto.
- La precedencia de pesos queda: `study_policy`, luego `query_profile`, luego `project_budget`.
- RIFT usa pesos del budget del proyecto cuando la memoria recuperada trae `study:project:*`.
- PRISM agrega:
  - `preview_promotion_governance`
  - `guided_study_mode_quality`
  - `period_dashboard_quality`
  - `ledger_compaction_hygiene`
  - `project_budget_competition_weight_quality`
  - `end_to_end_study_flow_readiness`

## Fixtures y pruebas

- Nuevo `data/fixtures/study_mode_phase19a.json`.
- `data/fixtures/study_policy.json` actualizado a `phase19a-1`.
- `data/fixtures/study_query_sets.json` actualizado a `phase19a-1`.
- `data/fixtures/project_budgets.json` actualizado a `phase19a-1`.
- Nuevos casos PHASE 19A en `data/fixtures/seed_knowledge.json`.
- Nueva suite `tests/test_phase19a_guided_study_mode.py`.

## Validaciones

- `python -m unittest tests.test_phase19a_guided_study_mode`: OK, 6 tests.
- `python -m unittest tests.test_phase17b_operable_batches tests.test_phase18b_study_mode_polish tests.test_phase19a_guided_study_mode`: OK, 18 tests.
- `python -m unittest discover`: OK, 177 tests.
- `python -m apps.cli.main hardware`: OK, Python 3.11.9.
- `python -m apps.cli.main benchmark`: OK, 77 benchmarks, `average_wis=0.7281`.
- `python -m apps.cli.main adapt-memory --dry-run`: OK, `planned=0`, `applied=0`.
- `python -m apps.cli.main consolidate-memory --dry-run`: OK, `planned=0`, `applied=0`.
- `python -m apps.cli.main study-intake --dry-run`: OK, 5 fuentes, 12 claims, 2 conflictos, policy `phase19a-1`.
- Preview promotion dry-run en root temporal: OK, valido sin escribir decision file oficial.
- Period dashboard dry-run: OK, Markdown/JSON generado sin persistir.
- Compaction preview dry-run: OK, snapshot preview sin mutacion.
- Guided Study Mode dry-run: OK, flujo completo en preview.
- Query profile release dry-run: OK, `router_guided_release` ejecuto 12 queries sin escritura.
- Inspect-study PHASE 19A: OK, promoted previews, period dashboard, compaction snapshots, guided runs y pesos efectivos.

## Tradeoffs

- La promocion segura agrega un paso formal al flujo humano, pero evita mutaciones silenciosas.
- `study-mode` todavia es un orquestador CLI de dry-run, no una experiencia interactiva paso a paso.
- La compaction conserva snapshots resumidos, no una copia completa de todo lo removido.
- Los dashboards de periodo son legibles y referenciales, pero no navegables como UI.
- Los pesos por project budget son prudentes y pequenos; ayudan ranking/tono, no resuelven verdad semantica.

## Pendiente para PHASE 19B

- Checkpoints por paso para promover y aplicar decision files desde `study-mode`.
- Dashboards persistidos con indices cruzados a reportes, diffs y decision files.
- Retention por tipo de ledger con snapshots historicos consultables.
- Sampling por release real desde manifests/tags, no solo ventanas canonicas manuales.
- Auditoria de competencia que explique por que una memoria gano frente a otra.
- Lotes revisables dentro del flujo guiado para query audit y cleanup.
