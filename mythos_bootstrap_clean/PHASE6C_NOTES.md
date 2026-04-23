# PHASE 6C NOTES

## Cambios realizados

- Fixtures:
  - Creado `data/fixtures/seed_knowledge.json`.
  - Los benchmarks usan conocimiento semilla versionado en vez de depender del runtime local.

- Recursos semanticos:
  - Creado `mythos_core/shared/semantic_resources.py`.
  - Movidos aliases de frases, aliases de tokens y familias HABIT a un recurso compartido.
  - `query_analysis` e `habit.detector` consumen ese recurso.

- Logging central:
  - `mythos_core/shared/logging.py` ahora tiene `record_event`, `recent_events` y `clear_events`.
  - Por defecto usa `NullHandler`, asi que la CLI mantiene salida JSON estable.
  - Si se define `MYTHOS_LOG_STDERR=1`, los eventos tambien pueden salir por stderr.
  - JSON/JSONL corrupto, AION, RIFT y HABIT registran eventos livianos.

- Benchmark/runtime:
  - `run_internal_benchmarks` carga fixtures desde `data/fixtures`.
  - El benchmark corre en una `MythosSession` temporal aislada.
  - `MYTHOS_ROOT` sigue funcionando; si el root temporal no tiene fixtures, PRISM usa los fixtures versionados del repo.

- PRISM por categorias:
  - Cada caso tiene `category`.
  - El resultado incluye resumen por categoria con `count`, `average_wis`, `floor` y `passed`.
  - `passed_regression_floor` exige que pase el floor global y los floors por categoria.

## Fixtures creados

- `definition_stream_cipher`
- `definition_continual_learning`
- `mechanism_routing_system`
- `comparison_symmetric_asymmetric`
- `explanation_aes`

## Resultado PRISM

- `average_wis`: `0.7358`.
- `definition`: `0.72`, floor `0.64`, passed `true`.
- `mechanism`: `0.79`, floor `0.64`, passed `true`.
- `comparison`: `0.7291`, floor `0.68`, passed `true`.
- `passed_regression_floor`: `true`.

## Decisiones tomadas

- No se agregaron dependencias nuevas.
- Los recursos semanticos quedaron como modulo Python estructurado, no JSON, porque todavia son pequenos y usados en runtime caliente.
- El benchmark se aislo por defecto para reducir suciedad de runtime.
- El logging central guarda eventos en memoria y no altera la salida CLI estable.

## Riesgos pendientes

- Los fixtures son utiles pero pequenos; faltan casos edge por idioma, sinonimos y contradicciones.
- Los floors por categoria son practicos, no estadisticos.
- Los eventos centrales viven en memoria; no hay persistencia ni export estructurado todavia.
- La inicializacion de CLI aun crea directorios runtime aunque benchmark no escriba memorias en el root normal.

## Siguiente bloque recomendado

PHASE 6D deberia agregar fixtures por categoria y por caso edge, umbrales individuales, modo debug para exponer trazas AION/RIFT, y una politica mas fina de comandos CLI que escriben runtime.
