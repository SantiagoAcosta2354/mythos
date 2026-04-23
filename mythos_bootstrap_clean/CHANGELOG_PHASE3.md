# MYTHOS Phase 3 v3

## Objetivo
Mover MYTHOS desde “recuperar memoria correcta” hacia “explicar mejor con la memoria correcta”.

## Cambios principales

### LATTICE v3
- Añadido `mythos_core/lattice/synthesis.py`.
- El ensamblaje ahora sintetiza evidencia primaria y secundaria.
- Las respuestas tipo definición ya no intentan solo repetir una oración; añaden:
  - definición principal
  - explicación breve
  - ejemplo cuando existe
- Las respuestas tipo mecanismo (`how/why`) ahora incluyen:
  - afirmación base
  - por qué importa
  - ejemplo
  - pasos explicativos
- Las respuestas comparativas ahora construyen una diferencia clave más explícita.

### Query analysis v3
- Mejor detección de consultas `how`, `why`, `improve`, `work`.
- Nueva señal `wants_reasoning` para disparar respuestas más desarrolladas.

### RIFT v3
- Recuperación con diversificación de evidencias para reducir duplicados casi idénticos.

### PRISM v3
- Pequeño bonus estructural cuando la respuesta desarrolla memoria con bloques explicativos útiles.

### Benchmarks
- Se añadieron casos para:
  - mechanism query
  - comparison query

### Tests
- Nuevas pruebas para:
  - síntesis en mechanism queries
  - comparison response con diferencia explícita
  - routing de mechanism queries
