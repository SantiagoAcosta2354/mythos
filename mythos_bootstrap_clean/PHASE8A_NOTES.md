# PHASE 8A NOTES

## Cambios realizados

- Se agregaron tipos compartidos para evidencia en `mythos_core/shared/types.py`:
  - `EvidenceSignal`
  - `ContradictionInfo`
  - `EvidenceContext`
- RIFT usa `EvidenceSignal` para representar rol, score ajustado, cobertura de target, alineacion de intent, penalizacion tangencial y sospecha out-of-base.
- LATTICE genera un `EvidenceContext` desde `EvidenceAssessment` y usa senales de conflicto/out-of-base para responder con mas disciplina.
- AION incorpora `out_of_base_suspicion` al calculo de `epistemic_policy`.
- PRISM agrega `caution_groundedness` para evaluar si la cautela esta respaldada por notas de evidencia, conflicto o insuficiencia.
- Se ampliaron fixtures en `data/fixtures/seed_knowledge.json` con casos duros de out-of-base, alias enganoso, distractor cercano incorrecto y cautela cosmetica.
- `ask --no-persist` ahora usa snapshot selectivo de datos en root temporal, evitando copiar todo `data/`.
- `--debug-file` acepta retention con `--debug-retain` para conservar solo las corridas JSON mas recientes.
- Se agrego `tests/test_phase8a_contracts.py` para contratos de evidencia, out-of-base, contradiccion estructurada y limpieza de debug.

## Politica de out-of-base

RIFT calcula una sospecha out-of-base usando senales livianas:

- baja cobertura del target principal
- recuperacion dominada por evidencia tangencial o distractora
- coincidencia lexical superficial sin soporte semantico suficiente
- ausencia de matches fuertes

LATTICE y AION usan esa sospecha para pasar a tono o policy de evidencia insuficiente cuando corresponde.

## Calibracion de cautela

PRISM mantiene `epistemic_caution`, pero agrega `caution_groundedness` para evitar aprobar respuestas que solo suenan cautas. La cautela fundada debe estar conectada con evidencia parcial, insuficiente, conflicto o recuperacion debil.

## Runtime no-persist

`ask --no-persist` ya no copia todo `data/`; crea un root temporal con snapshot minimo:

- memorias RIFT existentes
- habitos existentes
- patches runtime si existen
- fixtures versionados

`ingest --dry-run` conserva el flujo temporal de ejecucion y evita persistir shards/memorias finales en el root real.

## Debug retention

La persistencia de debug sigue apagada por defecto. Cuando se usa `--debug-file`, se puede agregar `--debug-retain N` para mantener solo las ultimas `N` corridas JSON en el directorio objetivo.

## Validaciones ejecutadas

- `python -m unittest discover`: OK, 46 tests ejecutados.
- `python -m apps.cli.main hardware`: OK.
- `python -m apps.cli.main benchmark`: OK, 26 benchmarks, `average_wis` 0.745.

## Tradeoffs

- El `average_wis` bajo levemente frente a PHASE 7B (`0.7494` -> `0.745`) por fixtures mas estrictos y penalizacion de cautela cosmetica.
- La deteccion out-of-base es mas fuerte, pero todavia heuristica y susceptible a dominios con vocabulario cercano.
- `no-persist` reduce la huella, pero aun necesita root temporal para mantener compatibilidad del pipeline.

## Siguiente bloque recomendado

PHASE 8B deberia profundizar thresholds por dominio/intent, agregar negativos de cautela semantica mas dificiles, reducir duplicacion alrededor de `EvidenceContext` y anadir retention de debug por edad o tamano.
