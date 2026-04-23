# PHASE 13A NOTES - MYTHOS Study Engine curado

## Objetivo

PHASE 13A abre la etapa de estudio tecnico curado: MYTHOS puede registrar fuentes offline, evaluar su calidad, extraer claims con procedencia y preparar colas de revision antes de cualquier ingesta masiva real. No implementa scraping ni ingestion amplia de GitHub.

## Source model

Se agregaron contratos compartidos para fuentes y claims de estudio:

- `StudySource`: `source_id`, `source_kind`, `source_subkind`, proyecto, path/seccion, lenguaje, dominio, licencia, freshness/trust hints, contenido y metadata.
- `StudyClaim`: claim estable extraido desde una fuente, con tipo, procedencia, calidad, reliability, flags de conflicto y estado de revision.
- `StudyConflictRecord`: conflicto entre claims/fuentes, incluyendo claims, fuentes, tipo de conflicto, source types, razon, estado y dominio.

Los tipos cubren repos/docs/files/snippets/examples y subtipos como `readme`, `docs`, `code`, `test`, `example` e `issue`.

## Intake curado offline

Se agrego `mythos_core/runtime/study.py` con `StudyEngine`.

El intake soporta:

- fixtures versionados (`data/fixtures/study_sources.json`)
- archivo JSON local con fuentes curadas
- snippet manual desde CLI
- modo `--dry-run` por defecto
- persistencia explicita solo con `--apply`
- review queue opcional con `--review-queue`

El flujo escribe, solo bajo apply, ledgers runtime separados:

- `study_sources.jsonl`
- `study_claims.jsonl`
- `study_history.jsonl`
- `study_review_queue.jsonl`
- `study_conflicts.jsonl`

## Study policy

Se agrego `data/fixtures/study_policy.json`.

La politica versionada incluye:

- pesos por tipo de fuente
- pesos por subtipo
- reglas de revision requerida
- limites de intake
- reglas de conflicto entre source types

Hay fallback interno compatible si el archivo no existe o esta corrupto.

## Provenance-aware claims

`LatticeClaim` ahora puede transportar procedencia:

- `claim_id`
- `source_id`
- `source_kind`
- `source_subkind`
- `project_name`
- `path_ref`
- `section_ref`
- `provenance`

LATTICE rellena esos campos cuando una memoria proviene de refs tipo:

`study:<source_id>:<source_kind>:<source_subkind>:<path_ref>`

Los claims siguen siendo compatibles con la respuesta textual normal.

## Study review queue

`study-intake --review-queue` crea una cola especifica para estudio con items de:

- fuentes de baja confianza o marketing
- claims que requieren revision
- conflictos entre source types

La cola queda identificada con `queue_token` y cada item tiene `review_id`, tipo, fuente/claim/conflicto, razon y estado sugerido.

## Conflictos entre source types

PHASE 13A detecta conflictos livianos por polaridad opuesta y foco compartido. Ejemplos cubiertos:

- docs vs code
- code vs test
- code vs example
- readme marketing vs comportamiento mas concreto

No se resuelve automaticamente que fuente "gana"; el conflicto queda marcado para revision.

## Grounding con procedencia

`SupportEvaluation` separa mejor:

- memorias presentes en retrieval/contexto
- memorias usadas en la respuesta
- memorias usadas por claim
- uso por tipo de fuente

`native_claim_grounding` conserva la procedencia del claim, por lo que PRISM puede medir mejor si una respuesta fue sostenida por docs, codigo, tests o ejemplos.

## PRISM vNext

Se agregaron senales de readiness para estudio:

- `study_source_quality`
- `claim_provenance_quality`
- `source_type_conflict_governance`
- `study_review_queue_quality`
- `provenance_grounding_quality`

El benchmark reporta floors por caso para estas metricas y las integra a `metric_failures`.

## CLI

Comandos nuevos:

```bash
python -m apps.cli.main study-intake --dry-run
python -m apps.cli.main study-intake --dry-run --review-queue
python -m apps.cli.main study-intake --apply --review-queue
python -m apps.cli.main inspect-study --history --review-queues
python -m apps.cli.main inspect-study --sources --claims --conflicts
```

Filtros de inspeccion:

- `--queue-token`
- `--source-id`
- `--domain`
- `--kind`
- `--since-days`
- `--limit`

## Fixtures

Se agrego `data/fixtures/study_sources.json` con un mini repo curado:

- README
- docs
- codigo
- tests
- ejemplo

El fixture fuerza casos como README/example menos confiables, tests reforzando comportamiento y conflictos entre codigo/tests/example.

Tambien se agregaron dos casos PRISM a `seed_knowledge.json`:

- readiness de fuente de estudio
- grounding con procedencia

## Validaciones

- `python -m unittest discover`: OK, 99 tests en 25.083s.
- `python -m apps.cli.main hardware`: OK, Python 3.11.9 y perfil local reportado.
- `python -m apps.cli.main benchmark`: OK, 55 benchmarks, `average_wis=0.7421`.
- `python -m apps.cli.main adapt-memory --dry-run`: OK, `planned=0`, `applied=0`.
- `python -m apps.cli.main consolidate-memory --dry-run`: OK, `planned=0`, `applied=0`.
- `python -m apps.cli.main study-intake --dry-run`: OK, 5 fuentes, 8 claims, 3 conflictos, sin persistencia.

## Tradeoffs

- El intake es deliberadamente offline y curado; no intenta rastrear web ni GitHub real.
- La extraccion de claims usa heuristicas livianas por oraciones; no entiende codigo profundamente.
- Los conflictos usan polaridad textual simple y pueden generar falsos positivos.
- La procedencia mejora trazabilidad, pero no certifica verdad semantica.
- `study-intake --dry-run` inicializa runtime para mantener compatibilidad del stack local, aunque no persiste los ledgers de estudio.

## Pendiente para PHASE 13B

- Agregar aprobacion/rechazo de study review queues.
- Convertir claims de estudio aprobados en ingesta controlada hacia memoria RIFT.
- Enriquecer parser de codigo/tests sin dependencias pesadas.
- Agregar perfiles de study policy por dominio/proyecto.
- Usar conflictos de source type para influir en retrieval/respuesta cuando esos claims entren como evidencia real.
- Crear snapshots de estudio exportables para auditoria humana.
