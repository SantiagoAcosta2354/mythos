# PHASE 10B NOTES

## Cambios realizados

- Agregado comando no mutante `inspect-adaptation`.
- Agregado comando explicito y reversible `consolidate-memory`.
- Agregado ledger separado `data/runtime/consolidation_ledger.jsonl`.
- Revert de adaptacion ampliado para restaurar `semantic_tags` cuando el ledger tiene metadata suficiente.
- Consolidacion reversible de candidatos de promocion/degradacion/conflicto.
- Summary de adaptacion ampliado con `last_consolidations`, candidatos y datos de revertibilidad por memoria.
- Conflicto persistente ahora puede afectar tono/sintesis si la memoria vigilada entra en la evidencia actual.
- `SupportEvaluation` agrega `phrase_grounding`.
- PRISM agrega senales de gobernanza:
  - `consolidation_readiness`
  - `reversible_governance_quality`
  - `conflict_response_discipline`
  - `phrase_grounding_quality`
- Fixtures PHASE 10B agregados para promocion explicita, conflicto persistente en tono y grounding por frase.
- Tests agregados para inspeccion CLI, consolidacion, revert, conflicto persistente y grounding granular.

## Comandos nuevos

Inspeccion no mutante:

```bash
python -m apps.cli.main inspect-adaptation --summary --candidates
python -m apps.cli.main inspect-adaptation --ledger --limit 20
python -m apps.cli.main inspect-adaptation --consolidation-ledger --run-id <run_id>
python -m apps.cli.main inspect-adaptation --memory-id <memory_id>
```

Consolidacion explicita:

```bash
python -m apps.cli.main consolidate-memory --dry-run
python -m apps.cli.main consolidate-memory --apply
python -m apps.cli.main consolidate-memory --revert <run_id>
python -m apps.cli.main consolidate-memory --last-run-revert
```

`consolidate-memory` hace dry-run por defecto si no se pasa `--apply`.

## Politica de consolidacion

La consolidacion es distinta de `adapt-memory`:

- `adapt-memory` ajusta scores desde feedback acumulado.
- `consolidate-memory` consume candidatos ya resumidos en `adaptation_summary.json`.

Reglas iniciales:

- promocion: pequeno aumento de `gravity_score` y `confidence`, tag `consolidated:promote`
- degradacion: pequena reduccion de `gravity_score` y `confidence`, tag `consolidated:degrade`
- conflicto persistente: pequena reduccion de `confidence`, tag `consolidated:conflict_watch`
- no elimina memorias
- escribe auditoria completa en `consolidation_ledger.jsonl`
- puede revertirse por run id

## Revert ampliado

Los nuevos eventos de adaptacion guardan:

- `gravity_score`
- `confidence`
- `semantic_tags`

El revert restaura esos tres campos cuando estan disponibles. Ledgers antiguos sin `semantic_tags` siguen siendo compatibles; en ese caso se restauran los scores y se evita romper la corrida.

## Conflicto en respuesta/tono

RIFT sigue aplicando una penalizacion conservadora por conflicto persistente.

PHASE 10B agrega propagacion efimera:

- RIFT expone `adaptation_influences`.
- El pipeline marca la memoria usada con `adaptation:conflict_watch` solo en memoria de proceso.
- LATTICE detecta esa marca si la memoria entra en la evidencia actual.
- AION puede terminar con `epistemic_policy=conflict_aware`.

Esto evita que un conflicto historico irrelevante ensucie todas las respuestas.

## Grounding por frase

`evaluate_support_snapshot` ahora calcula filas de `phrase_grounding` sobre frases/bloques centrales de la respuesta.

Cada fila registra:

- seccion
- frase
- score de primary
- score de support
- mejor score
- ganador (`primary` o `support`)

PRISM usa esta informacion para `phrase_grounding_quality` y para reforzar `primary_support_grounding`.

## Validaciones ejecutadas

- `python -m unittest discover`: OK, 73 tests ejecutados.
- `python -m apps.cli.main hardware`: OK.
- `python -m apps.cli.main benchmark`: OK, 44 casos, `average_wis` 0.7439.
- `python -m apps.cli.main adapt-memory --dry-run`: OK.

## Tradeoffs

- `average_wis` bajo levemente frente a PHASE 10A (`0.7448` -> `0.7439`) por fixtures mas duros y metricas nuevas.
- La consolidacion es intencionalmente prudente y no elimina memorias.
- La propagacion de conflicto al tono depende de que la memoria conflictiva sea recuperada en la consulta actual.
- `phrase_grounding` es mas granular que `section_grounding`, pero sigue siendo simbolico/textual.

## Preparado para PHASE 11A

PHASE 11A deberia:

- agregar vistas de inspeccion por memoria con contenido resumido
- crear revision humana opcional para consolidacion por lotes
- convertir pares conflictivos persistentes en contrato compartido formal
- agregar retention/cleanup para `consolidation_ledger.jsonl`
- profundizar grounding por frase con secciones LATTICE mas explicitas
