# PHASE 22A - MYTHOS

## Objetivo

Convertir fixtures custom de Study Mode en una capa mas formal, reusable y automatizable: schema semantico versionado, manifests para sembrar paquetes/directorios, baseline comparativo en Markdown, filtros utiles para auditoria reciente y smoke validation reproducible sobre estudios pequenos propios.

## Cambios principales

- `seed-study-fixture` ahora entiende `fixture_schema_version`, `compatibility_version` y `migration_notes`.
- Se soportan schemas `1.0.0` y `1.0`; fixtures PHASE 21B sin version siguen funcionando con warning explicito de compatibilidad.
- Si un fixture o manifest usa una version no soportada, la CLI devuelve error claro y no hace fallback silencioso.
- `seed-study-fixture` y `validate-study-fixture` aceptan `--manifest` y `--package-dir`.
- Se agrego conversion manifest/directorio -> fixture interno sembrable:
  - lee archivos del paquete pequeno
  - genera `content`, `source_ref`, `path_ref`, source kind/subkind, trust y metadata
  - devuelve preview de memories sin sembrar cuando se usa dry-run
  - reporta errores por archivo/campo/razon
- El loader de manifest soporta JSON y un YAML simple sin dependencias pesadas.
- Se agrego manifest oficial para `curated_router_study_small`: `data/fixtures/curated_router_study_small_manifest.json`.
- Se agrego manifest invalido para validar errores explicitos: `data/fixtures/curated_router_study_small_manifest_invalid.json`.
- `validate-study-fixture` y `smoke-study-fixture` pueden comparar baseline y exportar Markdown comparativo con queries, memories usadas, disagreement ids, snippets, competition audit y deltas.
- `inspect-study` agrega vistas PHASE 22A:
  - `--fixture-schema`
  - `--manifest-summary`
  - `--manifest-build-preview`
  - `--baseline-markdown`
  - `--migrated-clusters`
  - `--package-seed-runs`
  - filtros recientes `--recent-winner-project`, `--recent-loser-project`, `--recent-query`, `--recent-source-kind`
- `recent_ask_audit` puede filtrarse por proyecto ganador/perdedor y queda alineado con auditoria de competencia persistida.
- Los clusters de disagreement usan una normalizacion prudente de source refs para conservar continuidad cuando se mueven o renombran paths razonablemente equivalentes.
- Se agrego `smoke-study-fixture` como flujo reproducible local: seed/build, queries canonicas, Markdown, baseline y comparacion.
- PRISM agrega senales PHASE 22A:
  - `semantic_fixture_schema_governance`
  - `manifest_seed_operability`
  - `package_to_fixture_conversion_quality`
  - `baseline_markdown_comparison_quality`
  - `recent_ask_audit_filter_quality`
  - `migrated_cluster_stability`
  - `smoke_validation_reproducibility`

## Schema de fixture custom

Top-level requerido:

- `version`
- `project`
- `cycle_id`
- `queries`
- `memories`

Top-level opcional:

- `domain`
- `fixture_schema_version`
- `compatibility_version`
- `migration_notes`

Memoria requerida:

- `content`
- `source_ref`
- `source_kind`
- `source_subkind`
- `trust`

Memoria opcional:

- `gravity_score`
- `confidence`
- `metadata`
- `readme_role`
- `tags`

Ejemplo minimo:

```json
{
  "fixture_schema_version": "1.0.0",
  "version": "router-small-v1",
  "project": "curated-router-small",
  "cycle_id": "cycle_router_small_v1",
  "domain": "systems",
  "queries": ["Should ambiguous requests always use deep reasoning?"],
  "memories": [
    {
      "content": "Docs say ambiguous requests should prefer deep reasoning.",
      "source_ref": "study:router-small-docs:doc:docs:docs/routing.md#claim=ambiguity",
      "source_kind": "doc",
      "source_subkind": "docs",
      "trust": "high"
    }
  ]
}
```

## Manifest minimo

Top-level requerido:

- `version`
- `project`
- `cycle_id`
- `queries`
- `sources`

Source requerido:

- `path`
- `source_kind`
- `source_subkind`
- `trust`

Ejemplo:

```json
{
  "manifest_schema_version": "1.0.0",
  "fixture_schema_version": "1.0.0",
  "version": "router-small-manifest-v1",
  "project": "curated-router-small",
  "cycle_id": "cycle_router_small_manifest_v1",
  "domain": "systems",
  "package_path": "curated_router_study_small",
  "queries": ["Should ambiguous requests always use deep reasoning?"],
  "sources": [
    {
      "path": "docs/routing.md",
      "source_kind": "doc",
      "source_subkind": "docs",
      "trust": "high"
    }
  ]
}
```

## Flujo recomendado

1. Preview/validacion:
   `python -m apps.cli.main seed-study-fixture --manifest data/fixtures/curated_router_study_small_manifest.json --dry-run`
2. Seed explicito:
   `python -m apps.cli.main seed-study-fixture --manifest data/fixtures/curated_router_study_small_manifest.json --apply`
3. Validacion con reporte:
   `python -m apps.cli.main validate-study-fixture --manifest data/fixtures/curated_router_study_small_manifest.json --dry-run --markdown-report --compare-baseline`
4. Smoke reproducible:
   `python -m apps.cli.main smoke-study-fixture --manifest data/fixtures/curated_router_study_small_manifest.json --dry-run --markdown-report --compare-baseline`

## Validaciones

- `python -m unittest tests.test_phase22a_manifest_smoke`: OK, 6 tests.
- `python -m unittest tests.test_phase21b_custom_fixture_governance tests.test_phase22a_manifest_smoke`: OK, 12 tests.
- `python -m unittest discover`: OK, 213 tests ejecutados en 58.288s.
- `python -m apps.cli.main hardware`: OK, Python 3.11.9, 12 CPUs, 15788 MB RAM total.
- `python -m apps.cli.main benchmark`: OK, 87 benchmarks, `average_wis=0.7262`.
- `python -m apps.cli.main adapt-memory --dry-run`: OK, `planned=0`, `applied=0`.
- `python -m apps.cli.main consolidate-memory --dry-run`: OK, `planned=0`, `applied=0`.
- `python -m apps.cli.main study-intake --dry-run`: OK, 5 fuentes vistas/seleccionadas, 13 claims extraidos, 6 conflictos, policy `phase22a-1`.
- Root temporal: `seed-study-fixture --fixture data/fixtures/study_bridge_phase21a.json --apply`: OK, 7 memorias sembradas con warning de compatibilidad 21B.
- Root temporal: `seed-study-fixture --fixture data/fixtures/study_bridge_router_small.json --apply`: OK, 7 memorias sembradas para `curated-router-small`.
- Root temporal: `validate-study-fixture --fixture data/fixtures/study_bridge_router_small.json --dry-run --markdown-report --compare-baseline`: OK, 3 queries, 16 disagreement claims, 2 filas de competencia.
- Root temporal: `validate-study-fixture --fixture data/fixtures/study_bridge_router_small.json --apply --markdown-report --export-markdown-report --write-baseline`: OK, Markdown y baseline comparativo escritos.
- Root temporal: `seed-study-fixture --manifest data/fixtures/curated_router_study_small_manifest.json --dry-run`: OK, 6 memorias planificadas, `applied=0`.
- Root temporal: `seed-study-fixture --manifest data/fixtures/curated_router_study_small_manifest.json --apply`: OK, 6 memorias sembradas desde manifest/directorio.
- Root temporal: `seed-study-fixture --manifest data/fixtures/curated_router_study_small_manifest_invalid.json --dry-run`: OK, rechazo explicito con 4 errores.
- Root temporal: `smoke-study-fixture --manifest data/fixtures/curated_router_study_small_manifest.json --apply --markdown-report --export-markdown-report --write-baseline --compare-baseline`: OK, 3 queries, 3 filas de competencia, baseline Markdown escrito.
- Root temporal: `inspect-study --seeded-fixtures --project curated-router-small --limit 20`: OK, `study_memories=20` tras seeds JSON + manifest del bloque de validacion.
- Root temporal: `ask --text "Should ambiguous requests always use deep reasoning?" --debug --markdown-report`: OK, 8 memorias, 6 claims, 6 snippets, evidence `conflict`, 1 fila de competencia.
- Root temporal: `ask --text "Does the router always use fast path?" --debug --markdown-report`: OK, 9 memorias, 8 claims, 7 snippets, evidence `conflict`, 1 fila de competencia.
- Root temporal: `ask --text "Summarize the disagreement between docs, code and tests for ambiguous requests." --debug --markdown-report`: OK, 10 memorias, 8 claims, 7 snippets, evidence `conflict`, 1 fila de competencia.
- Root temporal: `inspect-study --competition-audit --support-snapshot-snippets --recent-ask-audit --project curated-router-small --domain systems --limit 20`: OK, 2 filas de competencia, 20 snippets, 6 auditorias recientes.
- Root temporal: `inspect-study --recent-ask-audit --recent-loser-project curated-router-small --project curated-router-small --domain systems --limit 20`: OK, 2 filas filtradas por proyecto perdedor.
- Root temporal: `inspect-study --fixture-schema --manifest-summary --manifest-build-preview --baseline-markdown --migrated-clusters --package-seed-runs --manifest data/fixtures/curated_router_study_small_manifest.json --project curated-router-small --domain systems --limit 20`: OK, schema `phase22a`, 6 memories desde manifest, baseline Markdown encontrado, 9 clusters migrados.

Categorias PRISM:

- `definition=0.7304`
- `mechanism=0.7122`
- `comparison=0.7385`

Regresiones: global passed, categorias passed, casos passed y metricas secundarias/de gobernanza/custom-fixtures/schema/manifest/smoke passed.

## Tradeoffs

- El schema semantico es estricto en campos minimos; evita fallos silenciosos, pero exige manifests/fixtures mas disciplinados.
- YAML se soporta de forma simple y acotada, sin parser completo ni estructuras anidadas complejas.
- El auto-build desde manifest lee archivos como una memoria por fuente; es suficiente para paquetes pequenos, no un parser semantico profundo.
- Los clusters migrados usan normalizacion prudente de paths/source refs; conserva continuidad razonable, pero no fusiona migraciones ambiguas.
- El smoke reproducible escribe baseline cuando se pide `--apply --write-baseline`; en dry-run no deja huella.
- `average_wis` baja levemente frente a PHASE 21B (`0.7269` -> `0.7262`) por dos casos nuevos y reglas mas estrictas.

## Pendiente para PHASE 22B

- Promover el schema a documentacion de usuario versionada fuera de notas de fase.
- Agregar migraciones explicitas entre versiones de fixture cuando aparezca `1.1.0`.
- Crear soporte YAML mas completo solo si aparecen manifests reales que lo justifiquen.
- Dividir archivos largos en varias memorias por seccion para mejorar retrieval sin volver a depender de parsing pesado.
- Hacer que el smoke pueda emitir un resumen estilo CI con salida compacta y codigo de fallo por tipo de regresion.
- Afinar baseline Markdown con tablas mas compactas y enlaces a reportes Markdown persistidos de `ask`.
