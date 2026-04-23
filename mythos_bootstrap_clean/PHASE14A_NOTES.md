# PHASE 14A NOTES - MYTHOS Study Engine para repos locales curados

## Objetivo

PHASE 14A lleva el Study Engine de fixtures curados a repos locales reales bajo allowlist, limites estrictos y auditoria humana. No hay GitHub remoto, scraping masivo ni ingestion silenciosa.

La fase agrega tambien reversibilidad para memorias RIFT nacidas de claims aprobados, reportes Markdown y un contrato mas rico para conflictos entre tipos de fuente.

## Local Repo Study

`study-intake` ahora soporta repos locales:

```bash
python -m apps.cli.main study-intake \
  --dry-run \
  --repo-path data/fixtures/local_repo_sample \
  --allowlist data/fixtures/local_repo_allowlist.json \
  --review-queue
```

El repo local solo se estudia si aparece en una allowlist explicita. La allowlist puede declarar:

- `path`
- `project_name`
- `domain`
- `license`
- `policy_profile`

Limites aplicados:

- maximo de archivos
- tamano maximo por archivo
- profundidad maxima
- extensiones permitidas
- exclusion de `.git`, `node_modules`, caches, builds y binarios comunes

El modo sigue siendo `--dry-run` por defecto salvo `--apply`.

## Gobernanza de Licencia

El Study Engine detecta de forma liviana archivos `LICENSE*` o `COPYING*` y clasifica licencias conocidas como:

- MIT
- Apache-2.0
- BSD
- GPL

Si no hay licencia o no se reconoce, el source queda con `license_status=unknown` y se emite warning. Esto se propaga a:

- `StudySource.metadata`
- review queues
- reportes
- tags de memoria cuando aplica

No pretende ser compliance legal completa; es una alarma operativa para no estudiar fuentes locales a ciegas.

## Bulk Review

`study-review` agrega revision mas ergonomica para colas grandes:

```bash
python -m apps.cli.main study-review --queue-token <token> --approve-range 2-5 --dry-run
python -m apps.cli.main study-review --queue-token <token> --reject-range claim_010:claim_014 --apply
python -m apps.cli.main study-review --queue-token <token> --decision-file decisions.json --dry-run
```

El archivo de decision acepta campos como:

```json
{
  "approve": ["claim_002"],
  "reject_ranges": ["1-1"],
  "approve_except": ["conflict_009"],
  "reason": "human bulk review"
}
```

Cada item sigue generando una decision auditable en `study_review_decisions.jsonl`.

## Tombstone / Restore

Se agrego `study-memory`:

```bash
python -m apps.cli.main study-memory --memory-id <memory_id> --tombstone --dry-run
python -m apps.cli.main study-memory --memory-id <memory_id> --tombstone --apply --reason "bad claim"
python -m apps.cli.main study-memory --memory-id <memory_id> --restore --apply
```

Tombstone no borra memoria; la marca con `study:tombstoned`, baja confianza/gravity segun policy y escribe un ledger en `study_memory_tombstones.jsonl`.

RIFT evita usar memorias tombstoned en retrieval y deja una influencia de debug `study_tombstoned`.

## Study Memory Inspection

`inspect-study --memories` muestra un workspace compacto para memorias derivadas del Study Engine:

- `memory_id`
- `claim_id`
- `source_id`
- `queue_token`
- `review_id`
- decision asociada
- licencia/fuente
- estado activo/tombstoned
- tags de estudio
- conflictos asociados
- tombstones recientes

Ejemplo:

```bash
python -m apps.cli.main inspect-study --memories --tombstones --memory-id <memory_id>
```

## Reportes Humanos

`study-review --export-report` genera Markdown con:

- resumen de sources
- claims
- conflictos
- decisiones
- claims ingeridos

En `--apply`, se guarda bajo `data/runtime/study_reports/` y se indexa en `study_report_index.jsonl`. En `--dry-run`, solo devuelve el texto.

## Extraccion Por Lenguaje

La extraccion ahora incluye heuristicas transparentes para:

- Python: `def`, docstrings, comentarios, `if` + `return`, asserts.
- JavaScript/TypeScript: `function`, `const fn =>`, `test(...)`, `it(...)`, `expect(...).toBe(...)`.
- JSON/YAML config: flags y valores como claims de configuracion.

No hay parser AST ni ejecucion de tests; son reglas auditables y livianas.

## Conflictos Source-Type Enriquecidos

`StudyConflictRecord` ahora incluye:

- `severity`
- `active`
- `confidence_hint`
- `preferred_source_hint`
- `affected_claim_ids`
- `affected_memory_ids`
- `policy_hint`

Esto hace que review, retrieval, AION/LATTICE y futuras politicas de tombstone tengan mas contexto sin resolver automaticamente la verdad.

## PRISM vNext

Se agregaron senales PHASE 14A:

- `local_repo_study_governance`
- `license_awareness_quality`
- `study_memory_reversibility`
- `human_audit_report_quality`
- `language_aware_claim_extraction`
- `source_conflict_contract_richness`

El benchmark reporta floors para estas senales y las incluye en `metric_failures`.

## Fixtures

Nuevos fixtures:

- `data/fixtures/local_repo_sample/README.md`
- `data/fixtures/local_repo_sample/LICENSE`
- `data/fixtures/local_repo_sample/src/router.py`
- `data/fixtures/local_repo_sample/tests/router.test.js`
- `data/fixtures/local_repo_sample/config/router.json`
- `data/fixtures/local_repo_allowlist.json`

Tambien se agregaron casos PHASE 14A en `seed_knowledge.json`.

## Validaciones

- `python -m unittest discover`: OK, 115 tests en 47.842s.
- `python -m apps.cli.main hardware`: OK, Python 3.11.9 y perfil local reportado.
- `python -m apps.cli.main benchmark`: OK, 59 benchmarks, `average_wis=0.7392`.
- `python -m apps.cli.main adapt-memory --dry-run`: OK, `planned=0`, `applied=0`.
- `python -m apps.cli.main consolidate-memory --dry-run`: OK, `planned=0`, `applied=0`.
- `python -m apps.cli.main study-intake --dry-run`: OK, 5 fuentes, 13 claims, 6 conflictos.
- `python -m apps.cli.main study-intake --dry-run --repo-path data/fixtures/local_repo_sample --allowlist data/fixtures/local_repo_allowlist.json --review-queue --max-files 4`: OK, 4 fuentes, 10 claims, 0 conflictos.
- Flujo temporal `study-review` + `study-memory`: OK, 1 memoria ingerida, tombstone dry-run `planned=1`, `applied=0`, reporte dry-run generado.

## Tradeoffs

- La allowlist aumenta seguridad y control, pero agrega friccion operativa.
- La licencia detectada es una pista, no una garantia legal.
- Tombstone mantiene la memoria para auditoria, asi que el almacenamiento no se reduce.
- La extraccion por lenguaje mejora casos comunes, pero no entiende todo el codigo.
- El reporte Markdown es legible, pero no reemplaza una UI de revision.
- El contrato de conflicto es mas rico, aunque sigue siendo una senal para humanos y politicas prudentes.

## Pendiente para PHASE 14B

- Aprobar/rechazar colas desde archivos de decision con comentarios por item.
- Crear diffs entre snapshots/reportes de estudio.
- Agregar revert/tombstone por lotes con confirmacion granular y resumen de impacto.
- Mejorar heuristicas estructurales por lenguaje sin dependencias pesadas.
- Conectar conflictos source-type enriquecidos con `ConflictPairRecord` global.
- Preparar allowlists multi-repo con presupuesto por proyecto, licencia y dominio.
