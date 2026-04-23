# PHASE 11B NOTES - MYTHOS

## Objetivo

PHASE 11B convierte la gobernanza de memoria en un flujo mas usable por humanos: inspeccion pretty por memoria, aprobacion granular de consolidacion, uso mas profundo de `ConflictPairRecord`, cleanup del historial de adaptacion y grounding por claims explicitos.

## Cambios principales

- `inspect-adaptation --memory --memory-id <id> --view pretty` agrega una salida legible con:
  - preview de contenido
  - gravity/confidence
  - access count
  - source ref
  - semantic tags
  - estado resumido
  - soporte acumulado
  - conflict pairs relevantes
  - eventos recientes de adaptacion y consolidacion
- `consolidate-memory --approve-id <memory_id>` permite aplicar solo un subset revisado del lote.
- El resultado de consolidacion separa `suggested`, `approved`, `omitted`, `domain_counts` e `intent_counts`.
- La consolidacion aplica limites por dominio e intent desde `ADAPTATION_POLICY`.
- Las promociones quedan bloqueadas si una memoria tiene conflictos acumulados.
- `adapt-memory --cleanup` limpia explicitamente `adaptation_ledger.jsonl` y `adaptation_summary_history.jsonl` por cantidad, edad o tamano; escribe solo con `--apply`.
- `compact_feedback` guarda snapshots historicos compactos de summary.
- `ConflictPairRecord` se propaga con mas contexto: RIFT lo expone en influencias, el pipeline marca tags efimeros de pair id, LATTICE lo detecta y AION lo incluye en trace/policy.
- `SupportEvaluation.explicit_claim_grounding` mide claims inferidos desde secciones LATTICE: definition, key difference, importance, example, takeaway y mechanism.
- PRISM agrega `human_review_readiness`, `conflict_pair_response_alignment`, `adaptation_history_hygiene` y `explicit_claim_grounding_quality`.

## Politica de revision y aplicacion

- `consolidate-memory` sigue en dry-run por defecto salvo `--apply`.
- `--review-only` devuelve un lote revisable sin mutacion.
- `--approve-id` restringe la aplicacion a ids concretos revisados.
- Los candidatos omitidos registran razon: filtro, no aprobado, limite por dominio/intent, max-items o conflicto.
- Revert sigue usando el ledger de consolidacion existente.

## Validaciones

- `python -m unittest discover`: OK, 86 tests en 26.305s.
- `python -m apps.cli.main hardware`: OK, Python 3.11.9.
- `python -m apps.cli.main benchmark`: OK, 50 benchmarks, `average_wis=0.7438`.
- `python -m apps.cli.main adapt-memory --dry-run`: OK, `planned=0`, `applied=0`.
- `python -m apps.cli.main consolidate-memory --dry-run`: OK, `planned=0`, `applied=0`.

Categorias PRISM:

- `definition=0.7417`
- `mechanism=0.7514`
- `comparison=0.749`

Todas pasaron floors globales, por categoria, por caso y por metricas de disciplina/adaptacion/gobernanza.

## Fixtures y tests

Fixtures agregados:

- `phase11b_human_review_readiness`
- `phase11b_conflict_pair_response_alignment`
- `phase11b_explicit_claim_grounding`

Tests agregados:

- Vista pretty por memoria.
- Aprobacion granular por `approve-id`.
- Limites por dominio/intencion en consolidacion.
- Cleanup de `adaptation_ledger.jsonl` y summary history.
- Conflict pair llegando a policy y respuesta.
- Grounding por claim donde support gana.
- Senales PRISM PHASE 11B.

## Tradeoffs

- `average_wis` queda estable frente a PHASE 11A, pero con tres casos y cuatro senales nuevas.
- La vista pretty es texto estable, no interfaz interactiva.
- La aprobacion por id es auditable, pero obliga a copiar ids desde review/inspect.
- Las politicas por dominio/intencion son manuales.
- `explicit_claim_grounding` sigue siendo heuristico textual.
- `ConflictPairRecord` mejora tono y policy, pero no decide verdad automaticamente.

## Preparado para PHASE 12A

- Flujo de revision mas ergonomico para aprobar/rechazar candidatos por lote.
- Politicas de batch versionables si crecen.
- Inspeccion historica de `adaptation_summary_history.jsonl`.
- Claims emitidos directamente por LATTICE en vez de inferidos del texto final.
- Consolidacion basada en evidencia de claims, no solo contadores.
