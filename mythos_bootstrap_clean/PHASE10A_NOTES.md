# PHASE 10A NOTES

## Cambios realizados

- Agregado rollback/revert real desde `adaptation_ledger.jsonl`.
- Agregadas opciones CLI para `adapt-memory`:
  - `--apply`
  - `--dry-run`
  - `--revert <run_id>`
  - `--last-run-revert`
- El ledger distingue ajustes y eventos de revert mediante `event_type`.
- `adaptation_summary.json` ahora incluye resumen por memoria, resumen por query, ultimos ajustes y estados compactos.
- Se agregaron candidatos operativos:
  - `memory_promotion_candidates`
  - `memory_degradation_candidates`
  - `memory_conflict_watchlist`
- RIFT usa conflictos persistentes del summary para penalizar de forma pequena y conservadora memorias bajo vigilancia.
- `SupportEvaluation` ahora incluye `section_grounding`.
- La evaluacion de soporte primario revisa secciones centrales, definicion/diferencia e importancia, no solo el texto completo.
- PRISM usa el grounding por seccion para `primary_support_grounding`.
- Se agregaron fixtures PHASE 10A para promocion, degradacion/conflicto y primary evidence con vocabulario coincidente pero soporte pobre.
- Se agregaron tests de gobernanza de adaptacion, revert, summary, retrieval conflict-aware y grounding por seccion.

## Politica de rollback/revert

El revert es explicito y no corre automaticamente.

Modos soportados:

- `adapt-memory --revert <run_id>`
- `adapt-memory --last-run-revert`
- ambos pueden combinarse con `--dry-run`

El revert restaura `gravity_score` y `confidence` usando los valores `before` del ledger. Si una memoria ya no existe o el ledger no tiene valores suficientes, ese item se marca como skipped y el resto continua.

Cada revert registra:

- `event_type=revert`
- `run_id` del revert
- `reverted_run_id`
- `memory_id`
- valores before/after del revert
- timestamp
- `dry_run`

## Conflicto persistente en retrieval

RIFT lee `data/runtime/adaptation_summary.json` y aplica una penalizacion pequena cuando una memoria aparece como conflictiva de forma persistente.

Politica inicial:

- el umbral de conflicto persistente es `2`
- una memoria en `conflict_watch` recibe una penalizacion pequena
- memorias promotables pueden recibir un boost minimo
- la influencia se expone en debug como `adaptation_influences`

La regla es prudente: ayuda a desempatar o bajar ruido repetido, pero no elimina memorias por un solo episodio.

## Summary compacto

`adaptation_summary.json` ahora permite inspeccionar:

- `memory_summary`
- `query_summary`
- `memory_promotion_candidates`
- `memory_degradation_candidates`
- `memory_conflict_watchlist`
- `last_adjustments`
- conteos de senales
- eventos crudos antes/despues de compaction

Esto prepara una consolidacion futura sin aplicar promociones automaticamente.

## Grounding por frase/seccion

`evaluate_support_snapshot` ahora extrae secciones basicas de la respuesta y mide soporte contra:

- bloque central
- definicion
- diferencia clave
- importancia
- ejemplo

Esto reduce falsos positivos donde una memoria comparte palabras con la respuesta, pero no sostiene la afirmacion principal.

## Validaciones ejecutadas

- `python -m unittest discover`: OK, 67 tests ejecutados.
- `python -m apps.cli.main hardware`: OK.
- `python -m apps.cli.main benchmark`: OK, 41 casos, `average_wis` 0.7448.
- `python -m apps.cli.main adapt-memory --dry-run`: OK.

## Tradeoffs

- `average_wis` bajo levemente frente a PHASE 9B (`0.7464` -> `0.7448`) porque se agregaron casos mas duros y el grounding primario es mas estricto.
- El revert restaura scores principales, pero todavia no limpia todo posible metadato auxiliar.
- Los conflictos persistentes afectan retrieval de forma conservadora; todavia no gobiernan sintesis o tono por si solos.
- Los candidatos de promocion/degradacion son reportes auditables, no consolidacion automatica.

## Preparado para PHASE 10B

PHASE 10B deberia:

- agregar inspeccion CLI de ledger y summaries
- mejorar revert de tags/metadatos auxiliares
- convertir candidatos promotables/degradables en consolidacion explicita y reversible
- usar conflicto persistente tambien en LATTICE/AION cuando afecte la respuesta
- refinar grounding por frase con secciones mas explicitas de LATTICE
