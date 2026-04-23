# MYTHOS Phase 4 v4

## Objetivo
Corregir el nuevo cuello de botella detectado en Phase 3: la síntesis ya explicaba mejor, pero todavía podía usar evidencia tangencial en secciones como `Por qué importa`.

## Cambios principales

### 1. Sectioned Evidence
- Nueva selección de evidencia por rol en `mythos_core/lattice/synthesis.py`
- Roles implementados:
  - `definition`
  - `support`
  - `importance`
  - `example`
- Cada sección de la respuesta busca evidencia distinta en vez de reciclar la misma memoria.

### 2. Relevance Lock
- Penalización de memorias fuera de foco para preguntas definicionales y de mecanismo.
- `Por qué importa` exige mayor coincidencia con el concepto objetivo.
- Reducción de mezcla tangencial en respuestas tipo `how/why`.

### 3. Retrieval Diversification v2
- `Retriever` ahora intenta cubrir mejor los conceptos objetivo, especialmente en comparaciones.
- Menos duplicados textuales y mejor cobertura de ambos conceptos cuando la consulta es comparativa.

### 4. PRISM Section Guardrails
- `PRISM` ahora puntúa estructura y relevancia por sección.
- Nueva señal de issue: `importance_section_low_relevance`

## Archivos más importantes
- `mythos_core/shared/query_analysis.py`
- `mythos_core/lattice/synthesis.py`
- `mythos_core/lattice/pattern_assembler.py`
- `mythos_core/rift/retrieval.py`
- `mythos_core/prism/evaluator.py`

## Resultado esperado
- Mejor disciplina de relevancia en `Por qué importa`
- Comparaciones más limpias
- Menos ruido lateral en síntesis
