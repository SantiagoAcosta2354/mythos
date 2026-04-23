# PHASE 7A NOTES

## Cambios realizados

- Robustez ante memoria dificil:
  - Agregados fixtures para contradiccion directa, memoria ruidosa, evidencia insuficiente, evidencia parcial y conflicto general/especifico.
  - LATTICE evalua evidencia como `strong`, `partial`, `conflict` o `insufficient`.
  - Las respuestas con evidencia debil o conflictiva incluyen una nota cauta y evitan sonar definitivas.

- Disciplina de confianza:
  - `assess_evidence` en `mythos_core/lattice/synthesis.py` detecta señales simples de conflicto, ruido y evidencia tangencial.
  - `pattern_assembler` usa esa evaluacion para modular la respuesta sin cambiar el estilo general de MYTHOS.

- PRISM:
  - Cada caso reporta `wis`, `retrieval_relevance`, `response_quality`, floors por metrica y `metric_passed`.
  - El resumen `regressions` distingue fallos globales, por categoria, por caso y por metrica secundaria.

- Debug:
  - `ask --debug` ahora incluye evidencia LATTICE ademas de AION/RIFT.
  - `benchmark --debug` agrega trazas por caso.
  - `--debug-file <path>` persiste eventos solo cuando se pide explicitamente.

- Runtime:
  - `ask --no-persist` evita replay, history, learning y updates de acceso RIFT.
  - `ingest --dry-run` calcula chunks/signatures sin escribir shards ni memorias.

## Fixtures añadidos

- `robust_contradiction_aes`
- `robust_noisy_stream_cipher`
- `robust_insufficient_homomorphic`
- `robust_partial_mechanism_cache`
- `robust_general_specific_conflict`

## Politica de evidencia

- `strong`: evidencia directa; respuesta normal.
- `partial`: evidencia util pero incompleta; respuesta marcada como parcial.
- `conflict`: memoria con señales contradictorias; respuesta sintetizada con advertencia de conflicto.
- `insufficient`: memoria ausente, debil o tangencial; respuesta provisional y contenida.

## Resultado PRISM

- Casos ejecutados: `16`.
- `average_wis`: `0.7333`.
- `definition`: `0.7322`, passed.
- `mechanism`: `0.7383`, passed.
- `comparison`: `0.7316`, passed.
- Fallos por caso: `[]`.
- Fallos por metrica secundaria: `[]`.

## Validaciones ejecutadas

- `python -m unittest discover`: OK, 37 tests.
- `python -m apps.cli.main hardware`: OK.
- `python -m apps.cli.main benchmark`: OK.

## Tradeoffs

- El tono cauto puede aumentar longitud y estructura, lo que mejora calidad formal aunque no siempre aumenta conocimiento real.
- RIFT todavia puede recuperar memoria tangencial en casos insuficientes; LATTICE compensa con cautela.
- `ingest --dry-run` no escribe memoria, pero aun construye una sesion para usar settings reales.

## Siguiente bloque recomendado

PHASE 7B deberia mejorar filtrado de tangencialidad en RIFT, agregar contradicciones multi-item, introducir metricas PRISM para cautela epistemica y refinar persistencia debug con archivos por corrida.
