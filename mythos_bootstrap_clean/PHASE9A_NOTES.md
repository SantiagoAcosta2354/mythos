# PHASE 9A NOTES

## Cambios realizados

- Se creo `data/fixtures/evidence_calibration.json` como politica versionable de calibracion.
- `mythos_core/shared/evidence.py` carga esa politica y mantiene fallback Python.
- Se agregaron contratos:
  - `SupportEvaluation`
  - `AdaptationSignal`
- Se agrego `mythos_core/runtime/adaptation.py` con primitivas:
  - `reinforce_memory`
  - `degrade_memory`
  - `flag_conflict`
  - `mark_out_of_base`
- `MythosSession` inicializa `AdaptationLog`.
- El pipeline registra feedback en `data/runtime/adaptation_feedback.jsonl` cuando `persist=True`.
- El replay incluye `evidence_context`, `support_evaluation` y `adaptation_signals`.
- PRISM reporta:
  - `support_snapshot_quality`
  - `primary_evidence_quality`
  - `used_tangential_contamination`
  - `adaptation_recommendations`
- `ask --no-persist` usa snapshot por query y limita memorias RIFT copiadas a 32 items.
- Se agregaron fixtures PHASE 9A para primaria correcta, primaria enganosa, conflicto y out-of-base.
- Se agregaron tests de feedback/adaptacion, snapshot por query, politicas versionables y contaminacion tangencial usada vs presente.

## Politica de feedback

PHASE 9A no entrena un modelo. Registra aprendizaje simbolico-estructural:

- memoria primaria usada
- memoria de apoyo usada
- evidencia rechazada
- conflicto entre memorias
- sospecha out-of-base
- contaminacion tangencial presente o usada

Las recomendaciones se guardan como señales auditables para futuras fases.

## Evaluacion primary/support

`SupportSnapshot` se evalua con `evaluate_support_snapshot`.

Estados actuales:

- `primary_correct`
- `primary_weak`
- `primary_misleading`
- `support_helpful`
- `support_unused_or_noise`

La evaluacion usa senales de evidencia y overlap liviano con la respuesta final.

## Tangencial presente vs usada

PRISM separa:

- `tangential_contamination`: habia memoria tangencial/distractora en retrieval o contexto.
- `used_tangential_contamination`: la respuesta parece apoyarse en esa evidencia.

Por defecto se reporta sin convertirlo en fallo global estricto; los fixtures futuros pueden fijar ceilings mas duros por caso.

## Runtime usado

El feedback persistente vive en:

- `data/runtime/adaptation_feedback.jsonl`

Cada fila incluye:

- query
- contexto de evidencia
- evaluacion de soporte
- reporte PRISM
- señales de adaptacion

## Snapshot no-persist

`ask --no-persist` prioriza memorias relevantes para la query usando term overlap liviano y completa con memorias recientes hasta 32 items. Sigue copiando fixtures, habitos y patches cuando existen.

## Validaciones ejecutadas

- `python -m unittest discover`: OK, 57 tests ejecutados.
- `python -m apps.cli.main hardware`: OK.
- `python -m apps.cli.main benchmark`: OK, 35 casos, `average_wis` 0.7454.

## Tradeoffs

- La adaptacion es deliberadamente conservadora: registra recomendaciones, pero no muta pesos de memoria de forma agresiva.
- `primary_evidence_quality` todavia depende de heuristicas de overlap; puede confundir soporte semantico con coincidencia textual.
- El snapshot por query es mas barato que copiar memoria reciente masiva, pero puede fallar si el vocabulario de query y memoria no coincide.
- `used_tangential_contamination` es util como alarma, pero aun necesita mejor atribucion por seccion de respuesta.

## Preparado para PHASE 9B

PHASE 9B deberia usar el feedback acumulado para ajustes conservadores y reversibles:

- reforzar memorias confiables
- degradar distractores repetidos
- marcar conflictos persistentes
- compactar feedback antiguo
- consolidar memorias apoyadas por multiples respuestas exitosas
