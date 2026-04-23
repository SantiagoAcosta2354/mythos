# PHASE 19B - MYTHOS

## Objetivo

Convertir Study Mode en un flujo guiado realmente operativo: checkpoints por paso, dashboards persistidos, snapshots historicos de compaction, release-aware sampling y auditoria explicita de competencia entre memorias en retrieval.

## Cambios principales

- `study-mode` ahora agrega `guided_checkpoints`, `reviewable_batches`, `checkpoint_step` y `apply_step` para revisar el flujo por etapas sin aplicar cambios silenciosos.
- `study-cycle --period-dashboard` persiste dashboards Markdown/JSON con referencias a reportes, diffs, decision files y cleanup batches.
- `study-cycle --compact-ledgers` deja historial consultable en `study_ledger_compaction_history.jsonl`.
- `study_query_sets.json` incluye `release_metadata` y `release_manifest_local_router.json` aporta version/tag reales para `release_2026_04`.
- `cleanup_operational_ledgers` aplica retention por tipo de ledger usando la policy de `study_policy.json`.
- `inspect-study` agrega vistas para checkpoints guiados, dashboards persistidos, historial de compaction, release-aware sampling y auditoria de competencia.
- RIFT registra `competition_audit` cuando una memoria cerrada/gobernada compite con evidencia no gobernada o de menor trust.
- PRISM agrega las senales: `guided_checkpoint_governance`, `persisted_dashboard_auditability`, `historical_compaction_snapshot_quality`, `release_aware_sampling_quality`, `retrieval_competition_audit_quality` y `staged_study_flow_operability`.

## Tradeoffs

- Los checkpoints mejoran la operabilidad, pero añaden una capa mas de estado auditable.
- Los dashboards persistidos y los snapshots historicos incrementan el numero de ledgers, aunque facilitan revision posterior.
- El sampling por release usa metadata real cuando existe, pero sigue dependiendo de manifests/tags curados en el repo.
- La auditoria de competencia explica senales de ranking/tono, no una verdad semantica definitiva.
