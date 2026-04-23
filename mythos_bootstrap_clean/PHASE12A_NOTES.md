# PHASE 12A NOTES - MYTHOS

## Resumen

PHASE 12A convierte la gobernanza de consolidacion en un flujo mas usable: review queues con token, politicas versionadas, inspeccion historica, claims nativos de LATTICE y primeras senales de consolidacion basada en claims.

## Review queue

- `consolidate-memory --review-queue` crea una cola auditable con candidatos sugeridos.
- Cada item recibe `review_id`, `memory_id`, accion propuesta, preview y razon.
- `consolidate-memory --queue-token <token> --approve-review-id <id>` permite aplicar un subset revisado.
- `--reject-review-id` marca rechazos explicitos.
- `--approve-all` aprueba todo lo no rechazado.
- La aplicacion sigue siendo dry-run salvo `--apply`.

El resultado separa:

- `suggested`: candidatos del summary.
- `approved`: items aprobados por la revision.
- `rejected`: items rechazados explicitamente.
- `omitted`: items no aprobados o filtrados por politica.
- `applied`: cambios realmente escritos.

## Politica Versionada

Se agrego `data/fixtures/governance_policy.json`.

La politica incluye:

- limites por dominio (`domain_batch_limits`);
- limites por intent (`intent_batch_limits`);
- reglas de promocion prudente;
- reglas de degradacion prudente;
- reglas de conflict-watch;
- version de politica (`phase12a-1`).

`AdaptationLog` carga esta politica desde el root activo y conserva fallback Python compatible si el JSON no existe o no es valido.

## Inspeccion Historica

`inspect-adaptation` agrega:

- `--history` para leer `adaptation_summary_history.jsonl`;
- `--review-queues` para leer colas de revision;
- filtros por `--memory-id`, `--run-id`, `--domain`, `--intent`, `--since-days` y `--limit`.

Los snapshots historicos ahora incluyen:

- `summary_id`;
- `memory_ids`;
- dominios e intents observados;
- resumen por dominio e intent;
- contadores de candidatos;
- version de politica usada.

## Claims Nativos LATTICE

LATTICE ahora emite `LatticeClaim` durante la sintesis.

Claims soportados:

- `definition_claim`;
- `key_difference_claim`;
- `importance_claim`;
- `example_claim`;
- `mechanism_claim`.

Los claims viajan por el pipeline como `lattice_claims`, se guardan en replay y aparecen en la salida JSON de `ask` sin cambiar la respuesta textual estable.

## Grounding Por Claim

`SupportEvaluation` usa claims nativos cuando existen y reporta:

- `explicit_claim_grounding`;
- `native_claim_grounding`;
- ganador entre primary/support;
- `winner_memory_id`;
- ids de memoria nativos del claim;
- seccion del claim.

PRISM agrega:

- `review_queue_quality`;
- `versioned_policy_governance`;
- `native_claim_grounding_quality`;
- `claim_based_consolidation_readiness`.

## Consolidacion Basada En Claims

La adaptacion ahora genera senales adicionales cuando:

- una memoria sostiene repetidamente un claim nativo central;
- una memoria de soporte gana frente a la primary en un claim critico;
- una primary pierde claramente contra soporte en claims nativos.

Esto alimenta `claim_support` y `claim_failures` dentro de `adaptation_summary.json`, y complementa los contadores previos de feedback.

## ConflictPairRecord Enriquecido

`ConflictPairRecord` ahora incluye:

- `related_domains`;
- `related_intents`;
- `relevance_hints`;
- `last_query_family`;
- `recency_status`;
- estado `active`, `observed` o `stale` segun ocurrencias y politica.

No resuelve la verdad entre memorias, pero da mas contexto para inspeccion, retrieval y futuras consolidaciones.

## Validaciones

- `python -m unittest discover`: OK, 93 tests.
- `python -m apps.cli.main hardware`: OK.
- `python -m apps.cli.main benchmark`: OK, 53 casos, `average_wis=0.7427`.
- `python -m apps.cli.main adapt-memory --dry-run`: OK, sin mutar memoria.
- `python -m apps.cli.main consolidate-memory --dry-run`: OK, sin mutar memoria.

Categorias PRISM:

- `definition=0.7407`;
- `mechanism=0.7484`;
- `comparison=0.749`.

Todas las regresiones globales, por categoria, por caso y por metricas pasaron.

## Tradeoffs

- El WIS baja levemente frente a PHASE 11B por fixtures nuevos y senales mas estrictas.
- La review queue evita copiar `memory_id` manualmente, pero aun usa tokens/ids en CLI.
- Las politicas versionadas son simples y editables; si crecen mucho convendra modularizarlas.
- Los claims nativos mejoran trazabilidad, pero siguen siendo heuristicas textuales livianas.
- La consolidacion por claims prepara mejor promocion/degradacion, pero todavia no debe aplicarse automaticamente.

## Preparado Para PHASE 12B o 13A

- Inspeccion dedicada de review queues y decisiones historicas.
- Aprobacion/rechazo por rangos o archivos de decision.
- Politicas versionadas por perfil de dominio/intencion.
- Claims con ids estables emitidos por LATTICE.
- Ledger de cambios por claim para consolidacion reversible mas fina.
- Mejor diferenciacion entre memoria presente, evidencia usada y evidencia usada por claim.
