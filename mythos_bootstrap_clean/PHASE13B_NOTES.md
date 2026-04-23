# PHASE 13B NOTES - MYTHOS Study Engine con ingesta curada

## Objetivo

PHASE 13B convierte el Study Engine curado/offline en un flujo operativo de revision e ingesta controlada. MYTHOS ahora puede revisar claims por item, aprobar o rechazar decisiones, convertir claims aprobados en memoria RIFT con procedencia preservada y dejar snapshots auditables del estudio.

La fase sigue siendo prudente: no hay scraping masivo, no hay ingestion silenciosa y no se presenta como entrenamiento general.

## Study review decisions

Se agrego `study-review` como flujo CLI explicito para colas de estudio.

Capacidades principales:

- aprobar items concretos con `--approve-review-id`
- rechazar items concretos con `--reject-review-id`
- reabrir items con `--reopen-review-id`
- aprobar todo con `--approve-all`
- rechazar todo con `--reject-all`
- mantener `--dry-run` por defecto salvo `--apply`
- registrar razon humana con `--reason`

Cada decision queda auditada en `study_review_decisions.jsonl` con:

- `queue_token`
- `review_id`
- `item_type`
- `decision`
- `reason`
- `run_id`
- `timestamp`
- `source_id`, `claim_id` o `conflict_id` cuando aplica

## Ingesta curada a RIFT

`study-review --ingest-approved` permite convertir solo claims aprobados en memorias RIFT.

La ingesta preserva:

- `source_id`
- `source_kind`
- `source_subkind`
- `project_name`
- `path_ref`
- `section_ref`
- `claim_id`
- `queue_token`
- decision de revision asociada

El `source_ref` queda estructurado como referencia de estudio y las ingestas se registran en `study_ingested_claims.jsonl`. El flujo sigue siendo dry-run por defecto; aplicar requiere `--apply`.

## Tags de memoria de estudio

Las memorias nacidas desde estudio aprobado usan tags compactos y trazables:

- `study:approved`
- `study:claim:<claim_id>`
- `study:source:<source_id>`
- `study:source_kind:<kind>`
- `study:source_subkind:<subkind>`
- `study:project:<project_name>`
- `study:domain:<domain>`
- `study:source_conflict` cuando el claim arrastra conflicto entre tipos de fuente

Esto las diferencia de memorias ordinarias y permite inspection/debug/retrieval mas disciplinados.

## Extraccion desde codigo y tests

El extractor de claims dejo de depender solo de oraciones.

Ahora extrae senales livianas desde:

- nombres de funciones
- nombres de tests `test_*`
- asserts simples
- patrones `assert x == y`
- comentarios/docstrings
- frases `should`, `expect`, `returns`, `return`

Ejemplo cubierto por fixture:

```python
def test_ambiguous_request_uses_deep_reasoning():
    assert route(ambiguous_request) == "deep_reasoning"
```

Esto produce claims de test utiles sobre comportamiento, sin parser AST pesado.

## Study policy profiles

`data/fixtures/study_policy.json` ahora incluye perfiles versionados:

- `general_balanced`
- `crypto_strict`
- `framework_docs_first`

La politica puede seleccionar perfil por dominio o proyecto. Los perfiles ajustan pesos por tipo/subtipo de fuente, umbrales de revision, reglas de conflicto e ingesta prudente.

El fallback interno sigue disponible si el archivo falta o esta corrupto.

## Conflictos source-type en evidencia real

Los conflictos entre tipos de fuente ahora influyen cuando entran como evidencia real:

- RIFT penaliza de forma pequena memorias con `study:source_conflict`.
- RIFT deja influencia compacta `study_source_type_conflict` en debug.
- LATTICE detecta la senal y agrega nota cauta de conflicto source-type.
- AION puede escoger `epistemic_policy=conflict_aware`.

No se resuelve automaticamente verdad entre doc/codigo/test/example; se vuelve visible y prudente.

## Snapshots/exportes

`study-review --export-snapshot` genera exportes JSON auditables con:

- fuentes
- claims
- decisiones
- conflictos
- claims aprobados
- claims ingeridos

En `--apply` se escriben en `data/runtime/study_snapshots/` y se indexan en `study_snapshot_index.jsonl`. En `--dry-run` se devuelven sin persistir.

## Inspect-study vNext

`inspect-study` ahora puede inspeccionar:

- `--review-queues`
- `--decisions`
- `--ingested`
- `--snapshots`
- `--sources`
- `--claims`
- `--conflicts`

Filtros nuevos o ampliados:

- `--queue-token`
- `--source-id`
- `--claim-id`
- `--project`
- `--domain`
- `--kind`
- `--status`
- `--since-days`
- `--limit`

## PRISM vNext

Se agregaron senales PHASE 13B:

- `study_review_decision_quality`
- `approved_claim_ingestion_readiness`
- `source_type_evidence_discipline`
- `study_provenance_memory_quality`
- `study_export_auditability`

El benchmark integra estas senales en floors por caso y `metric_failures`.

## CLI

Comandos principales:

```bash
python -m apps.cli.main study-intake --dry-run
python -m apps.cli.main study-intake --apply --review-queue
python -m apps.cli.main inspect-study --review-queues --decisions
python -m apps.cli.main study-review --queue-token <token> --approve-all --dry-run
python -m apps.cli.main study-review --queue-token <token> --approve-review-id claim_002 --apply
python -m apps.cli.main study-review --queue-token <token> --ingest-approved --dry-run
python -m apps.cli.main study-review --queue-token <token> --export-snapshot --dry-run
```

## Fixtures

Se actualizaron fixtures de estudio:

- README, docs, codigo, tests y ejemplo de un repo curado.
- Test con assert que refuerza comportamiento frente a ejemplo enganoso.
- Politica con perfiles por dominio/proyecto.
- Casos PRISM para decisiones de review, ingesta aprobada, disciplina source-type y memoria con procedencia completa.

## Validaciones

- `python -m unittest discover`: OK, 107 tests en 22.978s.
- `python -m apps.cli.main hardware`: OK, Python 3.11.9 y perfil local reportado.
- `python -m apps.cli.main benchmark`: OK, 57 benchmarks, `average_wis=0.7404`.
- `python -m apps.cli.main adapt-memory --dry-run`: OK, `planned=0`, `applied=0`.
- `python -m apps.cli.main consolidate-memory --dry-run`: OK, `planned=0`, `applied=0`.
- `python -m apps.cli.main study-intake --dry-run`: OK, 5 fuentes, 13 claims, 6 conflictos, sin persistencia.
- Flujo `study-review` en root temporal: OK, 3 items revisables, 3 decisiones auditadas, 2 claims planificados para ingesta RIFT en dry-run.

## Tradeoffs

- La revision es CLI y auditable, pero no interactiva visual.
- La ingesta a RIFT exige decisiones previas; es mas segura, pero requiere mas pasos humanos.
- La extraccion desde codigo/tests es util para casos simples, pero no reemplaza analisis AST o ejecucion real de tests.
- La politica por perfiles es flexible, aunque todavia manual.
- Los conflictos source-type solo afectan respuestas si la memoria conflictiva entra en retrieval; no contaminan todo el sistema.
- Los snapshots son JSON estables, no reportes de lectura humana refinados.

## Pendiente para PHASE 14A

- Aprobar/rechazar colas grandes desde archivos de decision o rangos.
- Crear reportes humanos mas legibles a partir de snapshots de estudio.
- Agregar revert/tombstone explicito para memorias RIFT creadas desde claims aprobados.
- Mejorar extraccion por lenguaje con analizadores livianos opcionales y sin dependencia pesada.
- Conectar conflictos source-type aprobados con un contrato compartido mas rico.
- Empezar ingestion curada de repos locales reales mediante allowlist, licencias y limites estrictos.
