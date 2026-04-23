# PHASE 15B NOTES - MYTHOS

## Objetivo

PHASE 15B cierra la primera version de gobernanza por ciclos del Study Engine. La fase formaliza estados de ciclo, acumula operaciones por `cycle_id`, agrega auditoria before/after de retrieval, habilita overrides temporales de budget auditables y mejora la revision humana desde CLI sin romper comandos existentes.

## Cambios principales

- `StudyEngine` ahora soporta estados formales de ciclo: `open`, `reviewed`, `closed` y `archived`.
- `study-cycle` permite abrir, marcar como revisado, cerrar, reabrir, archivar, resumir y exportar reportes de ciclo.
- `cycle_summary` acumula intake, decisiones, ingestas, tombstones, restores, snapshots, reports, auditorias de retrieval, transiciones y overrides.
- `study-impact --before-after` compara retrieval con memoria activa frente a tombstone/restore simulado.
- Se agrega historial acotado de queries de auditoria en `study_retrieval_queries.jsonl` y resumen before/after en `study_retrieval_before_after.jsonl`.
- Los overrides temporales de budget quedan registrados por ciclo/proyecto con requester, razon, alcance, expiracion opcional y run id.
- `study-cycle` puede revisar pendientes por ciclo y aprobar/rechazar subsets sin salirse del flujo auditable de study review queues.
- `inspect-study` agrega vistas de cycle summary, overrides, query history y auditorias before/after.
- Los diffs ciclo-contra-ciclo ahora incluyen un reporte Markdown/texto con delta de budget, eventos, memoria, revision y riesgo.
- PRISM agrega metricas para estado de ciclo, acumulacion, before/after, overrides, readiness de revision humana por ciclo y diffs humanos.

## CLI nueva o ampliada

- `study-cycle --open|--mark-reviewed|--close|--reopen|--archive --apply|--dry-run`
- `study-cycle --review-pending --approve-review-id ... --reject-review-id ... --approve-all`
- `study-cycle --project <name> --override-max-claims N --reason ... --reviewer ...`
- `study-cycle --diff --cycle-id <a> --cycle-id-b <b>`
- `study-impact --before-after --action tombstone|restore --cycle-id ... --record-query`
- `inspect-study --cycle-summary --overrides --query-history --before-after --cycle-id ...`

## Politica y fixtures

- `study_policy.json` sube a `phase15b-1` e incluye `cycle_governance`.
- `project_budgets.json` sube a `phase15b-1` e incluye `override_policy`.
- `cycle_overrides_phase15b.json` documenta un override temporal fixture.
- `study_cycles_phase15b.json` documenta ciclos fixture open/closed con acumulacion, override y before/after.
- `seed_knowledge.json` agrega casos benchmark para cycle state/acumulacion y before-after/budget override.

## Tradeoffs

- Los estados son explicitos y auditables, pero aun son una maquina de estados CLI simple; no hay workflow interactivo.
- El before/after de retrieval usa scoring liviano sobre memorias de estudio, no una simulacion semantica pesada.
- Los overrides de budget son potentes pero deliberadamente acotados por ciclo y requieren razon/requester.
- Los reportes humanos son Markdown estable, no UI visual ni diff interactivo.

## Riesgos pendientes

- Un ciclo puede cerrarse aunque existan pendientes si el operador lo fuerza; PHASE 16A deberia agregar guardrails configurables.
- La query history solo se registra cuando se pide explicitamente `--record-query --apply`.
- El diff humano resume cambios relevantes, pero todavia no genera comparaciones por claim con comentarios humanos lado a lado.
- Los overrides no tienen flujo de expiracion/cleanup dedicado mas alla de `expires_at` y filtrado en runtime.

## Preparacion para PHASE 16A

- Gobernanza por ciclo ya tiene estado, resumen acumulado, diffs y reportes.
- Retrieval impact puede auditar before/after real sobre memorias de estudio.
- Los budgets pueden recibir excepciones temporales auditadas.
- `inspect-study` ya puede funcionar como tablero JSON para cycles, overrides y auditorias.
