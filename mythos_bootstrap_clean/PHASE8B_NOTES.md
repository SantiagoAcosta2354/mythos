# PHASE 8B NOTES

## Cambios realizados

- Se creo `mythos_core/shared/evidence.py` para centralizar calibracion, clasificacion de evidencia y snapshots de soporte.
- Se ampliaron contratos compartidos:
  - `EvidenceSignal`: agrega `intent_alignment`, `semantic_match` y `rejection_reason`.
  - `EvidenceContext`: agrega `intent`, `domain_family`, `calibration` y `support_snapshot`.
  - `SupportSnapshot`: separa evidencia primaria, evidencia de apoyo y evidencia rechazada.
- RIFT usa calibracion por intencion/dominio para decidir evidencia `central`, `support`, `tangential` o `distractor`.
- LATTICE reutiliza el `EvidenceAssessment` del pipeline cuando esta disponible y emite `EvidenceContext` mas completo.
- AION recibe `EvidenceContext` y registra `policy_reason` con threshold aplicado, status, conflicto y sospecha out-of-base.
- PRISM agrega tres senales de disciplina bajo incertidumbre:
  - `unsupported_confidence`
  - `uncertainty_verbosity`
  - `tangential_contamination`
- Benchmark agrega ceilings para esas senales y las incluye en `metric_failures`.
- `ask --no-persist` ahora copia solo un snapshot minimo y limita RIFT a 64 items recientes.
- Debug persistido agrega cleanup por edad (`--debug-retain-days`) y tamano (`--debug-max-mb`).
- Se agregaron fixtures PHASE 8B para out-of-base por dominio, calibracion por intent, cautela cosmetica dificil, conflicto aparente vs real y comparacion desbalanceada.

## Calibracion por dominio/intencion

La calibracion es una politica estructurada liviana, no ML pesado. Ajusta:

- floors de cobertura central y soporte
- threshold out-of-base
- penalizacion tangencial/distractora
- share maximo tolerable de evidencia tangencial
- piso de confianza para policy epistemologica

Las familias actuales son `cryptography`, `systems`, `learning` y `general`.

## Contrato de evidencia

RIFT produce senales calibradas. LATTICE las convierte en contexto de evidencia para sintesis y contradiccion. AION consume el contexto para policy epistemologica. PRISM mide la salida con las mismas nociones: cautela, soporte, contaminacion tangencial y confianza no soportada.

Todavia queda duplicacion residual, pero PHASE 8B reduce la parte mas delicada: thresholds, roles y snapshot de soporte.

## Negativos nuevos

Se agregaron casos donde el sistema debe evitar aprobar cautela superficial:

- memoria que solo dice "be cautious" sin definir el concepto
- alias enganoso cercano a criptografia
- comparacion con soporte muy desigual
- conflicto aparente entre conceptos cercanos
- distractores lexicales atractivos

## Runtime y debug

`ask --no-persist` mantiene compatibilidad con el pipeline usando root temporal, pero copia menos:

- fixtures
- habitos
- patches si existen
- hasta 64 memorias RIFT recientes

Debug persistido sigue apagado por defecto. Cuando se activa, puede limpiar por cantidad, edad o tamano.

## Validaciones ejecutadas

- `python -m unittest discover`: OK, 51 tests ejecutados.
- `python -m apps.cli.main hardware`: OK.
- `python -m apps.cli.main benchmark`: OK, 31 casos, `average_wis` 0.7453.

## Tradeoffs

- El promedio queda casi estable frente a PHASE 8A, aunque se agregaron casos mas duros.
- `tangential_contamination` es util como alarma, pero todavia binaria.
- El limite de 64 memorias en snapshot no-persist reduce costo, pero podria bajar recall en roots muy grandes.
- La calibracion sigue siendo manual; es mantenible, pero necesitara mas fixtures si crecen dominios nuevos.

## Preparado para PHASE 9A

PHASE 9A puede empezar a construir memoria/adaptacion sobre contratos mas claros:

- usar `SupportSnapshot` para decidir que memorias reforzar o degradar
- usar `EvidenceCalibration` como politica versionable
- medir si la evidencia primaria realmente sostiene la respuesta
- separar contaminacion presente de contaminacion usada
- probar snapshots por query en vez de solo por recencia
