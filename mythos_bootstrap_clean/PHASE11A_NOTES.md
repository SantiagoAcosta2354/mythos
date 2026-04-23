# PHASE 11A NOTES - MYTHOS

## Objetivo

PHASE 11A hace mas operable la gobernanza de memoria: inspeccion por memoria concreta, pares conflictivos persistentes como contrato formal, consolidacion por lotes con filtros/revision, cleanup explicito del ledger de consolidacion y grounding mas conectado a secciones reales de LATTICE.

## Cambios principales

- `inspect-adaptation --memory --memory-id <id>` devuelve un workspace compacto para una memoria concreta: preview, scores actuales, tags, source ref, resumen, conflict pairs e historial reciente.
- `ConflictPairRecord` formaliza pares conflictivos persistentes con id estable, memorias involucradas, ocurrencias, soporte, estado, dominio, intent, razones y `last_seen`.
- `adaptation_summary.json` ahora incluye `conflict_pairs`, dominios/intents por memoria y ultimos ajustes/consolidaciones.
- RIFT expone pares conflictivos en `adaptation_influences` cuando una memoria recibe penalizacion conservadora por conflicto persistente.
- `consolidate-memory` agrega filtros por `--candidate-type`, `--domain`, `--intent`, limite `--max-items` y modo `--review-only`.
- `consolidate-memory --cleanup` agrega retencion explicita de `consolidation_ledger.jsonl` por cantidad, edad o tamano, sin borrar por defecto.
- `SupportEvaluation.lattice_section_grounding` mide soporte por secciones LATTICE: `definition`, `key_difference`, `importance`, `example`, `takeaway` y `steps`.
- PRISM agrega `memory_inspection_quality`, `conflict_pair_governance`, `batch_consolidation_readiness` y `lattice_section_grounding_quality`.

## Politica de gobernanza

- Ninguna consolidacion se aplica silenciosamente: `consolidate-memory` conserva dry-run por defecto salvo `--apply`.
- `--review-only` devuelve un lote con previews y filtros aplicados, sin mutar memoria ni ledger.
- Cleanup de `consolidation_ledger.jsonl` requiere `--cleanup`; para escribir cambios tambien requiere `--apply`.
- Los pares conflictivos persistentes son senales de watch/penalizacion prudente, no eliminacion ni degradacion agresiva automatica.

## Fixtures y pruebas

Fixtures agregados:

- `phase11a_memory_inspection_workspace`
- `phase11a_conflict_pair_contract`
- `phase11a_lattice_section_grounding`

Tests agregados:

- Inspeccion por `memory_id` via CLI.
- Contrato formal de conflict pair en summary.
- Consolidacion por lotes con filtros y `review_only`.
- CLI de `consolidate-memory --review-only`.
- Cleanup de `consolidation_ledger.jsonl`.
- Grounding por secciones LATTICE donde support sostiene mejor la seccion real.

## Validaciones

- `python -m unittest discover`: OK, 79 tests en 24.658s.
- `python -m apps.cli.main hardware`: OK, Python 3.11.9.
- `python -m apps.cli.main benchmark`: OK, 47 benchmarks, `average_wis=0.7438`.
- `python -m apps.cli.main adapt-memory --dry-run`: OK, `planned=0`, `applied=0`.
- `python -m apps.cli.main consolidate-memory --dry-run`: OK, `planned=0`, `applied=0`.

Categorias PRISM:

- `definition=0.7408`
- `mechanism=0.7588`
- `comparison=0.749`

Todas pasaron floors globales, por categoria, por caso y por metricas de disciplina/adaptacion/gobernanza.

## Tradeoffs

- `average_wis` queda practicamente estable frente a PHASE 10B (`0.7439` -> `0.7438`) con tres fixtures mas estrictos.
- La inspeccion por memoria es JSON estable, no una UI interactiva.
- `ConflictPairRecord` formaliza el contrato, pero todavia no resuelve automaticamente que memoria es correcta.
- `lattice_section_grounding` mejora granularidad, pero sigue siendo heuristico textual.
- La revision humana es por lote y filtros; no hay aprobacion item-by-item todavia.

## Preparado para PHASE 11B / 12A

- Vista CLI mas amigable para memoria concreta.
- Aprobacion item-by-item en consolidacion por lotes.
- Politicas por dominio/intencion para limites de consolidacion.
- Uso mas profundo de `ConflictPairRecord` en tono, respuesta y futuras consolidaciones.
- Cleanup/retention para `adaptation_ledger.jsonl` y summaries historicos.
- Grounding con frases centrales seleccionadas explicitamente por LATTICE.
