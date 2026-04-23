# MYTHOS Study Custom Schema

Version: `phase22b`

This document is the stable user-facing reference for custom Study Mode fixtures and manifests.

## Supported Schema Versions

| Kind | Supported | Compatibility | Future Reserved |
| --- | --- | --- | --- |
| Fixture | `1.0.0` | `1.0` -> `1.0.0` | `1.1.0` |
| Manifest | `1.0.0` | `1.0` -> `1.0.0` | `1.1.0` |

Rules:

- `1.0` is accepted and normalized to `1.0.0`.
- Older PHASE 21B fixtures without `fixture_schema_version` are still accepted with an explicit compatibility warning.
- Future prepared versions such as `1.1.0` are rejected clearly until an explicit migration exists.
- Unsupported versions never fall back silently.

## Fixture Schema

Required top-level fields:

- `version`
- `project`
- `cycle_id`
- `queries`
- `memories`

Optional top-level fields:

- `domain`
- `fixture_schema_version`
- `compatibility_version`
- `migration_notes`

Required memory fields:

- `content`
- `source_ref`
- `source_kind`
- `source_subkind`
- `trust`

Optional memory fields:

- `gravity_score`
- `confidence`
- `metadata`
- `readme_role`
- `tags`

### Minimal Valid Fixture

```json
{
  "fixture_schema_version": "1.0.0",
  "compatibility_version": "custom-study-fixture",
  "version": "demo-v1",
  "project": "demo-project",
  "cycle_id": "cycle_demo_v1",
  "domain": "systems",
  "queries": [
    "Should ambiguous requests always use deep reasoning?"
  ],
  "memories": [
    {
      "content": "Docs say ambiguity should prefer deep reasoning.",
      "source_ref": "study:demo_docs:doc:docs:docs/routing.md#section=core-principle",
      "source_kind": "doc",
      "source_subkind": "docs",
      "trust": "high",
      "confidence": 0.88
    }
  ]
}
```

## Manifest Schema

Required top-level fields:

- `version`
- `project`
- `cycle_id`
- `queries`
- `sources`

Optional top-level fields:

- `domain`
- `manifest_schema_version`
- `fixture_schema_version`
- `package_path`
- `compatibility_version`
- `migration_notes`

Required source fields:

- `path`
- `source_kind`
- `source_subkind`
- `trust`

Optional source fields:

- `source_id`
- `source_ref`
- `readme_role`
- `gravity_score`
- `confidence`
- `metadata`
- `tags`

### Minimal Valid Manifest

```json
{
  "manifest_schema_version": "1.0.0",
  "fixture_schema_version": "1.0.0",
  "compatibility_version": "manifest-demo",
  "version": "demo-manifest-v1",
  "project": "demo-project",
  "cycle_id": "cycle_demo_manifest_v1",
  "domain": "systems",
  "package_path": "curated_router_study_small",
  "queries": [
    "Should ambiguous requests always use deep reasoning?"
  ],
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

### Minimal Valid YAML Manifest

```yaml
manifest_schema_version: 1.0.0
fixture_schema_version: 1.0.0
compatibility_version: yaml-demo
version: demo-manifest-yaml-v1
project: demo-project
cycle_id: cycle_demo_yaml_v1
domain: systems
package_path: curated_router_study_small
queries:
  - Should ambiguous requests always use deep reasoning?
sources:
  - path: docs/routing.md
    source_kind: doc
    source_subkind: docs
    trust: high
```

## Compatibility and Migration

Current explicit migration behavior:

- `1.0` -> `1.0.0`: compatible normalization
- `1.0.0` -> `1.0.0`: native
- `1.1.0`: reserved future version, rejected explicitly for now

Expected CLI behavior:

- Supported version: validate or seed normally.
- Compatible alias: accept and report normalization in `migration_summary`.
- Unsupported future version: fail with a clear error and no silent fallback.

## Section-Aware Memory Building

When `--section-aware` is used with `--manifest` or `--package-dir`, MYTHOS can split long sources into multiple derived memories.

Heuristics are intentionally lightweight:

- Markdown and text: split by headings and reasonable paragraph blocks
- Code: split by `def` / `class` blocks
- Config or structured text: split by top-level keys or sections

Derived memory metadata includes:

- `section_title`
- `section_index`
- `path_ref`
- `snippet_preview`
- `derived_from_manifest`

This keeps retrieval and auditability stronger without introducing heavy parsing dependencies.

## CLI Flows

### Seed from JSON fixture

```powershell
python -m apps.cli.main seed-study-fixture --fixture data/fixtures/study_bridge_router_small.json --apply
```

### Seed from manifest

```powershell
python -m apps.cli.main seed-study-fixture --manifest data/fixtures/curated_router_study_small_manifest.json --section-aware --apply
```

### Seed from package directory

```powershell
python -m apps.cli.main seed-study-fixture --package-dir data/fixtures/curated_router_study_small --section-aware --dry-run
```

### Validate and compare baseline

```powershell
python -m apps.cli.main validate-study-fixture --manifest data/fixtures/curated_router_study_small_manifest.json --section-aware --dry-run --markdown-report --compare-baseline
```

### Reproducible smoke with CI-style summary

```powershell
python -m apps.cli.main smoke-study-fixture --manifest data/fixtures/curated_router_study_small_manifest.json --section-aware --dry-run --markdown-report --compare-baseline --ci-output
```

## Failure Codes

| Code | Meaning |
| --- | --- |
| `schema_invalid` | Fixture schema version or required fixture fields are invalid |
| `manifest_invalid` | Manifest version, structure, or source rows are invalid |
| `migration_required` | A future prepared version needs explicit migration support |
| `seed_failed` | Seed/build failed before query execution |
| `no_memories` | No useful memories were produced or retrieved |
| `no_snippets` | Support snapshot snippets are empty |
| `no_disagreement` | Expected disagreement claims did not appear |
| `competition_missing` | Competition audit did not appear where conflict was expected |
| `baseline_regression` | Current run regressed versus stored baseline |

## Common Errors

- Missing top-level `queries` or `memories` / `sources`
- Missing memory fields such as `source_ref` or `trust`
- Unsupported `fixture_schema_version` or `manifest_schema_version`
- Invalid YAML indentation or malformed nested keys
- Manifest source file does not exist relative to `package_path`

## Canonical Example

`curated_router_study_small` is the canonical small-package example for Study Mode custom seeding.

Recommended validation path:

1. Seed from `data/fixtures/study_bridge_router_small.json`
2. Seed from `data/fixtures/curated_router_study_small_manifest.json`
3. Run `validate-study-fixture`
4. Run `smoke-study-fixture`
5. Inspect `--fixture-schema`, `--manifest-summary`, `--section-memories`, and `--smoke-summary`
