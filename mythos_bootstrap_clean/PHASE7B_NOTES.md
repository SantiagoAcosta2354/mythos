# PHASE 7B NOTES

## Cambios realizados

- RIFT vNext:
  - Agregado rerank heuristico posterior a candidate retrieval.
  - Cada memoria recibe rol: `central`, `support`, `tangential` o `distractor`.
  - La evidencia tangencial/distractora se penaliza antes de diversificacion.
  - Debug RIFT expone `evidence_roles`, cobertura, target coverage, score crudo y score ajustado.

- Contradiction set:
  - `EvidenceAssessment` ahora expone `has_conflict`, `conflict_pairs` y `conflict_strength`.
  - Se detectan conflictos multi-item por polaridad opuesta sobre el mismo foco semantico.
  - LATTICE incluye el numero de pares conflictivos en la nota cauta cuando aplica.

- AION:
  - El pipeline actualiza `AIONOrchestrator.last_trace` con policy epistemologica posterior a retrieval.
  - Policies actuales: `confident`, `cautious`, `conflict_aware`, `insufficient_evidence`.

- LATTICE:
  - Usa el contradiction set ampliado para expresar conflicto de manera mas explicita.
  - Mantiene respuesta normal con evidencia fuerte, cauta con evidencia parcial, conflict-aware con contradiccion e insuficiente cuando no hay base fuerte.

- PRISM:
  - Agregada metrica `epistemic_caution`.
  - Benchmark reporta `caution_floor` y `metric_passed.epistemic_caution`.
  - `regressions.metric_failures` incluye fallos de cautela.

- Runtime/debug:
  - `ask --no-persist` usa root temporal y copia ligera de `data/` si existe.
  - `ingest --dry-run` usa root temporal para minimizar huella runtime.
  - `--debug-file` puede recibir un directorio o un patron con `{run_id}`.
  - El archivo debug persistido incluye `run_id`, timestamp y eventos.

## Fixtures añadidos

- `phase7b_multi_item_aes_conflict`
- `phase7b_tangential_attractive_cipher`
- `phase7b_out_of_base_zk`
- `phase7b_alias_definition_conflict`
- `phase7b_comparison_one_sided_support`
- `phase7b_mechanism_with_distractors`

## Resultado PRISM

- Casos ejecutados: `22`.
- `average_wis`: `0.7494`.
- `definition`: `0.7452`, passed.
- `mechanism`: `0.756`, passed.
- `comparison`: `0.7576`, passed.
- Fallos por caso: `[]`.
- Fallos por metrica secundaria: `[]`.

## Validaciones ejecutadas

- `python -m unittest discover`: OK, 42 tests.
- `python -m apps.cli.main hardware`: OK.
- `python -m apps.cli.main benchmark`: OK.

## Tradeoffs

- La cautela epistemica ya es medible, pero aun depende de marcadores textuales y puede sobrepremiar respuestas cautas pero poco informativas.
- El filtrado tangencial reduce ruido antes de LATTICE, pero puede bajar recall en queries vagas o fuera de dominio.
- `ask --no-persist` evita escribir en el root real, pero si existe `data/` copia el snapshot completo; eso es simple y seguro, no necesariamente optimo.

## Siguiente bloque recomendado

PHASE 8A deberia convertir centralidad/contradiccion en tipos compartidos mas formales, calibrar cautela con negativos mas duros, mejorar deteccion out-of-base y agregar retention/cleanup para archivos debug por corrida.
