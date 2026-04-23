# PHASE 22B - MYTHOS

## Objetivo

Convertir la capa de estudio custom en una interfaz mas madura de usuario y validacion: documentacion versionada del schema, migraciones explicitas, seccionado liviano de archivos largos, baseline Markdown mas util y salida tipo CI para smoke validation.

## Cambios principales

- Se creo referencia de usuario estable en `docs/study_custom_schema.md`.
- Se formalizo migracion/versionado semantico para fixtures y manifests:
  - `1.0` se normaliza a `1.0.0`
  - `1.0.0` queda nativo
  - `1.1.0` queda preparado pero no soportado todavia
- `seed-study-fixture`, `validate-study-fixture` y `smoke-study-fixture` agregan `--section-aware`.
- `smoke-study-fixture` agrega `--ci-output` con resumen compacto:
  - `passed`
  - `primary_failure_code`
  - `failure_codes`
  - `baseline_status`
  - resumen minimo por query
- Se amplio soporte YAML liviano para manifests multi-source simples sin dependencias pesadas.
- Manifest/package -> fixture puede dividir archivos largos por seccion usando heuristicas ligeras:
  - headings para Markdown/texto
  - `def` / `class` para Python
  - keys/bloques para config
- Las memorias derivadas guardan metadata util:
  - `section_title`
  - `section_index`
  - `path_ref`
  - `snippet_preview`
  - `derived_from_manifest`
  - `section_aware`
- Baseline Markdown v2 mejora legibilidad con:
  - tablas compactas
  - resumen por query
  - disagreement ids clave
  - snippets clave
  - deltas mas claros
  - referencias a reportes persistidos
- Se definio taxonomia explicita de fallos:
  - `schema_invalid`
  - `manifest_invalid`
  - `migration_required`
  - `seed_failed`
  - `no_memories`
  - `no_snippets`
  - `no_disagreement`
  - `competition_missing`
  - `baseline_regression`
- `inspect-study` agrega vistas nuevas:
  - `--schema-migrations`
  - `--section-memories`
  - `--smoke-summary`
  - `--baseline-markdown-v2`
  - `--fixture-compatibility`
  - `--migration-warnings`
- `inspect-study --fixture-schema` ahora devuelve el contrato PHASE 22B.
- `curated_router_study_small` queda validado como ejemplo canonico desde:
  - fixture JSON
  - manifest JSON
  - manifest YAML
  - package-dir

## PRISM

Nuevas senales PHASE 22B:

- `schema_documentation_readiness`
- `explicit_schema_migration_quality`
- `yaml_manifest_operability`
- `section_aware_memory_build_quality`
- `derived_memory_metadata_quality`
- `baseline_markdown_readability`
- `smoke_ci_signal_quality`
- `validation_failure_taxonomy_quality`

## Fixtures y pruebas

Nuevos artefactos:

- `docs/study_custom_schema.md`
- `data/fixtures/curated_router_study_small_manifest.yaml`
- `data/fixtures/curated_router_study_small_manifest_invalid.yaml`
- `data/fixtures/study_bridge_router_small_future.json`
- nuevos casos PHASE 22B en `data/fixtures/seed_knowledge.json`
- `tests/test_phase22b_schema_sections_ci.py`

Cobertura nueva:

- consistencia entre documentacion y schema
- migracion explicita `1.0 -> 1.0.0`
- rechazo claro de version futura no soportada
- manifest YAML valido e invalido
- seccionado de README/docs/tests largos
- metadata de memorias derivadas
- baseline Markdown v2
- smoke output tipo CI y taxonomia de fallos
- compatibilidad canonica con `curated_router_study_small`

## Validaciones

- `python -m py_compile apps\cli\main.py mythos_core\runtime\study.py mythos_core\prism\evaluator.py mythos_core\prism\benchmark_runner.py mythos_core\shared\types.py tests\test_phase22b_schema_sections_ci.py`: OK.
- `python -m unittest tests.test_phase22b_schema_sections_ci`: OK, 6 tests.
- `python -m unittest tests.test_phase22a_manifest_smoke tests.test_phase22b_schema_sections_ci`: OK, 12 tests.
- `python -m unittest discover`: OK, 219 tests.
- `python -m apps.cli.main hardware`: OK, Python 3.11.9, 12 CPUs, 15788 MB RAM total.
- `python -m apps.cli.main benchmark`: OK, 89 benchmarks, `average_wis=0.7257`.
- `python -m apps.cli.main adapt-memory --dry-run`: OK, `planned=0`, `applied=0`.
- `python -m apps.cli.main consolidate-memory --dry-run`: OK, `planned=0`, `applied=0`.
- `python -m apps.cli.main study-intake --dry-run`: OK, 5 fuentes, 13 claims, 6 conflictos, policy `phase22b-1`.
- Bloque canonico de `curated_router_study_small`:
  - fixture JSON OK
  - manifest JSON con `--section-aware` OK, 17 memorias
  - manifest YAML con `--section-aware` OK, 11 memorias
  - package-dir con `--section-aware` OK, 17 memorias
  - YAML invalido rechazado explicitamente
  - future fixture `1.1.0` rechazado explicitamente
  - `validate-study-fixture` escribe baseline Markdown v2
  - `smoke-study-fixture --ci-output` devuelve resumen compacto usable
  - `inspect-study` expone migraciones, memorias derivadas, baseline v2 y compatibilidad

## Tradeoffs

- El schema y la migracion explicita evitan fallos silenciosos, pero suben la disciplina requerida para fixtures y manifests.
- YAML sigue siendo un subset util, no un parser completo.
- El seccionado mejora retrieval y trazabilidad, pero sigue siendo heuristico.
- El baseline Markdown v2 es bastante mas util para revision humana, aunque sigue siendo texto.
- El smoke tipo CI comunica bien por payload, pero aun no usa exit codes diferenciados por taxonomia.
- `average_wis` baja levemente frente a PHASE 22A (`0.7262 -> 0.7257`) por casos nuevos y reglas mas estrictas.

## Referencia de usuario

La referencia operativa estable queda en:

- `docs/study_custom_schema.md`

Incluye:

- fixture schema versionado
- manifest schema versionado
- compatibilidad y migraciones
- ejemplos minimos JSON y YAML
- taxonomia de fallos
- seccionado por headings/bloques
- flujo canónico con `curated_router_study_small`

## Pendiente para PHASE 23A

- Agregar migraciones reales para `1.1.0` cuando el schema cambie.
- Afinar YAML solo si aparecen manifests mas complejos.
- Hacer configurable el seccionado por fuente o patron.
- Emitir exit codes diferenciados para smoke/validate ademas del resumen JSON.
- Mejorar baseline Markdown v2 con diffs mas compactos y referencias cruzadas a reportes `ask`.
