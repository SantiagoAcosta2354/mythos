# PHASE 6D NOTES

## Cambios realizados

- Fixtures edge:
  - Agregados casos para sinonimia, singular/plural, guion/espacio, mezcla ingles/espanol, comparacion de conceptos cercanos y mecanismo con evidencia parcial.
  - Todos los casos viven en `data/fixtures/seed_knowledge.json`.

- Floors por caso:
  - Cada caso puede declarar `floor`.
  - PRISM reporta `case_id`, `category`, `wis`, `floor` y `passed`.
  - El resumen `regressions` separa regresion global, fallos por categoria y fallos por caso.

- Debug opcional:
  - `python -m apps.cli.main ask --text "..." --debug` incluye `debug.aion` y `debug.rift`.
  - El modo normal conserva la salida JSON previa sin bloque `debug`.
  - RIFT registra top matches con id, score y source ref.

- Politica runtime CLI:
  - `hardware` usa `read_hardware_profile` directo y no inicializa `MythosSession`.
  - `benchmark` usa un root liviano para cargar fixtures y ejecuta la sesion real en un directorio temporal.
  - `MYTHOS_ROOT` sigue funcionando.

- RIFT/query analysis:
  - Se agrego soporte para definiciones con `what are`.
  - Se agrego alias plural `block ciphers -> block cipher`.

## Fixtures nuevos

- `edge_synonym_asymmetric`
- `edge_plural_block_ciphers`
- `edge_hyphen_public_key`
- `edge_mixed_language_stream_cipher`
- `edge_close_comparison_block_stream`
- `edge_partial_mechanism_routing`

## Resultado PRISM

- Casos ejecutados: `11`.
- `average_wis`: `0.7298`.
- Categorias:
  - `definition`: `0.7181`, floor `0.64`, passed `true`.
  - `mechanism`: `0.769`, floor `0.64`, passed `true`.
  - `comparison`: `0.7311`, floor `0.68`, passed `true`.
- Regresion global: passed `true`.
- Fallos por categoria: `[]`.
- Fallos por caso: `[]`.

## Validaciones ejecutadas

- `python -m unittest discover`: OK, 31 tests.
- `python -m apps.cli.main hardware`: OK.
- `python -m apps.cli.main benchmark`: OK.

## Riesgos pendientes

- Los floors siguen siendo practicos, no calibrados estadisticamente.
- `ask --debug` es util pero todavia no hay debug equivalente para benchmark.
- Los eventos centrales siguen siendo en memoria; no hay export persistente bajo modo debug.
- Faltan fixtures para contradiccion, memoria ruidosa y evidencia insuficiente.

## Siguiente bloque recomendado

PHASE 6E deberia ampliar fixtures con contradicciones y ruido, agregar floors por metricas secundarias, exponer debug en benchmark y evaluar un modo no-persist/dry-run para `ask` e `ingest`.
