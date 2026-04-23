# PHASE 9B NOTES

## Cambios realizados

- Se implemento adaptacion conservadora real sobre memoria persistente.
- Se agrego el comando explicito:
  - `python -m apps.cli.main adapt-memory`
  - `python -m apps.cli.main adapt-memory --dry-run`
- `AdaptationLog` ahora puede:
  - compactar feedback
  - agregar señales acumuladas
  - planificar ajustes
  - aplicar cambios pequenos a `gravity_score` y `confidence`
  - registrar ledger auditable
- Se agregaron archivos runtime:
  - `data/runtime/adaptation_ledger.jsonl`
  - `data/runtime/adaptation_summary.json`
- PRISM agrega:
  - `adaptation_signal_quality`
  - `primary_support_grounding`
  - `tangential_usage_severity`
  - `adjustment_readiness`
- `evaluate_support_snapshot` evalua evidencia primaria contra la parte central de la respuesta, no solo contra todo el texto.
- `used_tangential_contamination` es mas estricta sobre uso central, no solo mencion incidental.
- Se agregaron fixtures PHASE 9B para refuerzo, degradacion y conflicto persistente.
- Se agregaron tests para motor de adaptacion, ledger, dry-run, compactacion, scoring primario refinado y CLI.

## Politica conservadora

La adaptacion no corre automaticamente. Requiere comando explicito.

Politica inicial:

- minimo soporte acumulado: `2`
- maximo ajustes por corrida: `12`
- delta maximo por memoria: `0.04`
- paso de gravity: `0.015`
- paso de confidence: `0.012`
- limites de gravity: `0.05` a `0.98`
- limites de confidence: `0.20` a `0.98`

El objetivo es corregir lentamente, con evidencia acumulada, sin sobrerreaccionar a un episodio aislado.

## Ledger y auditoria

Cada ajuste aplicado registra:

- `run_id`
- `memory_id`
- accion (`reinforce` o `degrade`)
- valores before/after
- delta aplicado
- soporte acumulado
- razones
- timestamp
- si fue dry-run

El ledger vive en:

- `data/runtime/adaptation_ledger.jsonl`

## Feedback compaction

El feedback crudo sigue en:

- `data/runtime/adaptation_feedback.jsonl`

La compactacion conserva eventos recientes y escribe resumen en:

- `data/runtime/adaptation_summary.json`

Por ahora el resumen es simple: conteos de senales y eventos retenidos.

## Evaluacion primaria refinada

La evaluacion de primary evidence ahora mira la parte central de la respuesta y combina:

- overlap con texto central
- `target_coverage`
- `intent_alignment`
- score de evidencia

Esto reduce falsos positivos donde la memoria comparte vocabulario pero no sostiene la respuesta principal.

## Tangencialidad usada

Se distingue:

- tangencialidad presente en retrieval
- tangencialidad usada en la parte central de la respuesta
- severidad de uso tangencial

La metrica sigue siendo heuristica, pero ya no se dispara solo porque una memoria ruidosa estuvo disponible.

## Validaciones ejecutadas

- `python -m unittest discover`: OK, 62 tests ejecutados.
- `python -m apps.cli.main hardware`: OK.
- `python -m apps.cli.main benchmark`: OK, 38 casos, `average_wis` 0.7464.
- `python -m apps.cli.main adapt-memory --dry-run`: OK.

## Tradeoffs

- La adaptacion ya cambia memoria, pero solo cuando se invoca explicitamente.
- No hay rollback todavia; el ledger deja la base para implementarlo.
- Los conflictos persistentes se cuentan, pero aun no modifican retrieval por si solos.
- La compactacion evita crecimiento caotico, pero todavia no produce una vista avanzada por memoria/query.
- El scoring primario es mejor, pero sigue siendo simbolico y textual.

## Preparado para PHASE 10A

PHASE 10A deberia:

- agregar rollback/revert desde ledger
- usar conflictos persistentes en retrieval
- consolidar feedback por memoria y query
- promover memorias con soporte acumulado
- degradar distractores repetidos con politica reversible
