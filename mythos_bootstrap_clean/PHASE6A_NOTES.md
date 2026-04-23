# PHASE 6A NOTES

## Cambios realizados

- Agregado `.gitignore` con reglas para Python, caches, virtualenvs y runtime local de MYTHOS.
- Agregada politica minima para `data/`: placeholders y fixtures intencionales se versionan; estado generado localmente se ignora.
- Removidos del tracking los artefactos generados ya existentes sin borrarlos del disco.
- Agregado `MYTHOS_ROOT` para ejecutar la CLI sobre un root temporal o aislado.
- Agregado helper `mythos_core/shared/json_io.py` para leer JSON/JSONL de forma tolerante.
- Endurecida la carga de replay, historial HABIT, HABIT registry, memoria RIFT, patches LATTICE y GLYPH storage ante JSON corrupto, payloads vacios o schemas invalidos.
- Agregados smoke tests CLI para `ingest`, `ask`, `benchmark`, `consolidate-habits` y `list-habits`.
- Agregados tests de guardrails de datos para JSON/JSONL corrupto.
- Documentado `unittest` como runner oficial en README.

## Decisiones tomadas

- No se introdujeron dependencias nuevas.
- No se redisenaron RIFT, AION, LATTICE ni HABIT; los cambios fueron de robustez y envoltura.
- Los skips de datos corruptos se registran en `last_load_errors` cuando el componente tiene estado propio.
- Los datos runtime existentes se conservaron en disco, pero dejaron de estar trackeados por git.
- El supuesto mojibake se verifico con lectura UTF-8; los archivos fuente no contenian las secuencias corruptas detectadas por la consola.

## Riesgos pendientes

- `data/fixtures` queda definido como politica, pero aun no hay fixtures formales migrados.
- Los skips de JSON corrupto no usan todavia un logger central.
- La CLI sigue escribiendo estado real si no se define `MYTHOS_ROOT`.
- Las pruebas CLI usan subprocess y pueden ser mas lentas que pruebas unitarias puras.

## Validaciones ejecutadas

- `python -m unittest discover`: OK, 23 tests ejecutados.
- `python -m apps.cli.main hardware`: OK.
- `python -m apps.cli.main benchmark`: OK, 5 benchmarks, `average_wis` 0.7082.

## Siguiente bloque recomendado

PHASE 6B deberia formalizar fixtures versionados, agregar logger estructurado para errores de carga, separar comandos CLI de efectos runtime por defecto y ampliar cobertura de PRISM con umbrales de regresion.
