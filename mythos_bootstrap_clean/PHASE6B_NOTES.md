# PHASE 6B NOTES

## Cambios realizados

- RIFT vNext:
  - Agregado matching semantico liviano con aliases, singular/plural y variantes con guion o espacios.
  - Mejorada la puntuacion por intencion para definiciones, comparaciones y mecanismos.
  - La diversificacion de resultados ahora entiende aliases de targets para cubrir mejor ambos lados de una comparacion.

- AION vNext:
  - Agregado `RouteDecision` con razon interna, manteniendo `choose_route` compatible.
  - `AIONOrchestrator` guarda `last_trace` con route, memory_mode, lattice_mode, should_learn, intent y razones.
  - La decision de plan queda mas explicita para definicion, comparacion, mecanismo y prompts simples.

- LATTICE vNext:
  - Agregado plan explicito de secciones para `definition`, `importance`, `example`, `steps` y `takeaway`.
  - Se eliminaron ramas implicitas y se mantuvo el estilo de respuesta actual.
  - Las respuestas de definicion, mecanismo y comparacion dependen mas claramente de intencion, evidencia y habito.

- HABIT vNext:
  - Las firmas se generalizan por intencion, forma de tarea y familia semantica.
  - Se redujo la dependencia de tokens accidentales.
  - El registro normaliza firmas para evitar duplicados equivalentes.

- PRISM:
  - El benchmark reporta baseline PHASE 6A, floor practico y resultado de no regresion.

## Decisiones tomadas

- No se agregaron dependencias nuevas.
- Las mejoras semanticas son heuristicas transparentes, no un encoder pesado.
- Se mantuvo compatibilidad con almacenamiento y CLI actuales.
- `MYTHOS_ROOT` sigue funcionando y los smoke tests CLI lo usan para aislar estado.
- El piso practico de no regresion quedo en `0.66` para evitar fallos por ruido menor, con baseline PHASE 6A documentado en `0.7082`.

## Resultado PRISM

- Baseline PHASE 6A: `average_wis=0.7082`.
- PHASE 6B: `average_wis=0.7296`.
- Floor practico: `0.66`.
- Resultado: paso no regresion (`passed_regression_floor=true`).

## Riesgos pendientes

- Los aliases semanticos estan en codigo; conviene extraerlos a configuracion o modulo dedicado.
- Las familias HABIT son utiles pero todavia pequenas.
- AION expone traza interna en memoria, no aun en reportes estructurados opcionales.
- LATTICE sigue usando templates fijos; ahora estan mas ordenados, pero aun no hay politica avanzada de tono o longitud.

## Siguiente bloque recomendado

PHASE 6C deberia convertir aliases/familias en recursos mantenibles, separar benchmarks por categoria, agregar fixtures versionados y crear logging central para skips de datos y trazas AION/RIFT.
