# PHASE 16A - Cycle Guardrails, Override Hygiene and Cycle-Aware Retrieval

## Objetivo

PHASE 16A sube la gobernanza de ciclos de MYTHOS hacia una capa mas operable:

- impedir cierres riesgosos sin una decision explicita;
- hacer visible el ciclo de vida de overrides temporales;
- registrar query history por proyecto/ciclo con operador;
- mejorar diffs humanos por claim/fuente;
- hacer que el estado del ciclo influya prudentemente en retrieval y respuesta.

## Cambios principales

### Guardrails de cierre

`study-cycle --close` ahora evalua guardrails antes de cerrar:

- reviews pendientes;
- riesgo alto acumulado;
- conflictos activos sobre el umbral de policy;
- ausencia de razon cuando la policy la exige.

Cuando un guardrail bloquea, el cierre no ocurre. Si el operador necesita continuar, debe usar:

```powershell
python -m apps.cli.main study-cycle --cycle-id <cycle> --close --reason "<reason>" --bypass-guardrails --guardrail-reason "<why>" --apply
```

El bloqueo o bypass queda auditado en `data/runtime/study_cycle_guardrails.jsonl` y como evento de ciclo.

### Lifecycle de overrides

Los overrides temporales de budget ahora exponen:

- `active`
- `expired`
- `cleaned`

El cleanup es explicito:

```powershell
python -m apps.cli.main study-cycle --cycle-id <cycle> --cleanup-overrides --reason "<reason>" --reviewer "<operator>" --apply
```

El ledger sigue append-only: limpiar un override no borra la fila original, agrega una fila `cleaned` que apunta al override expirado.

### Query history por proyecto/ciclo

`study-impact` acepta `--recorded-by` y registra query history enriquecida solo si se usa `--record-query --apply`.

Campos relevantes:

- query text;
- action/action_type;
- project;
- cycle_id;
- timestamp;
- recorded_by;
- filtros;
- risk_preview.

### Diffs humanos claim/source

`compare_cycles` agrega una seccion humana:

- fuentes agregadas/removidas;
- claims agregados/removidos;
- decisiones cambiadas;
- comentarios lado a lado;
- memorias ingeridas/tombstoned/restored.

Esto aparece tanto en el JSON (`human_diff`) como en el reporte Markdown.

### Retrieval y respuesta con contexto de ciclo

RIFT ahora lee eventos de ciclo y aplica ajustes pequenos:

- ciclo `closed`: pequeno hint positivo de confianza de gobernanza;
- ciclo `reviewed`: hint positivo menor;
- ciclo con pendientes o riesgo alto: penalizacion prudente.

El pipeline propaga tags efimeros a las memorias recuperadas:

- `study:cycle_state:<state>`
- `study:cycle_risk:<risk>`
- `study:cycle_pending_review`
- `study:cycle_override_active`

LATTICE usa esas senales solo cuando la evidencia actual proviene de memorias de estudio recuperadas. Si hay pending/high-risk, baja el tono a parcial/conflict-aware.

## CLI nueva o extendida

```powershell
python -m apps.cli.main study-cycle --cycle-id cycle_cli_16a --close --dry-run
python -m apps.cli.main study-cycle --cycle-id cycle_cli_16a --close --reason "accepted risk" --bypass-guardrails --guardrail-reason "manual review" --apply
python -m apps.cli.main study-cycle --cycle-id cycle_cli_16a --cleanup-overrides --dry-run
python -m apps.cli.main study-impact --before-after --recorded-by cli --dry-run --project local-router --cycle-id cycle_cli_16a --query "ambiguous requests deep reasoning"
python -m apps.cli.main inspect-study --cycle-summary --guardrails --override-lifecycle --query-history --before-after --cycle-governance --cycle-id cycle_cli_16a
python -m apps.cli.main inspect-study --cycle-diff --cycle-id-a old_cycle --cycle-id-b new_cycle
```

## PRISM

Nuevas senales:

- `cycle_closure_guardrail_quality`
- `override_lifecycle_hygiene`
- `project_query_history_quality`
- `claim_source_diff_human_quality`
- `cycle_aware_retrieval_discipline`
- `cycle_governance_response_alignment`

Se agregaron dos fixtures benchmark PHASE 16A:

- `phase16a_cycle_guardrails`
- `phase16a_cycle_aware_response`

## Tests

Archivo nuevo:

- `tests/test_phase16a_cycle_guardrails.py`

Cobertura agregada:

- cierre bloqueado por guardrails;
- bypass auditado;
- override expirado y cleanup;
- query history enriquecida por operador/ciclo/proyecto;
- diff humano claim/source;
- retrieval cycle-aware;
- metricas PRISM PHASE 16A.

## Validaciones

- `python -m unittest tests.test_phase16a_cycle_guardrails`: OK, 6 tests ejecutados.
- `python -m unittest discover`: OK, 140 tests ejecutados.
- `python -m apps.cli.main hardware`: OK.
- `python -m apps.cli.main benchmark`: OK, 65 benchmarks, `average_wis=0.7361`.
- `python -m apps.cli.main adapt-memory --dry-run`: OK.
- `python -m apps.cli.main consolidate-memory --dry-run`: OK.
- `python -m apps.cli.main study-intake --dry-run`: OK.
- Dry-runs nuevos de guardrail, cleanup, before/after, inspect extendido, report y cycle diff: OK.

## Tradeoffs

- Los guardrails son estrictos cuando falta razon o hay riesgo, pero no impiden el bypass humano auditado.
- El cleanup append-only hace crecer el ledger a cambio de trazabilidad completa.
- La influencia de ciclo en retrieval es deliberadamente pequena para no sobreajustar ranking.
- La query history no se registra por defecto para evitar telemetria silenciosa.
- Los diffs humanos son texto/Markdown estable; aun no hay UI ni revision interactiva.

## Pendiente para PHASE 16B

- Configurar cierres que exijan bypass cuando haya pendientes reales o conflictos activos.
- Agregar cleanup programable de overrides vencidos con preview de impacto.
- Crear conjuntos canonicos de queries por proyecto para auditorias repetibles.
- Mejorar diffs lado a lado por claim/fuente con filtros por reviewer/prioridad.
- Conectar ciclos `archived` y ciclos cerrados con politicas de respuesta mas finas.
- Generar archivos de decision desde reportes Markdown para cerrar el loop de revision humana.
