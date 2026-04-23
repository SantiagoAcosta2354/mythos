# PLAN PHASE 6 - MYTHOS

## Auditoria breve

MYTHOS esta organizado como un paquete Python local-first con nucleo en `mythos_core`, aplicaciones en `apps`, scripts operativos en `scripts`, documentacion en `docs`, datos persistidos en `data` y pruebas unitarias en `tests`.

Modulos principales detectados:

- `mythos_core/runtime`: sesion, pipeline de ingesta, inferencia, consolidacion y benchmarks.
- `mythos_core/shared`: tipos, configuracion, analisis de queries, ids, eventos y utilidades.
- `mythos_core/aion`: orquestacion, senales, ruteo y presupuesto.
- `mythos_core/lattice`: ensamblado de respuestas, resonancia, unidades, microcircuitos y sintesis.
- `mythos_core/rift`: memoria persistente, retrieval, indice semantico, indice episodico y ranking por gravedad.
- `mythos_core/habit`: deteccion, compilacion, validacion y ejecucion/registro de habitos.
- `mythos_core/glyph`: chunking semantico, compresion y almacenamiento de shards.
- `mythos_core/echo`: replay, learner, update policy y planificacion de parches.
- `mythos_core/prism`: evaluacion, benchmarks, consistencia y modelo de costo.
- `mythos_core/atlas`: perfil de hardware, placement, cache y cuantizacion.

## Archivos clave por sistema

RIFT:

- `mythos_core/rift/memory_store.py`
- `mythos_core/rift/retrieval.py`
- `mythos_core/rift/semantic_index.py`
- `mythos_core/rift/episodic_index.py`
- `mythos_core/rift/gravity_ranker.py`
- `tests/test_rift.py`

AION:

- `mythos_core/aion/orchestrator.py`
- `mythos_core/aion/signals.py`
- `mythos_core/aion/task_router.py`
- `mythos_core/aion/budget_policy.py`
- `tests/test_aion.py`

LATTICE:

- `mythos_core/lattice/engine.py`
- `mythos_core/lattice/pattern_assembler.py`
- `mythos_core/lattice/synthesis.py`
- `mythos_core/lattice/resonance.py`
- `mythos_core/lattice/microcircuits.py`
- `mythos_core/lattice/units.py`
- `tests/test_pipeline.py`
- `tests/test_phase4.py`
- `tests/test_phase5.py`

HABIT:

- `mythos_core/habit/detector.py`
- `mythos_core/habit/compiler.py`
- `mythos_core/habit/validator.py`
- `mythos_core/habit/executor.py`
- `tests/test_habit.py`
- `tests/test_phase5.py`

## Problemas actuales detectados

- Hay mojibake visible en `README.md`, tests y codigo fuente (`Î©`, `quÃ©`, `pÃºblica`, `hÃ¡bito`, etc.). Esto no siempre rompe pruebas porque las expectativas tambien contienen mojibake, pero degrada documentacion, UX y confiabilidad de texto en espanol.
- El repo incluye artefactos generados `__pycache__` y datos runtime bajo `data/`. Esto puede mezclar fixtures, estado local y resultados de ejecuciones reales.
- La suite de pruebas se apoya bastante en strings exactos de respuesta. Eso protege regresiones, pero tambien puede volver fragiles los cambios de redaccion en LATTICE.
- RIFT usa heuristicas de keywords, overlap y phrase matching. Es apropiado para bootstrap, pero limita sinonimos, idioma mixto y casos de recuperacion semantica mas amplia.
- LATTICE ensambla respuestas con plantillas heuristicas. Algunas ramas tienen comportamiento forzado, por ejemplo ejemplo siempre incluido en mecanismo por una condicion siempre verdadera.
- AION mezcla senales de intencion, presupuesto y overrides de perfil en el orquestador. La logica esta clara, pero podria crecer dificil de razonar sin trazas o tests parametrizados por ruta.
- HABIT consolida patrones desde historial local y registra habitos validados, pero faltan mas guardrails contra patrones demasiado especificos, datos corruptos o historial con lineas invalidas.
- Falta evidencia de validaciones de estilo/calidad, limpieza de artefactos generados y cobertura explicita para CLI/scripts.

## Mejoras por prioridad

Alta:

- Corregir codificacion/mojibake en documentacion, codigo y tests, preservando expectativas funcionales.
- Definir politica de datos versionados: separar fixtures de estado runtime y excluir `__pycache__`.
- Agregar validaciones para archivos JSON/JSONL en `data`, especialmente memoria RIFT, historial, replay y habitos.
- Cubrir rutas principales de CLI (`ask`, `ingest`, `benchmark`, `consolidate-habits`, `list-habits`) con pruebas ligeras o smoke tests.

Media:

- Refactorizar condiciones de LATTICE para que `example`, `steps` y `takeaway` dependan de intent/habit de forma explicita.
- Agregar pruebas parametrizadas de AION para route, memory_mode, lattice_mode y should_learn por intent/presupuesto.
- Mejorar RIFT con normalizacion mas robusta y pruebas de sinonimos, bilingue y comparaciones con mas de dos memorias.
- Endurecer HABIT ante JSONL corrupto, historiales vacios y deduplicacion de firmas cercanas.

Baja:

- Agregar documentacion corta de contratos internos entre AION, RIFT, LATTICE y HABIT.
- Incorporar metricas de PRISM en reportes de benchmark con umbrales claros de regresion.
- Revisar scripts operativos para mensajes de error consistentes y ejecucion idempotente.

## Validaciones a correr

- `python -m pytest`
- `python -m unittest discover`
- `python -m apps.cli.main hardware`
- `python -m apps.cli.main benchmark`
- Smoke opcional posterior: ingesta y pregunta con `python -m apps.cli.main ingest --text "..."; python -m apps.cli.main ask --text "..."`

## Estado de validacion

- `python -m pytest`: fallo por dependencia ausente (`No module named pytest`) al ejecutarlo con Python 3.11.9.
- `python -m unittest discover`: OK, 15 tests ejecutados en 1.369s.
- `python -m apps.cli.main hardware`: OK, reporto perfil local de hardware.
- `python -m apps.cli.main benchmark`: OK, 5 benchmarks ejecutados, `average_wis` 0.707.

## PHASE 6A ejecutada

Cambios aplicados:

- Se agrego `.gitignore` para caches Python, entornos virtuales, caches de herramientas y datos runtime de MYTHOS.
- Se definio politica de `data/`: versionar placeholders `.gitkeep` y fixtures intencionales; ignorar memoria, replay, patches, shards, habitos, benchmarks y raw inputs generados localmente.
- Se quitaron del tracking los artefactos generados ya detectados (`__pycache__`, `*.pyc`, memorias RIFT, shards GLYPH, replay, runtime y habitos generados) sin borrarlos del disco.
- Se agrego `MYTHOS_ROOT` para ejecutar la CLI contra un root temporal en pruebas y smoke runs.
- Se agrego lectura robusta de JSON/JSONL para replay, historial de habitos, registro de habitos, memoria RIFT, patches runtime y manifests/payloads GLYPH.
- Se agregaron smoke tests CLI para `ingest`, `ask`, `benchmark`, `consolidate-habits` y `list-habits`.
- Se agregaron tests de guardrails para JSON/JSONL corrupto o vacio.
- Se verifico con lectura UTF-8 que el supuesto mojibake visible era principalmente salida de consola; los textos fuente usan Unicode valido. README documenta ahora runner oficial y politica de datos.

Validaciones PHASE 6A:

- `python -m unittest discover`: OK, 23 tests ejecutados en 2.918s.
- `python -m apps.cli.main hardware`: OK, Python 3.11.9, perfil local reportado.
- `python -m apps.cli.main benchmark`: OK, 5 benchmarks ejecutados, `average_wis` 0.7082.

## PHASE 6B ejecutada

Cambios aplicados:

- RIFT mejora matching semantico liviano con aliases, plural/singular, variantes con guion/espacio y equivalencias basicas ingles/espanol.
- RIFT prioriza mejor definiciones, comparaciones y mecanismos usando intent de query, cobertura de targets y senales de rol.
- AION conserva `choose_route` compatible y agrega `RouteDecision` con razon interna; `AIONOrchestrator.last_trace` resume route, memory_mode, lattice_mode, should_learn, intent y razones.
- AION hace explicitos los overrides por intent, especialmente comparacion, definicion y mecanismo.
- LATTICE centraliza un plan de secciones para `definition`, `importance`, `example`, `steps` y `takeaway` segun intent, evidencia y habito.
- HABIT generaliza firmas por forma de tarea y familia semantica en vez de depender de tokens accidentales.
- HABIT evita duplicar habitos con firmas equivalentes normalizadas.

- PRISM benchmark ahora reporta baseline PHASE 6A, floor practico y si paso el piso de no regresion.
- Se agregaron tests de retrieval, ruteo AION, generalizacion HABIT y benchmark floor.

Validaciones PHASE 6B:

- `python -m unittest discover`: OK, 27 tests ejecutados en 2.870s.
- `python -m apps.cli.main hardware`: OK, Python 3.11.9, perfil local reportado.
- `python -m apps.cli.main benchmark`: OK, 5 benchmarks ejecutados, `average_wis` 0.7296 frente a baseline PHASE 6A 0.7082; `passed_regression_floor=true`.

Pendiente para PHASE 6C:

- Formalizar fixtures versionados bajo `data/fixtures`.
- Agregar logging central para skips/errores de datos.
- Separar mejor benchmark CLI de estado runtime por defecto.
- Convertir aliases y familias semanticas en configuracion o modulo dedicado.
- Ampliar PRISM con benchmarks por categoria y umbrales por caso.

## PHASE 6C ejecutada

Cambios aplicados:

- Se creo `data/fixtures/seed_knowledge.json` con conocimiento semilla estable para benchmarks y pruebas.
- PRISM ahora carga casos desde fixtures versionados y reporta categorias (`definition`, `comparison`, `mechanism`).
- `benchmark` ejecuta la ingesta y las preguntas en una sesion temporal aislada para no escribir memorias/shards en el root normal.
- Se extrajeron aliases semanticos, aliases de tokens y familias HABIT a `mythos_core/shared/semantic_resources.py`.
- `query_analysis`, RIFT y HABIT usan los recursos semanticos compartidos.
- Se amplio `mythos_core/shared/logging.py` con eventos internos livianos (`record_event`, `recent_events`, `clear_events`) sin ensuciar la salida CLI por defecto.
- JSON/JSONL corrupto, trazas AION, retrieval RIFT y skips HABIT registran eventos centrales.
- Se agregaron tests para recursos semanticos, logging central y benchmark aislado.

Validaciones PHASE 6C:

- `python -m unittest discover`: OK, 30 tests ejecutados en 4.205s.
- `python -m apps.cli.main hardware`: OK, Python 3.11.9, perfil local reportado.
- `python -m apps.cli.main benchmark`: OK, 5 benchmarks ejecutados, `average_wis` 0.7358.
- Categorias PRISM: `definition=0.72`, `mechanism=0.79`, `comparison=0.7291`; todas pasaron sus floors.

Interpretacion de regresion parcial:

- `average_wis` puede subir aunque una categoria baje; por eso PHASE 6C reporta floors por categoria.
- Una fase futura debe investigar cualquier categoria con `passed=false`, aunque `passed_regression_floor` global sea bueno.

Pendiente para PHASE 6D:

- Mover mas conocimiento semilla y casos edge a fixtures por categoria.
- Agregar umbrales por caso individual, no solo por categoria.
- Exponer trazas AION/RIFT opcionalmente en reportes de debug sin cambiar la CLI estable.
- Convertir recursos semanticos a JSON editable si crecen mucho.
- Crear limpieza o modo dry-run para comandos CLI que escriben runtime.

## PHASE 6D ejecutada

Cambios aplicados:

- Se ampliaron fixtures versionados en `data/fixtures/seed_knowledge.json` con casos edge para sinonimia, singular/plural, aliases guion/espacio, mezcla ingles/espanol, comparacion de conceptos cercanos y mecanismo con evidencia parcial.
- Cada fixture de benchmark puede declarar `floor`; PRISM reporta `case_id`, `category`, `wis`, `floor` y `passed` por caso.
- PRISM distingue regresion global, regresion por categoria y regresion por caso en el bloque `regressions`.
- Se agrego `ask --debug` en CLI para incluir trazas estructuradas de AION y RIFT sin cambiar la salida normal.
- RIFT registra top matches con ids, scores y source refs en eventos internos.
- `hardware` ya no inicializa `MythosSession`, por lo que no crea arbol runtime para un comando informativo.
- `benchmark` en CLI usa un root liviano y sigue ejecutando la sesion real en temporal, evitando ensuciar el runtime normal.
- Se agrego soporte de definicion para preguntas `what are ...` y alias plural `block ciphers`.
- Se ampliaron smoke tests CLI para debug, floors por caso y disciplina runtime.

Validaciones PHASE 6D:

- `python -m unittest discover`: OK, 31 tests ejecutados en 3.985s.
- `python -m apps.cli.main hardware`: OK, Python 3.11.9, perfil local reportado.
- `python -m apps.cli.main benchmark`: OK, 11 benchmarks ejecutados, `average_wis` 0.7298.
- Regresiones: global passed, categorias passed, casos passed; `case_failures=[]`.

Pendiente para PHASE 6E:

- Agregar fixtures de contradiccion, memoria ruidosa y evidencia insuficiente.
- Exponer debug para `benchmark` o reportes PRISM en modo opcional.
- Agregar umbrales por metrica secundaria (`retrieval_relevance`, `response_quality`) ademas de WIS.
- Persistir eventos de debug a archivo solo bajo modo explicito.
- Revisar comandos `ask`/`ingest` para opciones dry-run o no-persist cuando sea util.

## PHASE 7A ejecutada

Cambios aplicados:

- Se ampliaron fixtures robustos en `data/fixtures/seed_knowledge.json` para contradiccion directa, memoria ruidosa, evidencia insuficiente, evidencia parcial util y conflicto entre definicion general y ejemplo especifico.
- LATTICE incorpora evaluacion liviana de evidencia: `strong`, `partial`, `conflict` e `insufficient`.
- Las respuestas ahora agregan nota cauta cuando la evidencia es parcial, conflictiva o insuficiente.
- RIFT mantiene top matches en debug y evita actualizar accesos cuando `ask --no-persist` se usa.
- PRISM reporta floors secundarios por caso para `retrieval_relevance` y `response_quality`, ademas de WIS.
- PRISM reporta fallos globales, por categoria, por caso y por metrica secundaria.
- CLI agrega `ask --no-persist`, `ingest --dry-run`, `benchmark --debug`, `ingest --debug` y `--debug-file` explicito para persistir eventos.
- El benchmark puede incluir trazas AION/RIFT/evidencia por caso en modo debug sin cambiar la salida normal.
- Se agregaron tests para contradiccion, ruido, no-persist, dry-run, benchmark debug, persistencia debug y metricas secundarias.

Validaciones PHASE 7A:

- `python -m unittest discover`: OK, 37 tests ejecutados en 6.272s.
- `python -m apps.cli.main hardware`: OK, Python 3.11.9, perfil local reportado.
- `python -m apps.cli.main benchmark`: OK, 16 benchmarks ejecutados, `average_wis` 0.7333.
- Categorias PRISM: `definition=0.7322`, `mechanism=0.7383`, `comparison=0.7316`; todas pasaron sus floors.
- Regresiones: global passed, categorias passed, casos passed, metricas secundarias passed.

Tradeoffs PHASE 7A:

- Las respuestas cautas pueden ser mas largas y recibir mejor `response_quality` por estructura, aunque no necesariamente representen mas conocimiento.
- Algunos casos insuficientes aun recuperan memoria tangencial con puntaje no trivial; el tono cauto mitiga, pero RIFT todavia puede mejorar el filtrado.
- `ingest --dry-run` crea la sesion para calcular chunking con la misma configuracion, pero no escribe shards ni memorias finales.

Pendiente para PHASE 7B:

- Mejorar filtrado de evidencia tangencial antes de LATTICE, no solo ajustar tono.
- Agregar contradiccion multi-item, no solo contradiccion dentro del mismo chunk.
- Persistir trazas debug con rotacion o nombres por ejecucion.
- Agregar metricas PRISM especificas para cautela epistemica.
- Explorar `ask --no-persist` con root temporal para reducir tambien creacion de directorios runtime.

## PHASE 7B ejecutada

Cambios aplicados:

- RIFT agrega rerank heuristico con roles de evidencia: `central`, `support`, `tangential` y `distractor`.
- RIFT penaliza evidencia tangencial/distractora antes de diversificar y expone `evidence_roles` en debug.
- LATTICE amplia `EvidenceAssessment` con `has_conflict`, `conflict_pairs` y `conflict_strength`.
- Se detectan contradicciones multi-item por polaridad opuesta sobre el mismo foco, no solo contradicciones dentro de un chunk.
- AION agrega policy epistemologica posterior a retrieval/evidencia: `confident`, `cautious`, `conflict_aware`, `insufficient_evidence`.
- Pipeline actualiza la traza AION con `epistemic_policy`, `evidence_status` y `conflict_strength`.
- PRISM agrega metrica `epistemic_caution` y floors por caso para cautela.
- Benchmark incluye casos nuevos para contradiccion multi-item, distractor tangencial atractivo, termino fuera de base, conflicto alias/definicion, comparacion con soporte asimetrico y mecanismo con distractores.
- `ask --no-persist` usa un root temporal con copia ligera de `data/` si existe, evitando escribir en el root real.
- `ingest --dry-run` usa root temporal para reducir huella runtime.
- `--debug-file` soporta directorios o patrones con `{run_id}` y persiste JSON con `run_id`, timestamp y eventos.

Validaciones PHASE 7B:

- `python -m unittest discover`: OK, 42 tests ejecutados en 8.278s.
- `python -m apps.cli.main hardware`: OK, Python 3.11.9, perfil local reportado.
- `python -m apps.cli.main benchmark`: OK, 22 benchmarks ejecutados, `average_wis` 0.7494.
- Categorias PRISM: `definition=0.7452`, `mechanism=0.756`, `comparison=0.7576`; todas pasaron sus floors.
- Regresiones: global passed, categorias passed, casos passed, metricas secundarias passed.

Tradeoffs PHASE 7B:

- La metrica de cautela premia marcadores explicitos de cautela; aun no mide si la cautela es semanticamente perfecta.
- Algunos casos fuera de base todavia reciben retrieval no trivial por coincidencias superficiales; RIFT filtra mejor, pero queda trabajo en thresholds por dominio.
- RIFT ahora penaliza tangencialidad antes de LATTICE, lo que puede bajar recall en queries ambiguas pero mejora disciplina de evidencia.

Pendiente para PHASE 8A:

- Calibrar `epistemic_caution` con fixtures negativos donde una respuesta cauta superficial no deberia aprobar.
- Separar formalmente centralidad y contradiccion en tipos compartidos, no solo eventos/debug.
- Mejorar out-of-base detection para bajar retrieval espurio en dominios no cubiertos.
- Agregar trazas por corrida con retention/cleanup simple.
- Evaluar si `no-persist` debe usar snapshot selectivo en vez de copiar `data/` completo.

## PHASE 8A ejecutada

Cambios aplicados:

- Se formalizaron contratos compartidos de evidencia en `mythos_core/shared/types.py`: `EvidenceSignal`, `ContradictionInfo` y `EvidenceContext`.
- RIFT ahora produce senales estructuradas de rol, score ajustado, cobertura de target y sospecha out-of-base.
- RIFT penaliza mejor coincidencias superficiales cuando la cobertura semantica es baja o la recuperacion queda dominada por evidencia tangencial/distractora.
- LATTICE consume un contexto de evidencia mas formal, expone contradicciones como `ContradictionInfo` y endurece respuestas cuando la evidencia esta fuera de base o no hay memoria fuerte.
- AION integra `out_of_base_suspicion` en la policy epistemologica y puede escoger `insufficient_evidence` por senales reales de retrieval/evidencia.
- PRISM agrega `caution_groundedness` para distinguir cautela fundada de cautela cosmetica.
- El benchmark agrega fixtures duros para out-of-base, alias enganoso, distractor cercano incorrecto y cautela cosmetica.
- `ask --no-persist` usa snapshot selectivo en root temporal en vez de copiar todo `data/`.
- `--debug-file` agrega retention simple con `--debug-retain` para mantener solo las corridas JSON mas recientes.
- Se agregaron tests de contratos de evidencia, out-of-base, contradiccion estructurada y retention de debug.

Validaciones PHASE 8A:

- `python -m unittest discover`: OK, 46 tests ejecutados en 10.509s.
- `python -m apps.cli.main hardware`: OK, Python 3.11.9, perfil local reportado.
- `python -m apps.cli.main benchmark`: OK, 26 benchmarks ejecutados, `average_wis` 0.745.
- Categorias PRISM: `definition=0.7398`, `mechanism=0.756`, `comparison=0.7576`; todas pasaron sus floors.
- Regresiones: global passed, categorias passed, casos passed, metricas secundarias passed.

Tradeoffs PHASE 8A:

- `average_wis` baja levemente frente a PHASE 7B (`0.7494` -> `0.745`) porque los casos nuevos son mas duros y la evaluacion penaliza cautela cosmetica.
- La deteccion out-of-base es mas honesta, pero aun usa heuristicas livianas y puede necesitar calibracion por dominio.
- `no-persist` reduce huella copiando solo datos seleccionados, pero todavia crea un root temporal para preservar compatibilidad del pipeline.

Pendiente para PHASE 8B:

- Convertir `EvidenceContext` en contrato mas amplio entre RIFT/LATTICE/PRISM sin duplicacion residual.
- Agregar fixtures negativos donde la cautela sea verbalmente correcta pero semantically mal fundamentada.
- Mejorar deteccion out-of-base con thresholds por familia de intent y dominio.
- Anadir limpieza programable de debug por edad/tamano, no solo cantidad de corridas.
- Evaluar snapshots aun mas pequenos para `ask --no-persist` cuando solo se necesita memoria RIFT.

## PHASE 8B ejecutada

Cambios aplicados:

- Se agrego `mythos_core/shared/evidence.py` como capa compartida de calibracion y soporte de evidencia.
- La calibracion ahora distingue intent (`definition`, `comparison`, `mechanism`, `generic`) y familia de dominio (`cryptography`, `systems`, `learning`, `general`).
- `EvidenceSignal` se amplio con alineacion de intent, match semantico y razon de rechazo.
- `EvidenceContext` se amplio con intent, dominio, calibracion aplicada y `SupportSnapshot`.
- RIFT usa calibracion compartida para clasificar evidencia central, soporte, tangencial y distractora.
- RIFT expone snapshot compacto de evidencia primaria, soporte y evidencia rechazada en debug.
- LATTICE deja de reconstruir parte de la evidencia en paralelo cuando el pipeline ya calculo `EvidenceAssessment`.
- AION usa `EvidenceContext` para decidir `epistemic_policy` con thresholds calibrados y agrega explicacion compacta en trace.
- PRISM agrega senales de disciplina bajo incertidumbre: `unsupported_confidence`, `uncertainty_verbosity` y `tangential_contamination`.
- Benchmark reporta floors/ceilings para las nuevas metricas y las incluye en `metric_failures`.
- `ask --no-persist` limita el snapshot RIFT a los 64 items mas recientes y sigue copiando solo fixtures, habitos y patches necesarios.
- Debug persistido agrega limpieza por edad (`--debug-retain-days`) y tamano (`--debug-max-mb`) ademas de cantidad.
- Se agregaron fixtures duros de PHASE 8B para out-of-base por dominio, calibracion por intent, cautela cosmetica, conflicto aparente vs real y comparacion desbalanceada.
- Se agregaron tests para calibracion intent/dominio, contrato unificado hacia AION, metricas PRISM nuevas, cleanup de debug por edad y snapshot no-persist limitado.

Validaciones PHASE 8B:

- `python -m unittest discover`: OK, 51 tests ejecutados en 10.506s.
- `python -m apps.cli.main hardware`: OK, Python 3.11.9, perfil local reportado.
- `python -m apps.cli.main benchmark`: OK, 31 benchmarks ejecutados, `average_wis` 0.7453.
- Categorias PRISM: `definition=0.7422`, `mechanism=0.756`, `comparison=0.749`; todas pasaron sus floors.
- Regresiones: global passed, categorias passed, casos passed, metricas secundarias y de disciplina passed.

Tradeoffs PHASE 8B:

- `average_wis` queda casi estable frente a PHASE 8A (`0.745` -> `0.7453`) pese a agregar cinco casos mas duros.
- `tangential_contamination` todavia es una senal binaria simple; sirve como alarma, no como juicio semantico completo.
- La calibracion por dominio/intencion es mantenible, pero aun manual y necesita mas fixtures negativos para evitar sobreajuste.
- El snapshot no-persist es mas pequeno, pero el limite de 64 memorias recientes puede perder recall en roots locales muy grandes.

Pendiente para PHASE 9A:

- Convertir calibracion manual en politica versionada editable si crece mas.
- Agregar evaluacion por caso de `support_snapshot` para medir si la evidencia primaria fue realmente la correcta.
- Mejorar `tangential_contamination` para distinguir memoria presente vs memoria usada en la respuesta.
- Crear fixtures de aprendizaje/adaptacion que usen estos contratos de evidencia como base.
- Explorar snapshot selectivo por query en `ask --no-persist`, no solo por recencia.

## PHASE 9A ejecutada

Cambios aplicados:

- Se agrego `data/fixtures/evidence_calibration.json` como politica versionable de calibracion de evidencia.
- `mythos_core/shared/evidence.py` ahora carga la politica versionada y conserva fallback Python compatible.
- Se agregaron contratos de adaptacion: `SupportEvaluation` y `AdaptationSignal`.
- PRISM evalua `SupportSnapshot` y reporta `support_snapshot_quality`, `primary_evidence_quality` y `used_tangential_contamination`.
- PRISM agrega `adaptation_recommendations` con acciones como `reinforce_memory`, `degrade_memory`, `flag_conflict` y `mark_out_of_base`.
- Se agrego `mythos_core/runtime/adaptation.py` con primitivas auditables y `AdaptationLog`.
- El pipeline registra feedback persistente en `data/runtime/adaptation_feedback.jsonl` cuando la ejecucion es persistente.
- El replay ahora incluye `evidence_context`, `support_evaluation` y `adaptation_signals`.
- `ask --no-persist` usa snapshot orientado por query: prioriza memorias RIFT relevantes y limita la copia a 32 items.
- Benchmark reporta nuevas senales de preparacion para adaptacion y fixtures PHASE 9A.
- Se agregaron fixtures para evidencia primaria correcta/incorrecta, apoyo distractor, conflictos que deben generar flags y out-of-base que debe generar marca.
- Se agregaron tests para feedback loop, evaluacion de primary/support, contaminacion tangencial usada vs presente, flags de conflicto, mark out-of-base, snapshot por query y politica versionable.

Validaciones PHASE 9A:

- `python -m unittest discover`: OK, 57 tests ejecutados en 11.814s.
- `python -m apps.cli.main hardware`: OK, Python 3.11.9, perfil local reportado.
- `python -m apps.cli.main benchmark`: OK, 35 benchmarks ejecutados, `average_wis` 0.7454.
- Categorias PRISM: `definition=0.7428`, `mechanism=0.756`, `comparison=0.749`; todas pasaron sus floors.
- Regresiones: global passed, categorias passed, casos passed, metricas secundarias/de disciplina/adaptacion passed.

Tradeoffs PHASE 9A:

- `average_wis` queda casi estable frente a PHASE 8B (`0.7453` -> `0.7454`) pese a agregar cuatro casos de adaptacion.
- `used_tangential_contamination` se reporta por defecto, pero no se usa como ceiling estricto global para no convertir ruido historico tolerado en fallo artificial.
- `SupportSnapshot` ya permite recomendaciones, pero la calidad primaria todavia se infiere por overlap heuristico con la respuesta.
- La adaptacion persiste señales auditables, pero todavia no modifica agresivamente pesos de memoria.
- El snapshot por query es mas pequeno y relevante, pero podria perder recall si la memoria util no comparte tokens claros con la consulta.

Pendiente para PHASE 9B:

- Usar `adaptation_feedback.jsonl` para ajustar gravity/confidence con politica conservadora y reversible.
- Mejorar evaluacion de primary evidence con soporte por frase, no solo overlap de tokens.
- Distinguir memoria tangencial usada por LATTICE vs mencion incidental en la respuesta.
- Agregar cleanup/compaction de feedback de adaptacion.
- Crear fixtures de consolidacion que promuevan o degraden memorias a partir de feedback acumulado.

## PHASE 9B ejecutada

Cambios aplicados:

- Se implemento el primer motor operativo de adaptacion conservadora en `mythos_core/runtime/adaptation.py`.
- `AdaptationLog.apply_memory_adaptation` lee `adaptation_feedback.jsonl`, agrega señales acumuladas y planifica/aplica ajustes pequenos sobre `gravity_score` y `confidence`.
- La politica de adaptacion exige soporte acumulado minimo, limita ajustes por corrida y limita delta maximo por memoria.
- Se agrego ledger auditable en `data/runtime/adaptation_ledger.jsonl` con before/after, delta, razones, soporte y run id.
- Se agrego resumen compactado en `data/runtime/adaptation_summary.json`.
- Se agrego compactacion de feedback con retencion configurable de eventos recientes.
- CLI agrega comando explicito `adapt-memory` con `--dry-run`, `--min-support` y `--max-adjustments`.
- PRISM agrega senales de preparation/adaptation readiness: `adaptation_signal_quality`, `primary_support_grounding`, `tangential_usage_severity` y `adjustment_readiness`.
- Benchmark reporta floors/ceilings para las nuevas senales sin convertirlas en mutaciones automaticas.
- `evaluate_support_snapshot` evalua evidencia primaria contra la parte central de la respuesta y combina soporte por frase con señales calibradas.
- `used_tangential_contamination` ahora depende mas de uso en la parte central de respuesta, no solo presencia en retrieval.
- Fixtures PHASE 9B agregan casos de refuerzo repetido, distractor degradable y conflicto persistente.
- Tests cubren ajuste conservador de memoria, ledger, dry-run, compactacion, scoring primario refinado y comando `adapt-memory`.

Validaciones PHASE 9B:

- `python -m unittest discover`: OK, 62 tests ejecutados en 12.772s.
- `python -m apps.cli.main hardware`: OK, Python 3.11.9, perfil local reportado.
- `python -m apps.cli.main benchmark`: OK, 38 benchmarks ejecutados, `average_wis` 0.7464.
- `python -m apps.cli.main adapt-memory --dry-run`: OK, comando explicito reporto plan sin mutar memoria.
- Categorias PRISM: `definition=0.7445`, `mechanism=0.756`, `comparison=0.749`; todas pasaron sus floors.
- Regresiones: global passed, categorias passed, casos passed, metricas secundarias/de disciplina/adaptacion passed.

Tradeoffs PHASE 9B:

- La adaptacion ya puede mutar memoria, pero solo bajo comando explicito y con politica conservadora; no hay autoajuste silencioso.
- El ledger permite auditoria, pero aun no hay comando dedicado para revertir una corrida.
- La compactacion reduce crecimiento del feedback crudo, pero por ahora conserva resumen de conteos, no una vista rica por memoria.
- `primary_support_grounding` mejora sobre overlap bruto, pero sigue siendo heuristico y textual.
- El motor aplica ajustes por memoria, pero los conflictos persistentes aun se reportan/contabilizan; no cambian retrieval por si solos.

Pendiente para PHASE 10A:

- Agregar rollback/revert de ajustes usando `adaptation_ledger.jsonl`.
- Crear politica para que conflictos persistentes afecten retrieval o respuesta sin degradar memorias utiles por error.
- Separar resumen compactado por memoria, query y tipo de accion.
- Usar feedback acumulado para consolidacion/promocion de memoria, no solo ajuste de scores.
- Afinar `primary_support_grounding` con evidencia por frase y seccion de LATTICE.

## PHASE 10A ejecutada

Cambios aplicados:

- Se agrego rollback/revert real desde `adaptation_ledger.jsonl` mediante `AdaptationLog.revert_memory_adaptation`.
- El ledger ahora distingue eventos de ajuste (`event_type=adjustment`) y revert (`event_type=revert`) con before/after, run id y `reverted_run_id`.
- CLI mantiene `adapt-memory` y agrega opciones explicitas `--apply`, `--revert <run_id>` y `--last-run-revert`.
- `adapt-memory --dry-run` sigue planificando sin mutar memoria; revert tambien respeta `--dry-run`.
- `adaptation_summary.json` ahora resume por `memory_id`, por query, acciones acumuladas, soporte total, ultimos ajustes y estados resumidos.
- El summary expone bases para consolidacion futura: `memory_promotion_candidates`, `memory_degradation_candidates` y `memory_conflict_watchlist`.
- RIFT consume el summary de adaptacion y aplica una penalizacion conservadora a memorias con conflicto persistente, con trazas `adaptation_influences` en debug.
- `SupportEvaluation` agrega `section_grounding` para medir soporte de evidencia primaria/support contra secciones centrales de la respuesta.
- `evaluate_support_snapshot` diferencia mejor evidencia disponible, evidencia usada en secciones centrales y evidencia tangencial incidental.
- PRISM usa `section_grounding` para `primary_support_grounding`, reduciendo falsos positivos por vocabulario compartido.
- Se agregaron fixtures PHASE 10A para memoria promotable, soporte util frente a primary equivocada y conflicto persistente que debe influir en retrieval.
- Se agregaron tests para revert de ledger, summary por memoria/query, candidatos, conflicto persistente en retrieval, grounding por seccion y CLI de revert dry-run.

Validaciones PHASE 10A:

- `python -m unittest discover`: OK, 67 tests ejecutados en 15.784s.
- `python -m apps.cli.main hardware`: OK, Python 3.11.9, perfil local reportado.
- `python -m apps.cli.main benchmark`: OK, 41 benchmarks ejecutados, `average_wis` 0.7448.
- `python -m apps.cli.main adapt-memory --dry-run`: OK, planifico sin mutar memoria; `applied=0`, `planned=0` en el root actual.
- Categorias PRISM: `definition=0.7425`, `mechanism=0.756`, `comparison=0.749`; todas pasaron sus floors.
- Regresiones: global passed, categorias passed, casos passed, metricas secundarias/de disciplina/adaptacion passed.

Tradeoffs PHASE 10A:

- `average_wis` baja levemente frente a PHASE 9B (`0.7464` -> `0.7448`) porque se agregaron tres casos de gobernanza mas duros y el grounding primario se volvio mas estricto.
- La penalizacion por conflicto persistente es deliberadamente pequena; ayuda en empates y casos repetidos, pero no sustituye una revision semantica completa.
- El revert restaura `gravity_score` y `confidence` cuando el ledger tiene before/after suficientes, pero todavia no revierte otros metadatos semanticos mas alla de tags de auditoria.
- Los candidatos de promocion/degradacion son reportes, no consolidacion automatica.

Pendiente para PHASE 10B:

- Agregar comando de inspeccion del ledger y de summaries sin aplicar cambios.
- Revertir o limpiar tags/metadatos auxiliares de adaptacion de forma mas completa.
- Usar `memory_promotion_candidates` para una consolidacion/promocion explicita y reversible.
- Hacer que conflictos persistentes afecten tambien la respuesta o el tono cuando el par conflictivo aparece en retrieval.
- Refinar `section_grounding` con soporte por frase mas granular y no solo por bloques centrales.

## PHASE 10B ejecutada

Cambios aplicados:

- Se agrego CLI de inspeccion no mutante: `inspect-adaptation` con `--ledger`, `--summary`, `--candidates`, `--consolidation-ledger`, `--limit`, `--memory-id`, `--run-id`, `--action` y `--event-type`.
- `AdaptationLog.inspect` centraliza la lectura filtrada de ledger, summary, candidatos y ledger de consolidacion.
- Se agrego ledger separado para consolidacion en `data/runtime/consolidation_ledger.jsonl`.
- Se agrego CLI explicita `consolidate-memory` con `--dry-run`, `--apply`, `--revert <run_id>`, `--last-run-revert` y `--max-items`.
- La consolidacion usa candidatos del summary para promocion/degradacion prudente y marca de conflict-watch sin eliminar memorias.
- La consolidacion es reversible mediante `revert_consolidation`, restaurando `gravity_score`, `confidence` y `semantic_tags`.
- El revert de `adapt-memory` ahora tambien restaura `semantic_tags` cuando el ledger nuevo tiene metadata suficiente.
- `adaptation_summary.json` incluye `last_consolidations` y mantiene resumen por memoria/query, candidatos y revertibilidad.
- El pipeline propaga de forma efimera la senal `adaptation:conflict_watch` desde influencias RIFT hacia la evidencia de la respuesta, sin persistir ese tag solo por retrieval.
- LATTICE detecta `persistent_conflict_watch` en memorias usadas y produce tono conflict-aware mas cauteloso.
- AION recibe ese estado via `EvidenceAssessment` y puede seleccionar `epistemic_policy=conflict_aware`.
- `SupportEvaluation` agrega `phrase_grounding` y `section_grounding` incluye senales de frase para primary/support.
- PRISM agrega senales de PHASE 10B: `consolidation_readiness`, `reversible_governance_quality`, `conflict_response_discipline` y `phrase_grounding_quality`.
- Benchmark reporta floors de las nuevas senales y las incluye en `metric_failures`.
- Se agregaron fixtures PHASE 10B para promocion explicita, disciplina de respuesta ante conflicto y grounding por frase donde support gana.
- Se agregaron tests para inspeccion CLI, revert ampliado de tags, consolidacion apply/dry-run/revert, conflicto persistente en tono y grounding por frase.

Validaciones PHASE 10B:

- `python -m unittest discover`: OK, 73 tests ejecutados en 26.995s.
- `python -m apps.cli.main hardware`: OK, Python 3.11.9, perfil local reportado.
- `python -m apps.cli.main benchmark`: OK, 44 benchmarks ejecutados, `average_wis` 0.7439.
- `python -m apps.cli.main adapt-memory --dry-run`: OK, planifico sin mutar memoria; `applied=0`, `planned=0` en el root actual.
- Categorias PRISM: `definition=0.7415`, `mechanism=0.756`, `comparison=0.749`; todas pasaron sus floors.
- Regresiones: global passed, categorias passed, casos passed, metricas secundarias/de disciplina/adaptacion/gobernanza passed.

Tradeoffs PHASE 10B:

- `average_wis` baja levemente frente a PHASE 10A (`0.7448` -> `0.7439`) por tres fixtures nuevos y grounding por frase mas estricto.
- `consolidate-memory` por defecto hace dry-run salvo `--apply`, lo que es mas seguro pero exige una accion explicita extra.
- El conflicto persistente solo afecta tono cuando la memoria marcada entra en la evidencia actual; esto evita ruido historico, pero puede no disparar en conflictos relevantes que no fueron recuperados.
- `phrase_grounding` sigue siendo heuristico y textual; mejora granularidad, pero no equivale a verificacion semantica profunda.

Pendiente para PHASE 11A:

- Crear vista CLI mas amigable para inspeccionar memorias concretas junto a ledger/summary.
- Introducir consolidacion por lotes con limites por dominio/intencion y revision humana opcional.
- Hacer que pares conflictivos persistentes se representen como contrato compartido, no solo como summary/tag efimero.
- Mejorar `phrase_grounding` con mapeo explicito de secciones LATTICE y frases centrales seleccionadas.
- Agregar politicas de cleanup/retention para `consolidation_ledger.jsonl`.

## PHASE 11A ejecutada

Cambios aplicados:

- `inspect-adaptation` ahora puede devolver un workspace compacto por memoria con `--memory --memory-id`, incluyendo preview de contenido, scores, tags, source ref, resumen, pares conflictivos e historial reciente de adaptacion/consolidacion.
- Se formalizo `ConflictPairRecord` como contrato compartido para pares conflictivos persistentes con `conflict_pair_id`, memorias involucradas, ocurrencias, soporte, estado, dominio, intent, razones y `last_seen`.
- `adaptation_summary.json` ahora expone `conflict_pairs`, resumen por memoria con dominios/intents, estados navegables y ultimos ajustes/consolidaciones.
- RIFT incluye pares conflictivos formales dentro de `adaptation_influences` cuando una penalizacion conservadora afecta retrieval.
- `consolidate-memory` soporta consolidacion por lotes con `--candidate-type`, `--domain`, `--intent`, `--review-only` y `--max-items`, manteniendo dry-run por defecto salvo `--apply`.
- Se agrego cleanup explicito de `consolidation_ledger.jsonl` con `consolidate-memory --cleanup`, filtros por cantidad, edad o tamano, y sin borrado por defecto.
- `SupportEvaluation` agrega `lattice_section_grounding`, con medicion por secciones reales de LATTICE (`definition`, `key_difference`, `importance`, `example`, `takeaway`, `steps`) ademas de frases.
- PRISM agrega senales de gobernanza PHASE 11A: `memory_inspection_quality`, `conflict_pair_governance`, `batch_consolidation_readiness` y `lattice_section_grounding_quality`.
- Benchmark reporta floors de las nuevas senales y las integra a `metric_failures`.
- Se agregaron fixtures PHASE 11A para inspeccion por memoria, contrato formal de conflicto y grounding por secciones LATTICE.
- Se agregaron tests para inspeccion por memory_id, conflict pairs formales, batch consolidation con filtros/review, cleanup de ledger y grounding por secciones.

Validaciones PHASE 11A:

- `python -m unittest discover`: OK, 79 tests ejecutados en 24.658s.
- `python -m apps.cli.main hardware`: OK, Python 3.11.9, perfil local reportado.
- `python -m apps.cli.main benchmark`: OK, 47 benchmarks ejecutados, `average_wis` 0.7438.
- `python -m apps.cli.main adapt-memory --dry-run`: OK, planifico sin mutar memoria; `applied=0`, `planned=0` en el root actual.
- `python -m apps.cli.main consolidate-memory --dry-run`: OK, planifico sin mutar memoria; `applied=0`, `planned=0` en el root actual.
- Categorias PRISM: `definition=0.7408`, `mechanism=0.7588`, `comparison=0.749`; todas pasaron sus floors.
- Regresiones: global passed, categorias passed, casos passed, metricas secundarias/de disciplina/adaptacion/gobernanza passed.

Tradeoffs PHASE 11A:

- `average_wis` baja levemente frente a PHASE 10B (`0.7439` -> `0.7438`) porque se agregaron tres fixtures de gobernanza y grounding mas estrictos.
- La inspeccion por memoria devuelve JSON compacto y estable, no una UI interactiva; es suficiente para scripts y revision humana, pero aun puede mejorar en legibilidad.
- Los `ConflictPairRecord` ya son contrato formal de summary/debug, pero todavia no son un grafo de conocimiento ni resuelven automaticamente la verdad entre memorias.
- La consolidacion por lotes sigue siendo prudente y explicita; `--review-only` ayuda a revisar, pero no hay aprobacion item-by-item interactiva.
- `lattice_section_grounding` mejora el mapeo a secciones reales, aunque sigue siendo heuristico y textual.

Pendiente para PHASE 11B o 12A:

- Crear una vista CLI mas legible para inspeccionar una memoria concreta sin depender solo de JSON crudo.
- Agregar aprobacion item-by-item o lista de ids para consolidacion por lotes revisada por humano.
- Usar `ConflictPairRecord` en politicas de respuesta mas finas, no solo como watchlist/penalizacion prudente.
- Separar resumen de gobernanza por dominio e intent con limites de consolidacion configurables.
- Hacer cleanup/retention equivalente para `adaptation_ledger.jsonl` y summaries historicos.
- Refinar grounding por seccion con seleccion explicita de frases centrales generadas por LATTICE.

## PHASE 11B ejecutada

Cambios aplicados:

- `inspect-adaptation` mantiene JSON estable y agrega `--view pretty` para una vista humana por memoria con preview, scores, tags, source ref, estado, soporte, pares conflictivos e historial reciente.
- `consolidate-memory` agrega aprobacion granular con `--approve-id <memory_id>` repetible; el resultado separa lote sugerido, aprobado y omitido con razones.
- La consolidacion por lotes ahora aplica limites conservadores por dominio e intent (`domain_batch_limits`, `intent_batch_limits`) y expone esos limites en el summary.
- `consolidate-memory` bloquea promociones de memorias con conflictos acumulados, dejando la revision como paso humano en vez de promover alegremente evidencia dudosa.
- `adapt-memory` agrega cleanup explicito de `adaptation_ledger.jsonl` y `adaptation_summary_history.jsonl` mediante `--cleanup`, `--retain`, `--retain-days`, `--max-mb` y escritura solo con `--apply`.
- `compact_feedback` guarda snapshots historicos compactos del summary para auditoria ligera.
- RIFT propaga ids de `ConflictPairRecord` en `adaptation_influences`; el pipeline marca de forma efimera `adaptation:conflict_pair:<id>` en memorias recuperadas.
- LATTICE detecta pares conflictivos persistentes relevantes en la evidencia actual y produce una nota de conflicto mas precisa.
- AION incorpora `conflict_pairs` en `last_trace`, `policy_reason` y seleccion de `epistemic_policy=conflict_aware`.
- `SupportEvaluation` agrega `explicit_claim_grounding`, separando claims como `definition_claim`, `key_difference_claim`, `importance_claim`, `example_claim`, `takeaway_claim` y `mechanism_claim`.
- PRISM agrega senales PHASE 11B: `human_review_readiness`, `conflict_pair_response_alignment`, `adaptation_history_hygiene` y `explicit_claim_grounding_quality`.
- Benchmark reporta floors para las nuevas senales y las integra en `metric_failures`.
- Se agregaron fixtures PHASE 11B para gobernanza humana, alineacion de respuesta con conflict pairs y grounding por claims explicitos.
- Se agregaron tests para vista pretty, aprobacion por subset, politicas dominio/intent, cleanup de adaptation ledger, conflict pair en policy/respuesta, grounding por claim y senales PRISM.

Validaciones PHASE 11B:

- `python -m unittest discover`: OK, 86 tests ejecutados en 26.305s.
- `python -m apps.cli.main hardware`: OK, Python 3.11.9, perfil local reportado.
- `python -m apps.cli.main benchmark`: OK, 50 benchmarks ejecutados, `average_wis` 0.7438.
- `python -m apps.cli.main adapt-memory --dry-run`: OK, planifico sin mutar memoria; `applied=0`, `planned=0` en el root actual.
- `python -m apps.cli.main consolidate-memory --dry-run`: OK, planifico sin mutar memoria; `applied=0`, `planned=0` en el root actual.
- Categorias PRISM: `definition=0.7417`, `mechanism=0.7514`, `comparison=0.749`; todas pasaron sus floors.
- Regresiones: global passed, categorias passed, casos passed, metricas secundarias/de disciplina/adaptacion/gobernanza passed.

Tradeoffs PHASE 11B:

- `average_wis` queda estable frente a PHASE 11A (`0.7438` -> `0.7438`) pese a tres fixtures nuevos y senales mas estrictas.
- La vista pretty es deliberadamente simple y estable; no reemplaza una UI interactiva ni un explorador visual de memoria.
- La aprobacion por `--approve-id` exige que el humano copie ids desde review/inspect; es auditable, pero todavia no es item-by-item interactivo.
- Los limites por dominio/intencion son manuales y conservadores; evitan lotes demasiado amplios, pero necesitan calibracion futura con uso real.
- `explicit_claim_grounding` mejora la trazabilidad, aunque sigue siendo matching textual heuristico y no verificacion semantica profunda.
- Los conflict pairs influyen mejor en tono/policy cuando entran en evidencia real, pero no resuelven automaticamente que memoria debe ganar.

Pendiente para PHASE 12A:

- Crear un flujo de revision mas ergonomico para aprobar/rechazar candidatos por lote sin copiar ids manualmente.
- Convertir politicas de batch por dominio/intencion en configuracion versionable si crecen.
- Usar `ConflictPairRecord` como contrato compartido mas rico entre summary, retrieval, LATTICE y futuras consolidaciones.
- Agregar comandos de inspeccion historica para `adaptation_summary_history.jsonl`.
- Mejorar `explicit_claim_grounding` con claims emitidos directamente por LATTICE en vez de inferidos desde texto final.
- Explorar consolidacion de memorias promotables con evidencia de claims, no solo contadores de feedback.

## PHASE 12A ejecutada

Cambios aplicados:

- Se agrego `data/fixtures/governance_policy.json` como politica versionada de gobernanza para limites por dominio/intencion, reglas de promocion, degradacion y conflict-watch.
- `AdaptationLog` carga la politica versionada con fallback compatible y la expone en summaries, `adapt-memory` y `consolidate-memory`.
- `consolidate-memory` agrega flujo de review queue: `--review-queue`, `--queue-token`, `--approve-review-id`, `--reject-review-id` y `--approve-all`.
- La review queue persiste candidatos sugeridos con `review_id`, token, filtros, politica aplicada, omitidos y razones; aplicar una cola sigue siendo dry-run salvo `--apply`.
- `inspect-adaptation` agrega inspeccion historica con `--history`, `--review-queues`, filtros por `memory_id`, `run_id`, `domain`, `intent`, `--since-days` y `--limit`.
- `adaptation_summary_history.jsonl` ahora guarda snapshots compactos con `summary_id`, `memory_ids`, dominios, intents, contadores y version de politica.
- LATTICE emite claims nativos mediante `LatticeClaim`: `definition_claim`, `key_difference_claim`, `importance_claim`, `example_claim` y `mechanism_claim`.
- El pipeline transporta `lattice_claims` en la ejecucion, replay y salida CLI `ask`, manteniendo compatibilidad con la respuesta textual.
- `SupportEvaluation` y PRISM prefieren claims nativos cuando existen y reportan `native_claim_grounding`.
- La adaptacion usa evidencia por claim para reforzar memorias que sostienen claims centrales y degradar primarias que pierden frente a soporte mas fuerte.
- `ConflictPairRecord` se enriquecio con dominios/intents relacionados, hints de relevancia, `last_query_family` y estado de recencia.
- PRISM agrega senales PHASE 12A: `review_queue_quality`, `versioned_policy_governance`, `native_claim_grounding_quality` y `claim_based_consolidation_readiness`.
- Se agregaron fixtures PHASE 12A para review queue, politica versionada, claims nativos y consolidacion basada en claims.
- Se agregaron tests para review queue/aprobacion por lote, politica versionada, inspeccion historica, claims nativos, grounding por claim, senales de adaptacion por claim y ConflictPairRecord enriquecido.

Validaciones PHASE 12A:

- `python -m unittest discover`: OK, 93 tests ejecutados en 26.849s.
- `python -m apps.cli.main hardware`: OK, Python 3.11.9, perfil local reportado.
- `python -m apps.cli.main benchmark`: OK, 53 benchmarks ejecutados, `average_wis` 0.7427.
- `python -m apps.cli.main adapt-memory --dry-run`: OK, planifico sin mutar memoria; `applied=0`, `planned=0` en el root actual.
- `python -m apps.cli.main consolidate-memory --dry-run`: OK, planifico sin mutar memoria; `applied=0`, `planned=0` en el root actual.
- Categorias PRISM: `definition=0.7407`, `mechanism=0.7484`, `comparison=0.749`; todas pasaron sus floors.
- Regresiones: global passed, categorias passed, casos passed, metricas secundarias/de disciplina/adaptacion/gobernanza/review/claims passed.

Tradeoffs PHASE 12A:

- `average_wis` baja levemente frente a PHASE 11B (`0.7438` -> `0.7427`) porque se agregaron tres fixtures nuevos y las senales por claim son mas estrictas.
- La review queue mejora ergonomia, pero sigue siendo un flujo CLI por tokens/ids; todavia no hay aprobacion interactiva item-by-item.
- Las politicas versionadas son JSON liviano con fallback; son mantenibles, pero aun requieren calibracion manual con uso real.
- Los claims nativos salen desde LATTICE, pero siguen construidos con heuristicas de seccion/memoria, no con verificacion semantica profunda.
- La consolidacion basada en claims complementa contadores de feedback; no sustituye revision humana ni resuelve conflictos automaticamente.

Pendiente para PHASE 12B o 13A:

- Crear comando de inspeccion dedicado para review queues historicas y decisiones tomadas por token.
- Permitir aprobar/rechazar por rangos o archivos de decision revisados por humano.
- Separar politica de gobernanza por dominio/intencion en varios perfiles versionados si crece.
- Hacer que LATTICE emita claims con ids estables por seccion y frase generada.
- Usar evidencia acumulada por claim para consolidacion reversible mas rica, con ledger de claim-level changes.
- Mejorar contaminacion tangencial para distinguir mejor ruido historico de evidencia realmente usada en claims.

## PHASE 13A ejecutada

Cambios aplicados:

- Se creo el primer Study Engine curado y offline-capable en `mythos_core/runtime/study.py`.
- Se agregaron contratos compartidos `StudySource`, `StudyClaim` y `StudyConflictRecord` para representar fuentes tecnicas, claims extraidos y conflictos entre tipos de fuente.
- Se agrego `data/fixtures/study_policy.json` como politica versionada de estudio con pesos por source type/subkind, reglas de revision, limites de intake y reglas de conflicto.
- Se agrego `data/fixtures/study_sources.json` con un mini repo curado: README, docs, codigo, tests y ejemplo.
- `study-intake` permite intake curado desde fixtures, archivo local o snippet manual, con `--dry-run` seguro por defecto y persistencia solo con `--apply`.
- `study-intake --review-queue` genera una cola de revision especifica para estudio con fuentes dudosas, claims que requieren revision y conflictos entre source types.
- `inspect-study` permite inspeccionar historia, fuentes, claims, review queues y conflictos con filtros por token, source_id, domain, kind, edad y limite.
- `LatticeClaim` ahora puede transportar procedencia: `source_id`, `source_kind`, `source_subkind`, proyecto, path, seccion y payload `provenance`.
- LATTICE rellena procedencia cuando una memoria proviene de refs tipo `study:<source_id>:<source_kind>:<source_subkind>:<path_ref>`.
- `SupportEvaluation` separa mejor memoria presente, memoria usada en la respuesta, memoria usada por claim y uso por tipo de fuente.
- PRISM agrega senales PHASE 13A: `study_source_quality`, `claim_provenance_quality`, `source_type_conflict_governance`, `study_review_queue_quality` y `provenance_grounding_quality`.
- Benchmark integra floors para las nuevas senales y agrega fixtures de readiness de fuente de estudio y grounding con procedencia.
- Se agregaron tests para source model, intake curado, review queue de estudio, conflictos source-type, CLI de estudio, provenance-aware claims y metricas PRISM nuevas.

Validaciones PHASE 13A:

- `python -m unittest discover`: OK, 99 tests ejecutados en 25.083s.
- `python -m apps.cli.main hardware`: OK, Python 3.11.9, perfil local reportado.
- `python -m apps.cli.main benchmark`: OK, 55 benchmarks ejecutados, `average_wis` 0.7421.
- `python -m apps.cli.main adapt-memory --dry-run`: OK, planifico sin mutar memoria; `planned=0`, `applied=0`.
- `python -m apps.cli.main consolidate-memory --dry-run`: OK, planifico sin mutar memoria; `planned=0`, `applied=0`.
- `python -m apps.cli.main study-intake --dry-run`: OK, 5 fuentes vistas, 5 seleccionadas, 8 claims extraidos, 3 conflictos detectados, sin persistir ledgers de estudio.
- Categorias PRISM: `definition=0.7406`, `mechanism=0.7448`, `comparison=0.749`; todas pasaron sus floors.
- Regresiones: global passed, categorias passed, casos passed, metricas secundarias/de disciplina/adaptacion/gobernanza/review/claims/study passed.

Tradeoffs PHASE 13A:

- El Study Engine es deliberadamente curado/offline; no hace scraping, no ingiere GitHub real y no se presenta como entrenamiento general.
- La extraccion de claims es heuristica por oraciones; funciona para fixtures y fuentes pequenas, pero no entiende ASTs ni contratos de codigo profundos.
- Los conflictos entre source types usan polaridad y foco compartido; sirven como alarma auditable, no como veredicto de verdad.
- La procedencia mejora la trazabilidad de claims, pero todavia depende de que las memorias tengan `source_ref` estructurado.
- `study-intake --dry-run` inicializa runtime para mantener compatibilidad local, aunque no persiste los ledgers de estudio salvo `--apply`.

Pendiente para PHASE 13B:

- Agregar aprobacion/rechazo de study review queues y decisiones auditables por item.
- Convertir claims de estudio aprobados en ingesta controlada hacia RIFT, con procedencia preservada.
- Mejorar extraccion de claims desde codigo/tests sin dependencias pesadas.
- Agregar perfiles de `study_policy` por dominio/proyecto si crece la politica.
- Hacer que conflictos de source type influyan en retrieval/respuesta cuando esos claims sean evidencia real.
- Crear snapshots/exportes de estudio para auditoria humana y futuras ingestas GitHub curadas.

## PHASE 13B ejecutada

Cambios aplicados:

- `study-review` agrega decisiones auditables por item para colas de estudio: aprobar, rechazar, reabrir, aprobar todo, rechazar todo, siempre con `queue_token`, `review_id`, `item_type`, razon, timestamp y run id.
- `study-review --ingest-approved` planifica o aplica ingesta controlada de claims aprobados hacia RIFT, preservando procedencia completa de fuente, claim, cola y decision.
- Las memorias nacidas desde estudio aprobado quedan diferenciadas con tags compactos: `study:approved`, `study:claim:<id>`, `study:source:<id>`, `study:source_kind:*`, `study:source_subkind:*`, `study:project:*`, `study:domain:*` y, si aplica, `study:source_conflict`.
- `StudyEngine` mejora extraccion liviana desde codigo/tests con funciones, nombres de tests, asserts simples, comentarios/docstrings y patrones `returns`/`assert`, sin dependencias pesadas.
- `study_policy.json` agrega perfiles versionados por dominio/proyecto (`general_balanced`, `crypto_strict`, `framework_docs_first`) y politica de ingesta prudente.
- `inspect-study` ahora puede inspeccionar decisiones, claims ingeridos y snapshots/exportes con filtros por cola, fuente, claim, proyecto, dominio, estado, edad y limite.
- Se agregan snapshots/exportes JSON de estudio con fuentes, claims, decisiones, conflictos, claims aprobados e ingestas, pensados para auditoria humana.
- RIFT aplica senales prudentes por tipo de fuente: una memoria de estudio con conflicto source-type recibe influencia negativa compacta; tests/docs curados reciben una pista positiva pequena.
- AION y LATTICE reconocen conflictos reales entre tipos de fuente cuando aparecen en evidencia recuperada, eligen tono/politica `conflict_aware` y muestran nota cauta.
- `SupportEvaluation`/PRISM separan mejor memoria presente, memoria usada en la respuesta y memoria usada por claim/fuente.
- PRISM agrega senales PHASE 13B: `study_review_decision_quality`, `approved_claim_ingestion_readiness`, `source_type_evidence_discipline`, `study_provenance_memory_quality` y `study_export_auditability`.
- Se agregaron fixtures PHASE 13B para decisiones de cola, ingesta aprobada a RIFT, conflictos doc/code y example/test, extraccion desde tests, perfiles de policy, snapshots y memoria curada con procedencia.
- Se agregaron tests para decisiones por item, ingesta a RIFT con procedencia, tags de memoria curada, extraccion code/tests, perfiles, conflictos afectando respuesta/policy, inspeccion ampliada, exportes y metricas PRISM.

Validaciones PHASE 13B:

- `python -m unittest discover`: OK, 107 tests ejecutados en 22.978s.
- `python -m apps.cli.main hardware`: OK, Python 3.11.9, perfil local reportado.
- `python -m apps.cli.main benchmark`: OK, 57 benchmarks ejecutados, `average_wis` 0.7404.
- `python -m apps.cli.main adapt-memory --dry-run`: OK, planifico sin mutar memoria; `planned=0`, `applied=0`.
- `python -m apps.cli.main consolidate-memory --dry-run`: OK, planifico sin mutar memoria; `planned=0`, `applied=0`.
- `python -m apps.cli.main study-intake --dry-run`: OK, 5 fuentes vistas, 5 seleccionadas, 13 claims extraidos, 6 conflictos detectados, sin persistir ledgers de estudio.
- Flujo nuevo en root temporal: `study-intake --apply --review-queue`, `study-review --approve-all --dry-run`, `study-review --approve-all --apply` y `study-review --ingest-approved --dry-run`: OK; 3 items revisables, 3 decisiones auditadas, 2 claims planificados para ingesta RIFT, `applied=0` en dry-run.
- Categorias PRISM: `definition=0.7397`, `mechanism=0.738`, `comparison=0.749`; todas pasaron sus floors.
- Regresiones: global passed, categorias passed, casos passed, metricas secundarias/de disciplina/adaptacion/gobernanza/review/claims/study passed.

Tradeoffs PHASE 13B:

- La aprobacion por CLI es auditable y usable, pero todavia no es una UI interactiva item-by-item.
- La ingesta de claims aprobados es explicita y prudente; por defecto no convierte estudio en memoria sin una decision humana previa.
- La extraccion desde codigo/tests mejora bastante los fixtures, pero sigue siendo heuristica textual, no AST ni analisis semantico profundo.
- Los perfiles de `study_policy` son JSON liviano y mantenible, pero aun requieren calibracion manual por proyecto/dominio.
- Las senales source-type influyen en retrieval/respuesta solo cuando la memoria de estudio entra como evidencia real; eso evita ruido global, pero puede no cubrir conflictos no recuperados.
- Los snapshots/exportes son JSON auditables, no reportes visuales ni diff interactivo.

Pendiente para PHASE 14A:

- Agregar aprobacion/rechazo mas ergonomica desde archivos de decision o rangos para colas de estudio grandes.
- Convertir snapshots de estudio en reportes humanos mas legibles con resumen por fuente, claim y conflicto.
- Mejorar extraccion de codigo/tests con analisis estructural liviano por lenguaje sin dependencias pesadas.
- Hacer que conflictos source-type aprobados/ingeridos alimenten un contrato compartido mas rico con `ConflictPairRecord`.
- Agregar revert o tombstone explicito para memorias RIFT nacidas de claims de estudio aprobados.
- Empezar una ingesta curada de repos locales reales con allowlist, licencias y limites estrictos, sin scraping masivo.

## PHASE 14A ejecutada

Cambios aplicados:

- `study-intake` agrega intake de repos locales reales mediante `--repo-path` o `--repo-manifest`, siempre bajo allowlist explicita con `--allowlist` o manifest.
- El intake local aplica limites estrictos: maximo de archivos, tamano por archivo, profundidad, extensiones permitidas y exclusion de `.git`, `node_modules`, caches, binarios y artefactos grandes.
- Se agrego gobernanza ligera de licencia: deteccion de `LICENSE*`/`COPYING*`, estados known/unknown, warnings de licencia y propagacion a `StudySource`, review queues y reportes.
- `study-review` agrega bulk review para colas grandes: `--approve-range`, `--reject-range`, `--reopen-range`, `--approve-except`, `--reject-except` y `--decision-file`, conservando auditoria por item.
- Se agrego `study-memory` para tombstone/restore explicito de memorias RIFT nacidas de claims aprobados, con ledger auditable `study_memory_tombstones.jsonl`.
- RIFT ignora memorias con `study:tombstoned` durante retrieval, dejando influencia de debug `study_tombstoned` en vez de borrarlas silenciosamente.
- `inspect-study --memories --tombstones` permite inspeccionar memorias derivadas de estudio con `memory_id`, `claim_id`, `source_id`, `queue_token`, decision, licencia, tags, estado activo/tombstoned y conflictos asociados.
- `study-review --export-report` genera reportes Markdown legibles con fuentes, claims, conflictos, decisiones e ingestas; se indexan en `study_report_index.jsonl` cuando se aplica.
- La extraccion language-aware mejora Python, JavaScript/TypeScript y JSON/YAML config: funciones, tests, `assert`, `expect`, returns, comentarios/docstrings y flags de configuracion.
- `StudyConflictRecord` se enriquecio con `severity`, `active`, `confidence_hint`, `preferred_source_hint`, `affected_claim_ids`, `affected_memory_ids` y `policy_hint`.
- `study_policy.json` sube a `phase14a-1` con politica de repo local, licencia, tombstone y perfiles existentes.
- PRISM agrega senales PHASE 14A: `local_repo_study_governance`, `license_awareness_quality`, `study_memory_reversibility`, `human_audit_report_quality`, `language_aware_claim_extraction` y `source_conflict_contract_richness`.
- Se agregaron fixtures de repo local permitido (`data/fixtures/local_repo_sample`) y allowlist (`data/fixtures/local_repo_allowlist.json`), ademas de casos benchmark PHASE 14A.
- Se agregaron tests para allowlist, limites, licencia, bulk review, tombstone/restore, inspection de memoria de estudio, reportes humanos, extraccion por lenguaje, conflictos enriquecidos y metricas PRISM.

Validaciones PHASE 14A:

- `python -m unittest discover`: OK, 115 tests ejecutados en 47.842s.
- `python -m apps.cli.main hardware`: OK, Python 3.11.9, perfil local reportado.
- `python -m apps.cli.main benchmark`: OK, 59 benchmarks ejecutados, `average_wis` 0.7392.
- `python -m apps.cli.main adapt-memory --dry-run`: OK, planifico sin mutar memoria; `planned=0`, `applied=0`.
- `python -m apps.cli.main consolidate-memory --dry-run`: OK, planifico sin mutar memoria; `planned=0`, `applied=0`.
- `python -m apps.cli.main study-intake --dry-run`: OK, 5 fuentes vistas, 5 seleccionadas, 13 claims extraidos, 6 conflictos detectados, sin persistir ledgers de estudio.
- `python -m apps.cli.main study-intake --dry-run --repo-path data/fixtures/local_repo_sample --allowlist data/fixtures/local_repo_allowlist.json --review-queue --max-files 4`: OK, 4 fuentes, 10 claims, 0 conflictos, 1 claim/source en revision, sin persistencia.
- Flujo nuevo en root temporal: `study-intake --apply --review-queue`, `study-review --approve-all --apply`, `study-review --ingest-approved --apply --limit 1`, `study-memory --tombstone --dry-run` y `study-review --export-report --dry-run`: OK; 1 memoria ingerida, tombstone planificado `planned=1`, `applied=0`, reporte con 2 fuentes, 2 claims y 3 decisiones.
- Categorias PRISM: `definition=0.7381`, `mechanism=0.738`, `comparison=0.749`; todas pasaron sus floors.
- Regresiones: global passed, categorias passed, casos passed, metricas secundarias/de disciplina/adaptacion/gobernanza/review/claims/study/local-repo passed.

Tradeoffs PHASE 14A:

- El estudio de repos locales exige allowlist explicita; es mas seguro, pero requiere preparar metadata antes del intake.
- La deteccion de licencia es deliberadamente ligera y no reemplaza revision legal.
- Tombstone conserva auditoria y reversibilidad, pero no borra fisicamente la memoria.
- La extraccion por lenguaje mejora Python/JS/config, aunque sigue siendo heuristica y no AST profundo.
- Los reportes Markdown son legibles y versionables, pero no son una UI interactiva.
- Los conflictos source-type son mas ricos, pero siguen siendo senales de gobernanza, no resolucion automatica de verdad.

Pendiente para PHASE 14B:

- Agregar archivos de decision mas completos para aprobar/rechazar rangos con comentarios por item.
- Crear reportes comparativos entre snapshots de estudio y diffs de decisiones.
- Agregar tombstone/revert por `queue_token` con confirmaciones mas granulares y resumen de impacto en retrieval.
- Mejorar extraccion por lenguaje con analisis estructural opcional para Python/JS sin dependencias pesadas.
- Conectar conflictos source-type enriquecidos con `ConflictPairRecord` global y politicas de respuesta mas finas.
- Preparar allowlists multi-repo con presupuesto por proyecto, licencia y dominio antes de estudiar repos locales mas grandes.

## PHASE 15A ejecutada

Nota de continuidad:

- PHASE 15A se aplico sobre la base estable `phase 14b complete` (`ff830e2`), donde ya existian intake multi-repo, archivos de decision con comentarios, snapshot diff, batch tombstone/restore, puente de conflictos source-type y memoria de estudio reversible.

Cambios aplicados:

- Se agrego `data/fixtures/project_budgets.json` como politica versionable de budgets por proyecto, con limites por fuentes, claims, ingestas, tombstones, licencia y dominio.
- `study-intake` acepta `--cycle-id` y agrega `cycle_id`, `budget_summary` y `prechange_risk_preview`; el intake multi-repo respeta budgets por proyecto y omite claims/fuentes con razones auditables.
- Se agrego ledger de ciclos `study_cycles.jsonl` para agrupar intake, decisiones, ingestas, tombstones/restores, snapshots y reportes.
- `study-review` propaga `cycle_id` a decisiones y agrega eventos de ciclo para revision; `study-review --ingest-approved` aplica budgets de ingesta por proyecto y etiqueta memorias con `study:cycle:<id>`.
- `study-memory` agrega `cycle_id`, `risk_preview`, `retrieval_impact` y enforcement de budget de tombstones por proyecto en dry-run/apply.
- `inspect-study` agrega vista centrada por proyecto con `--cycles`, `--retrieval-impact`, `--cycle-id` y resumen `project_summary`.
- Se agrego CLI `study-impact` para auditar impacto de retrieval por proyecto, cola, source, claim, memory o query sin mutar estado.
- Se agrego CLI `study-cycle` para inspeccionar o exportar reportes Markdown por ciclo.
- `export_snapshot` ahora puede incluir `cycle_id`, tombstones y eventos de ciclo; `compare_snapshots` reporta contexto de ciclo, tombstones/restores y decisiones cambiadas; `compare_cycles` compara proyectos/eventos entre ciclos.
- PRISM agrega senales PHASE 15A: `project_budget_governance`, `retrieval_impact_audit_quality`, `governance_cycle_traceability`, `license_budget_discipline`, `prechange_risk_signal_quality` y `project_diff_auditability`.
- Se agregaron fixtures benchmark PHASE 15A y tests para budgets/cycles, enforcement de ingesta, inspeccion por proyecto, audit de retrieval, risk preview, reportes de ciclo, snapshot/cycle diff y metricas PRISM.

Validaciones PHASE 15A:

- `python -m unittest discover`: OK, 128 tests ejecutados en 28.551s.
- `python -m apps.cli.main hardware`: OK, Python 3.11.9, perfil local reportado.
- `python -m apps.cli.main benchmark`: OK, 61 benchmarks ejecutados, `average_wis` 0.7397.
- `python -m apps.cli.main adapt-memory --dry-run`: OK, planifico sin mutar memoria; `planned=0`, `applied=0`.
- `python -m apps.cli.main consolidate-memory --dry-run`: OK, planifico sin mutar memoria; `planned=0`, `applied=0`.
- `python -m apps.cli.main study-intake --dry-run`: OK, 5 fuentes vistas, 5 seleccionadas, 12 claims extraidos, 2 conflictos detectados, `prechange_risk_preview=medium`.
- `python -m apps.cli.main study-intake --dry-run --repo-manifest data/fixtures/local_repo_manifest.json --allowlist data/fixtures/local_repo_allowlist.json --review-queue --cycle-id cycle_cli_dryrun`: OK, 8 fuentes vistas/seleccionadas, 4 claims dentro de budget, 4 items en review queue, 15 claims omitidos por budget.
- `python -m apps.cli.main study-impact --dry-run --project local-router --query "ambiguous requests deep reasoning"`: OK, 1 memoria de estudio auditada, tombstoned, `risk_level=low`.
- `python -m apps.cli.main study-memory --project local-router --tombstone --dry-run`: OK, `planned=1`, `applied=0`, con `risk_preview` y `retrieval_impact`.
- `python -m apps.cli.main study-cycle --cycle-id cycle_cli_dryrun --export-report --dry-run`: OK, reporte Markdown de ciclo generado sin persistir.
- `python -m apps.cli.main inspect-study --cycle-diff --cycle-id-a cycle_cli_dryrun --cycle-id-b study_cycle_missing`: OK, diff no mutante respondio estable con `found=false`.
- Categorias PRISM: `definition=0.7396`, `mechanism=0.7344`, `comparison=0.749`; todas pasaron sus floors.
- Regresiones: global passed, categorias passed, casos passed, metricas secundarias/de disciplina/adaptacion/gobernanza/review/claims/study/local-repo/project-budget passed.

Tradeoffs PHASE 15A:

- Los budgets por proyecto son conservadores y pueden omitir claims utiles cuando `max_claims_per_cycle` es bajo; se prefiere trazabilidad antes que recall amplio.
- La ingesta sin `--cycle-id` crea un nuevo ciclo de operacion y conserva `parent_cycle_id` cuando viene de una cola previa; esto mejora auditoria operacional, pero requiere criterio humano para agrupar ciclos grandes.
- El audit de impacto de retrieval usa heuristicas ligeras de overlap y estado de memoria; es util para previsualizar riesgo, no para probar relevancia semantica profunda.
- Los reportes de ciclo son Markdown estable y revisable, no una UI interactiva.
- La disciplina de licencia/dominio se aplica desde budgets, pero sigue siendo gobernanza ligera; no reemplaza revision legal ni semantica.

Pendiente para PHASE 15B:

- Agregar comandos de creacion/cierre formal de ciclos con estado (`open`, `reviewed`, `closed`) y confirmaciones por ciclo.
- Mejorar budget usage con conteos acumulados por ciclo real, no solo por la operacion actual.
- Hacer reportes comparativos de ciclo contra ciclo con resumen humano de cambios relevantes y no solo diff estructurado.
- Integrar audit de retrieval con queries historicas reales y top-k antes/despues para estimar impacto mas fino.
- Afinar budgets por licencia/dominio con perfiles por proyecto mas expresivos y overrides temporales auditables.
- Conectar cycles y budgets con una UI o flujo interactivo de revision humana sin perder compatibilidad CLI.

## PHASE 15B ejecutada

Cambios aplicados:

- Se agrego maquina de estados formal para ciclos de estudio (`open`, `reviewed`, `closed`, `archived`) con transiciones explicitas, razon, reviewer, timestamp, run id y dry-run por defecto salvo `--apply`.
- `study-cycle` ahora permite abrir/cerrar/reabrir/archivar ciclos, revisar pendientes por ciclo, aprobar/rechazar items de review queue por ciclo, crear overrides temporales de budget y exportar reportes.
- Los ciclos acumulan intake, decisiones, ingestas, tombstones, restores, snapshots, reports, retrieval audits, state transitions y budget overrides en `cycle_summary`.
- Se agrego historial de queries de retrieval audit (`study_retrieval_queries.jsonl`) y ledger before/after (`study_retrieval_before_after.jsonl`) cuando se usa `--record-query --apply`.
- `study-impact --before-after` compara retrieval con memoria activa frente a tombstone/restore simulado y devuelve top-k before/after, delta e impacto estimado.
- `inspect-study` agrega `--cycle-summary`, `--overrides`, `--query-history` y `--before-after` para inspeccion centrada en ciclo.
- `compare_cycles` ahora devuelve reporte humano Markdown/texto con delta de budgets, eventos, memoria, revision, warnings y riesgo neto.
- `export_cycle_report` agrega estado, riesgo, contadores acumulados, overrides y auditorias before/after.
- `study_policy.json` sube a `phase15b-1` con `cycle_governance`; `project_budgets.json` sube a `phase15b-1` con `override_policy`.
- Se agregaron fixtures `cycle_overrides_phase15b.json` y `study_cycles_phase15b.json`, ademas de casos benchmark PHASE 15B.
- PRISM agrega senales PHASE 15B: `cycle_state_governance`, `cycle_accumulation_quality`, `retrieval_before_after_audit_quality`, `budget_override_auditability`, `human_cycle_review_readiness` y `cycle_diff_human_quality`.
- Se agregaron tests para transiciones de ciclo, acumulacion, before/after, overrides, diffs humanos, inspeccion extendida y metricas PRISM.

Validaciones PHASE 15B:

- `python -m unittest tests.test_phase15b_cycle_governance`: OK, 6 tests ejecutados en 1.123s.
- `python -m unittest discover`: OK, 134 tests ejecutados en 29.939s.
- `python -m apps.cli.main hardware`: OK, Python 3.11.9, perfil local reportado.
- `python -m apps.cli.main benchmark`: OK, 63 benchmarks ejecutados, `average_wis` 0.7386.
- `python -m apps.cli.main adapt-memory --dry-run`: OK, planifico sin mutar memoria; `planned=0`, `applied=0`.
- `python -m apps.cli.main consolidate-memory --dry-run`: OK, planifico sin mutar memoria; `planned=0`, `applied=0`.
- `python -m apps.cli.main study-intake --dry-run`: OK, 5 fuentes vistas, 5 seleccionadas, 12 claims extraidos, 2 conflictos detectados, sin persistir ledgers de estudio.
- `python -m apps.cli.main study-cycle --cycle-id cycle_cli_15b --open --dry-run`: OK, transicion `unknown -> open` valida, `applied=false`.
- `python -m apps.cli.main study-cycle --cycle-id cycle_cli_15b --project local-router --override-max-claims 3 --reason phase15b_cli_preview --reviewer cli --dry-run`: OK, override auditado en preview, `applied=false`.
- `python -m apps.cli.main study-impact --dry-run --before-after --action tombstone --project local-router --cycle-id cycle_cli_15b --query "ambiguous requests deep reasoning"`: OK, before/after devolvio delta y `risk_preview=low`.
- `python -m apps.cli.main inspect-study --cycle-summary --overrides --query-history --before-after --cycle-id cycle_cli_15b`: OK, inspeccion extendida respondio con summary, overrides, query history y before/after.
- `python -m apps.cli.main study-cycle --cycle-id cycle_cli_15b --export-report --dry-run`: OK, reporte Markdown de ciclo generado sin persistir.
- `python -m apps.cli.main inspect-study --cycle-diff --cycle-id-a cycle_cli_dryrun --cycle-id-b cycle_cli_15b`: OK, diff humano estable con secciones de budget, eventos, memoria/revision y riesgo.
- Categorias PRISM: `definition=0.7391`, `mechanism=0.7306`, `comparison=0.749`; todas pasaron sus floors.
- Regresiones: global passed, categorias passed, casos passed, metricas secundarias/de disciplina/adaptacion/gobernanza/review/claims/study/local-repo/project-budget/cycle passed.

Tradeoffs PHASE 15B:

- El estado de ciclo es claro y auditable, pero aun no bloquea automaticamente cierres con pendientes; se mantiene prudente y explicito, no paternalista.
- La auditoria before/after usa ranking liviano sobre memorias de estudio, no simulacion semantica profunda.
- Los overrides temporales son auditables y acotados al ciclo, pero requieren que el operador use `cycle_id` de forma disciplinada.
- La query history no se registra por defecto para evitar telemetria silenciosa; hay que pedir `--record-query --apply`.
- Los reportes y diffs humanos son Markdown/texto estable, no UI interactiva.

Pendiente para PHASE 16A:

- Agregar guardrails opcionales para impedir cierre de ciclos con pendientes o riesgo alto sin override explicito.
- Crear cleanup/expiracion visible para budget overrides vencidos.
- Enriquecer query history con conjuntos de queries por proyecto y muestreo controlado.
- Hacer diffs por claim/fuente con comentarios humanos lado a lado.
- Conectar estado de ciclo con politicas mas finas de retrieval/respuesta cuando una memoria pertenece a un ciclo cerrado o archivado.
- Preparar un flujo de revision humana mas ergonomico sobre reportes Markdown sin convertirlo en una UI pesada.

## PHASE 16A ejecutada

Cambios aplicados:

- Se agregaron guardrails opcionales de cierre de ciclo para bloquear `close` cuando hay reviews pendientes, riesgo alto, conflictos activos sobre el umbral o falta razon de cierre.
- `study-cycle --close` ahora puede usar bypass explicito y auditable con `--bypass-guardrails` y `--guardrail-reason`; los bloqueos/bypasses quedan en `study_cycle_guardrails.jsonl` y en eventos de ciclo.
- Los overrides temporales de budget tienen ciclo de vida visible (`active`, `expired`, `cleaned`) y `study-cycle --cleanup-overrides` limpia expirados solo bajo accion explicita.
- La inspeccion de ciclos agrega `--guardrails`, `--override-lifecycle`, `--claim-source-diff` y `--cycle-governance` para ver estado de cierre, overrides, diffs humanos y resumen de gobernanza.
- `study-impact --recorded-by` enriquece query history por proyecto/ciclo con query, accion, proyecto, ciclo, timestamp, filtros, riesgo y operador.
- `compare_cycles` y los reportes de ciclo agregan diff humano por claim/fuente: fuentes/claims agregados o removidos, cambios de decisiones, comentarios lado a lado, ingestas, tombstones y restores.
- RIFT aplica senales prudentes de ciclo: evidencia de ciclos cerrados recibe un pequeno hint positivo; evidencia de ciclos pendientes o de alto riesgo recibe penalizacion y trazas `cycle_governance`.
- El pipeline propaga tags efimeros de ciclo hacia LATTICE (`study:cycle_state:*`, `study:cycle_risk:*`, `study:cycle_pending_review`, `study:cycle_override_active`) sin requerir persistencia nueva.
- LATTICE baja tono/confianza cuando la evidencia recuperada viene de ciclos pendientes o de alto riesgo, y anota evidencia gobernada cuando proviene de ciclos cerrados.
- PRISM agrega senales PHASE 16A: `cycle_closure_guardrail_quality`, `override_lifecycle_hygiene`, `project_query_history_quality`, `claim_source_diff_human_quality`, `cycle_aware_retrieval_discipline` y `cycle_governance_response_alignment`.
- `study_policy.json` sube a `phase16a-1` con politica de guardrails; `project_budgets.json` sube a `phase16a-1` con estados visibles de lifecycle.
- Se agrego fixture `cycle_guardrails_phase16a.json` y casos benchmark PHASE 16A.
- Se agregaron tests para guardrails de cierre, cleanup de overrides, query history enriquecido, diff humano claim/source, retrieval cycle-aware y metricas PRISM nuevas.

Validaciones PHASE 16A:

- `python -m unittest tests.test_phase16a_cycle_guardrails`: OK, 6 tests ejecutados en 1.037s.
- `python -m unittest discover`: OK, 140 tests ejecutados en 30.688s.
- `python -m apps.cli.main hardware`: OK, Python 3.11.9, perfil local reportado.
- `python -m apps.cli.main benchmark`: OK, 65 benchmarks ejecutados, `average_wis` 0.7361.
- `python -m apps.cli.main adapt-memory --dry-run`: OK, planifico sin mutar memoria; `planned=0`, `applied=0`.
- `python -m apps.cli.main consolidate-memory --dry-run`: OK, planifico sin mutar memoria; `planned=0`, `applied=0`.
- `python -m apps.cli.main study-intake --dry-run`: OK, 5 fuentes vistas, 5 seleccionadas, 12 claims extraidos, 2 conflictos detectados, sin persistir ledgers de estudio.
- `python -m apps.cli.main study-cycle --cycle-id cycle_cli_16a --open --dry-run`: OK, transicion `unknown -> open` valida, `applied=false`.
- `python -m apps.cli.main study-cycle --cycle-id cycle_cli_16a --close --dry-run`: OK, guardrail bloqueo cierre por falta de razon, `applied=false`.
- `python -m apps.cli.main study-cycle --cycle-id cycle_cli_16a --cleanup-overrides --dry-run`: OK, cleanup explicito sin mutacion; `planned=0`, `applied=0`.
- `python -m apps.cli.main study-impact --dry-run --before-after --action tombstone --project local-router --cycle-id cycle_cli_16a --query "ambiguous requests deep reasoning" --recorded-by cli`: OK, before/after devolvio delta estable y query record enriquecido.
- `python -m apps.cli.main inspect-study --cycle-summary --guardrails --override-lifecycle --query-history --before-after --cycle-governance --cycle-id cycle_cli_16a`: OK, inspeccion extendida respondio con summary, guardrails, lifecycle, query history y governance.
- `python -m apps.cli.main study-cycle --cycle-id cycle_cli_16a --export-report --dry-run`: OK, reporte Markdown de ciclo generado sin persistir.
- `python -m apps.cli.main inspect-study --cycle-diff --cycle-id-a cycle_cli_dryrun --cycle-id-b cycle_cli_16a`: OK, diff humano estable con seccion claim/source.
- Categorias PRISM: `definition=0.7386`, `mechanism=0.7201`, `comparison=0.749`; todas pasaron sus floors.
- Regresiones: global passed, categorias passed, casos passed, metricas secundarias/de disciplina/adaptacion/gobernanza/review/claims/study/local-repo/project-budget/cycle/guardrails passed.

Tradeoffs PHASE 16A:

- Los guardrails bloquean cierres por defecto cuando falta razon o hay senales de riesgo, pero el bypass sigue disponible para operadores responsables.
- El cleanup de overrides es append-only y auditable; no edita filas antiguas, por lo que el ledger crece pero conserva historial.
- Las senales cycle-aware en retrieval son pequenas y prudentes; ayudan en empates y tono, no reemplazan verificacion semantica profunda.
- La query history enriquecida solo se registra cuando se pide `--record-query --apply`, para evitar telemetria silenciosa.
- Los diffs claim/source son Markdown/JSON revisables; aun no son una vista interactiva.

Pendiente para PHASE 16B:

- Agregar politica configurable para exigir bypass cuando se cierran ciclos con pendientes reales, no solo advertir en dry-run.
- Crear expiracion/cleanup programado de overrides con reportes de impacto antes de limpiar.
- Agrupar query history por conjuntos de queries canonicas por proyecto y muestreo controlado.
- Enriquecer diffs claim/source con vistas lado a lado mas compactas y filtros por reviewer/prioridad.
- Conectar estados `archived` y ciclos cerrados a politicas de respuesta mas finas, especialmente cuando evidencia compite con memorias no gobernadas.
- Preparar workflow de revision humana sobre reportes Markdown con archivos de decision derivados del reporte.

## PHASE 16B ejecutada

Cambios aplicados:

- La politica de cierre de ciclos ahora es configurable desde `study_policy.json`: `require_bypass_if_pending_reviews`, `require_bypass_if_active_conflicts`, `require_bypass_if_high_risk` y `require_reason_min_length`.
- `study-cycle --close` evalua la politica efectiva PHASE 16B y mantiene bypass explicito/auditable con `--bypass-guardrails` y `--guardrail-reason`.
- `study-cycle --cleanup-overrides` agrega cleanup programable de overrides vencidos con preview/apply, filtros por `cycle_id`, `project` y edad minima (`--cleanup-age-hours`), manteniendo ledger append-only.
- Se agrego `data/fixtures/study_query_sets.json` con query sets canonicos por proyecto para `retrieval_impact`, `before_after_tombstone`, `before_after_restore` y `cycle_audit`.
- `study-impact --query-set --query-purpose ...` ejecuta query sets canonicos sin escribir por defecto y puede registrar queries solo con `--record-query --apply`.
- Los diffs humanos de ciclo aceptan filtros por reviewer, prioridad, proyecto, source kind y estado de claim/review; la salida incluye resumen compacto y filtros activos.
- `study-cycle --export-decision-file` genera archivos JSON editables desde colas/reportes de ciclo, compatibles con `study-review --decision-file`.
- `inspect-study` agrega vistas para query sets canonicos, cleanup preview, bypass history, decision files generados y diffs filtrados.
- Los reportes de ciclo agregan politica efectiva de guardrails, bypasses usados, candidatos de cleanup, resumen de query sets y referencias a decision files.
- RIFT refina la politica cycle-aware: ciclos `closed` reciben una senal positiva pequena; ciclos `archived` bajan prioridad operativa y generan cautela cuando la evidencia aparece en retrieval.
- LATTICE reconoce evidencia de ciclos archivados y ajusta el tono de sintesis de forma prudente.
- PRISM agrega senales PHASE 16B: `configurable_guardrail_governance`, `override_cleanup_operability`, `canonical_query_audit_quality`, `filtered_human_diff_quality`, `cycle_state_policy_discipline` y `decision_file_export_quality`.
- Se agregaron fixtures `cycle_policy_phase16b.json` y `study_query_sets.json`, dos casos benchmark PHASE 16B y pruebas unitarias reales para los flujos nuevos.

Validaciones PHASE 16B:

- `python -m unittest tests.test_phase16b_operable_cycle_governance`: OK, 6 tests ejecutados en 0.592s.
- `python -m unittest discover`: OK, 146 tests ejecutados en 31.190s.
- `python -m apps.cli.main hardware`: OK, Python 3.11.9, perfil local reportado.
- `python -m apps.cli.main benchmark`: OK, 67 benchmarks ejecutados, `average_wis` 0.7351.
- `python -m apps.cli.main adapt-memory --dry-run`: OK, planifico sin mutar memoria; `planned=0`, `applied=0`.
- `python -m apps.cli.main consolidate-memory --dry-run`: OK, planifico sin mutar memoria; `planned=0`, `applied=0`.
- `python -m apps.cli.main study-intake --dry-run`: OK, 5 fuentes vistas/seleccionadas, 12 claims extraidos, 2 conflictos detectados, politica `phase16b-1`.
- `python -m apps.cli.main study-cycle --cycle-id cycle_cli_16b --close --dry-run`: OK, guardrail bloqueo cierre por falta de razon, `applied=false`.
- `python -m apps.cli.main study-cycle --cycle-id cycle_cli_16b --cleanup-overrides --cleanup-age-hours 1 --dry-run`: OK, cleanup programable sin mutacion; `planned=0`, `applied=0`.
- `python -m apps.cli.main study-impact --dry-run --project local-router --cycle-id cycle_cli_16b --query-set --query-purpose before_after_tombstone --recorded-by cli`: OK, query set canonico ejecutado, `query_count=1`, `risk_level=low`.
- `python -m apps.cli.main study-cycle --cycle-id cycle_cli_16b --export-decision-file --dry-run --reviewer cli`: OK, decision file preview generado sin persistir.
- `python -m apps.cli.main inspect-study --cycle-summary --guardrails --override-lifecycle --cleanup-preview --query-sets --bypass-history --decision-files --cycle-governance --cycle-id cycle_cli_16b --project local-router --cleanup-age-hours 1`: OK, inspeccion extendida respondio con policy, cleanup preview, query sets y decision file preview.
- `python -m apps.cli.main study-cycle --cycle-id cycle_cli_16b --export-report --dry-run`: OK, reporte Markdown de ciclo incluye bloque PHASE 16B.
- `python -m apps.cli.main inspect-study --cycle-diff --cycle-id-a cycle_cli_dryrun --cycle-id-b cycle_cli_16b --diff-project local-router --diff-source-kind file`: OK, diff humano filtrado estable con filtros activos.
- Categorias PRISM: `definition=0.7379`, `mechanism=0.7181`, `comparison=0.749`; todas pasaron sus floors.
- Regresiones: global passed, categorias passed, casos passed, metricas secundarias/de disciplina/adaptacion/gobernanza/review/claims/study/local-repo/project-budget/cycle/guardrails/operability passed.

Tradeoffs PHASE 16B:

- `average_wis` baja levemente frente a PHASE 16A (`0.7361` -> `0.7351`) porque se agregaron dos casos de gobernanza operativa y el tratamiento de ciclos archivados es mas cauteloso.
- `require_reason_min_length` queda configurable pero con default conservador para no romper cierres historicos validos; los bloqueos fuertes vienen de pendientes, conflictos y riesgo alto.
- El cleanup programable sigue siendo manual/explicito; no hay scheduler automatico para evitar mutaciones silenciosas.
- Los query sets canonicos son versionados y repetibles, pero todavia manuales por proyecto.
- El export de decision files es JSON editable y auditable, no una UI interactiva ni un parser inteligente de Markdown.
- Los diffs filtrados son compactos y utiles para revision, pero aun no tienen una vista lado-a-lado visual.

Pendiente para PHASE 17A:

- Crear un flujo de decision file round-trip mas ergonomico: generar, editar, validar, aplicar y reportar errores por item.
- Agregar perfiles de query sets por proyecto/dominio y muestreo controlado desde historial real.
- Implementar cleanup programado asistido con reporte previo de impacto y confirmacion explicita por lote.
- Separar politicas cycle-aware para `closed`, `archived` y evidencia no gobernada cuando compiten en la misma respuesta.
- Hacer diffs claim/source mas compactos con agrupacion por source/reviewer/prioridad y export Markdown dedicado.
- Agregar inspeccion historica de bypasses y cleanup por ventana temporal, no solo por ciclo/proyecto.

## PHASE 17A ejecutada

Cambios aplicados:

- Se completo el round-trip operativo de decision files: `study-cycle --export-decision-file`, `--validate-decision-file` y `--apply-decision-file` permiten generar, validar y aplicar archivos editables con comentarios, reviewer, prioridad y estado por item.
- La validacion de decision files detecta ids inexistentes, estados invalidos, duplicados, conflictos approve/reject/reopen, reviewer faltante y comentarios faltantes para rechazos cuando la policy lo exige.
- `study_policy.json` sube a `phase17a-1` y agrega politica `cycle_governance.decision_files` para gobernar validacion/aplicacion.
- `study_query_sets.json` sube a `phase17a-1` y agrega perfiles/dominios versionables (`local_router_safety`, `systems_default`) para auditorias repetibles por proyecto, dominio y proposito.
- `study-impact` agrega `--query-profile`, `--domain`, `--sample-history`, `--sample-limit` y `--sample-since-days` para ejecutar perfiles de query sets y muestrear historial explicito sin escribir por defecto.
- `cleanup_budget_overrides` agrega `impact_preview` asistido antes del cleanup: proyectos afectados, ciclos afectados, overrides candidatos y riesgo operativo.
- `compare_cycles` agrega diff agrupado compacto por source, reviewer, prioridad y estado, con export Markdown dedicado bajo `--grouped-diff --export-grouped-diff`.
- `inspect-study` agrega ventanas historicas con `--history-window`, `--history-kind`, `--history-since-days`, ademas de query profile y grouped diff.
- Los reportes de ciclo agregan bloque PHASE 17A con aplicaciones de decision files, preview de cleanup y ejecuciones de query sets.
- LATTICE detecta competencia real entre evidencia de ciclos `closed`, `archived` y memorias de estudio no gobernadas, y mantiene sintesis cauta solo cuando esa evidencia aparece en retrieval.
- PRISM agrega senales PHASE 17A: `decision_file_roundtrip_quality`, `decision_validation_quality`, `query_profile_audit_quality`, `cleanup_impact_preview_quality`, `cycle_evidence_competition_discipline` y `historical_governance_inspection_quality`.
- Se agregaron fixtures PHASE 17A para decision file valido/invalido, policy de ciclo, query profiles y nuevos casos benchmark.
- Se agrego `tests/test_phase17a_roundtrip_governance.py` con pruebas de round-trip, validacion, query profiles, sampling, cleanup impact, competition policy, grouped diff, inspeccion historica y metricas PRISM.

Validaciones PHASE 17A:

- `python -m unittest tests.test_phase17a_roundtrip_governance`: OK, 7 tests ejecutados en 0.596s.
- `python -m unittest tests.test_phase15b_cycle_governance tests.test_phase17a_roundtrip_governance`: OK, 13 tests ejecutados en 1.717s.
- `python -m unittest discover`: OK, 153 tests ejecutados en 31.410s.
- `python -m apps.cli.main hardware`: OK, Python 3.11.9, perfil local reportado.
- `python -m apps.cli.main benchmark`: OK, 69 benchmarks ejecutados, `average_wis` 0.7341.
- `python -m apps.cli.main adapt-memory --dry-run`: OK, planifico sin mutar memoria; `planned=0`, `applied=0`.
- `python -m apps.cli.main consolidate-memory --dry-run`: OK, planifico sin mutar memoria; `planned=0`, `applied=0`.
- `python -m apps.cli.main study-intake --dry-run`: OK, 5 fuentes vistas/seleccionadas, 12 claims extraidos, 2 conflictos detectados, politica `phase17a-1`.
- `study-cycle --validate-decision-file --dry-run` con root temporal y cola fixture: OK, `valid=true`, 2 decisiones planificadas.
- `study-cycle --apply-decision-file --dry-run` con root temporal y cola fixture: OK, `valid=true`, `planned=2`, `applied=0`.
- `python -m apps.cli.main study-cycle --cycle-id cycle_cli_17a --cleanup-overrides --cleanup-age-hours 1 --dry-run`: OK, preview asistido sin mutacion, `planned=0`, riesgo `low`.
- `python -m apps.cli.main study-impact --dry-run --project local-router --cycle-id cycle_cli_17a --query-set --query-purpose cycle_audit --query-profile local_router_safety --domain systems --sample-history --sample-limit 2 --recorded-by cli`: OK, query profile ejecutado, `query_count=4`, sin escritura.
- `python -m apps.cli.main inspect-study --history-window --history-kind query_set_run --history-since-days 30 --cycle-id cycle_cli_17a --project local-router`: OK, ventana historica respondio estable.
- `python -m apps.cli.main study-cycle --cycle-id cycle_cli_17a --diff --cycle-id-b cycle_cli_dryrun --grouped-diff --export-grouped-diff --dry-run`: OK, grouped diff Markdown generado sin persistir.
- `python -m apps.cli.main study-cycle --cycle-id cycle_cli_17a --export-decision-file --dry-run --reviewer cli`: OK, preview de decision file PHASE 17A generado.
- `python -m apps.cli.main study-cycle --cycle-id cycle_cli_17a --export-report --dry-run`: OK, reporte Markdown incluye bloque PHASE 17A.
- Categorias PRISM: `definition=0.7372`, `mechanism=0.7171`, `comparison=0.749`; todas pasaron sus floors.
- Regresiones: global passed, categorias passed, casos passed, metricas secundarias/de disciplina/adaptacion/gobernanza/review/claims/study/local-repo/project-budget/cycle/guardrails/operability/roundtrip passed.

Tradeoffs PHASE 17A:

- `average_wis` baja levemente frente a PHASE 16B (`0.7351` -> `0.7341`) porque se agregaron dos casos de gobernanza mas exigentes.
- La validacion de decision files es estricta con duplicados y conflictos; eso evita aplicaciones ambiguas, pero obliga a limpiar archivos humanos antes de aplicar.
- El sampling desde historial no registra nada por defecto y puede devolver cero queries si no hubo `--record-query --apply`; se mantiene asi para evitar telemetria silenciosa.
- El cleanup asistido calcula impacto operativo liviano, no una simulacion semantica profunda de cada override.
- La competencia cycle-aware entre closed/archived/no gobernado es prudente y textual; mejora tono/ranking cuando la evidencia compite, pero no decide automaticamente cual fuente gana.
- Los grouped diffs son Markdown/JSON compactos, no una vista interactiva ni un diff visual lado a lado.

Pendiente para PHASE 17B:

- Hacer que el round-trip de decision files incluya validacion incremental por lotes grandes y recomendaciones de correccion por item.
- Agregar perfiles de query sets por dominio/proyecto con herencia mas expresiva y sampling balanceado desde historial real.
- Crear cleanup asistido con confirmacion por lote y reporte de impacto posterior al apply.
- Mejorar competition policy cuando evidencia gobernada cerrada compite contra memoria no gobernada con mayor score semantico.
- Agregar export Markdown de grouped diff con secciones mas compactas por source y comentarios lado a lado.
- Crear inspeccion historica con agregados por ventana temporal, no solo filas filtradas.

## PHASE 17B ejecutada

Cambios aplicados:

- `study-cycle --validate-decision-file` y `--apply-decision-file` ahora soportan validacion incremental por bloque, rango, ids explicitos y maximo de items.
- La validacion de decision files agrega `correction_hints` por item para ids desconocidos, conflictos approve/reject/reopen, reviewer faltante, comentario requerido ausente y estado invalido.
- `study_query_sets.json` sube a `phase17b-1` con herencia de profiles (`extends`) y resolucion auditada por global, dominio, proyecto y proposito.
- `study-impact` agrega sampling balanceado explicito desde historial con `--balance-history`, `--balance-by`, `--history-max-per-bucket` y `--history-recent-ratio`.
- `study-cycle --cleanup-overrides` agrega lotes confirmables con preview, confirmacion, apply por `batch_id`/token y reporte post-apply Markdown.
- La limpieza de overrides sigue append-only; los batches y reportes quedan en ledgers dedicados bajo runtime.
- `compare_cycles` mejora grouped diff Markdown con secciones compactas por source, reviewer, prioridad y estado, incluyendo comentarios lado a lado.
- `inspect-study` agrega agregados historicos por ventana (`--history-aggregate`) con conteos de bypass, cleanup, decision files, query set runs y top proyectos/ciclos/reviewers.
- LATTICE refina la competencia cycle-aware cuando evidencia de ciclo cerrado compite con memoria de estudio no gobernada de alto score.
- PRISM agrega senales PHASE 17B: `incremental_decision_validation_quality`, `decision_correction_hint_quality`, `query_profile_inheritance_quality`, `balanced_history_sampling_quality`, `cleanup_batch_operability` y `aggregated_historical_inspection_quality`.
- Se agregaron fixtures PHASE 17B para decision file grande con errores parciales, policy de fase, query profiles heredados y nuevos casos benchmark.
- Se agrego `tests/test_phase17b_operable_batches.py` con pruebas de validacion incremental, hints, query profiles, sampling balanceado, cleanup batch, grouped diff, historia agregada, competencia cycle-aware y metricas PRISM.

Validaciones PHASE 17B:

- `python -m unittest tests.test_phase17b_operable_batches`: OK, 6 tests ejecutados en 0.481s.
- `python -m unittest tests.test_phase17a_roundtrip_governance tests.test_phase17b_operable_batches`: OK, 13 tests ejecutados en 0.958s tras el ajuste final.
- `python -m unittest discover`: OK, 159 tests ejecutados en 33.309s.
- `python -m apps.cli.main hardware`: OK, Python 3.11.9, perfil local reportado.
- `python -m apps.cli.main benchmark`: OK, 71 benchmarks ejecutados, `average_wis` 0.7336.
- `python -m apps.cli.main adapt-memory --dry-run`: OK, planifico sin mutar memoria; `planned=0`, `applied=0`.
- `python -m apps.cli.main consolidate-memory --dry-run`: OK, planifico sin mutar memoria; `planned=0`, `applied=0`.
- `python -m apps.cli.main study-intake --dry-run`: OK, 5 fuentes vistas/seleccionadas, 12 claims extraidos, 2 conflictos detectados, politica `phase17b-1`.
- `study-cycle --validate-decision-file --validate-block-size 2 --validate-block 1 --dry-run` con root temporal y cola fixture: OK, `valid=true`, 2 decisiones planificadas.
- `study-cycle --apply-decision-file --validate-review-id ... --dry-run` con root temporal y cola fixture: OK, `valid=true`, `planned=2`, `applied=0`.
- `study-cycle --cleanup-overrides --confirm-cleanup --cleanup-age-hours 1 --dry-run`: OK, preview/confirm batch sin mutacion, `planned=0`.
- `study-impact --query-set --query-profile router_governance_full --balance-history --dry-run`: OK, profile heredado ejecutado, 7 queries canonicas, sin escritura.
- `inspect-study --history-window --history-aggregate`: OK, ventana historica agregada respondio estable.
- `study-cycle --diff --grouped-diff --export-grouped-diff --dry-run`: OK, grouped diff Markdown compacto generado sin persistir.
- Categorias PRISM: `definition=0.7365`, `mechanism=0.7175`, `comparison=0.749`; todas pasaron sus floors.
- Regresiones: global passed, categorias passed, casos passed, metricas secundarias/de disciplina/adaptacion/gobernanza/review/claims/study/local-repo/project-budget/cycle/guardrails/operability/roundtrip/batches passed.

Tradeoffs PHASE 17B:

- La validacion incremental reduce friccion en lotes grandes, pero exige que el operador elija bloques/rangos con disciplina.
- Los correction hints son practicos y deterministas; no intentan interpretar lenguaje libre ni reparar automaticamente archivos humanos.
- La herencia de query profiles es liviana y auditable, aunque sigue siendo configuracion manual.
- El cleanup por batch agrega un paso extra de confirmacion, a cambio de trazabilidad y reporte post-apply.
- La competencia cycle-aware sigue siendo prudente: influye en tono/ranking cuando la evidencia realmente aparece, pero no decide la verdad por gobernanza.
- Los grouped diffs son Markdown compacto, no una UI visual interactiva.

Pendiente para PHASE 18A:

- Agregar validacion incremental con recomendaciones de patch JSON sugerido por item.
- Soportar herencia de query profiles con perfiles por equipo o ambiente y limites de muestreo por dominio.
- Crear confirmacion de cleanup con expiracion de batches pendientes y resumen de cambios no aplicados.
- Mejorar competition policy cuando evidencia no gobernada gana por score alto pero evidencia cerrada tiene mejor procedencia.
- Exportar grouped diffs con filtros persistidos y secciones aun mas compactas para revision por humanos.
- Crear dashboards CLI agregados por ventanas temporales, no solo JSON con agregados.

## PHASE 18A ejecutada

Cambios aplicados:

- `study-cycle --suggest-decision-patch` agrega sugerencias JSON por item para decision files invalidos: `suggested_fix`, `suggested_action`, `normalized_status`, `missing_fields`, `duplicate_resolution_hint` y operaciones estilo JSON patch.
- El flujo de decision files queda patch-aware: exportar, validar, sugerir patch, revalidar preview temporal y aplicar explicitamente; no se edita automaticamente el archivo humano.
- `study_policy.json` sube a `phase18a-1` con politica de suggested patches, ciclo de vida de cleanup batches, jerarquia de query profiles y competencia por provenance/trust.
- `study_query_sets.json` sube a `phase18a-1` y agrega jerarquia global/dominio/proyecto/team/environment, profile `router_study_mode` y cuotas `max_per_domain`, `max_per_project`, `max_per_team`, `max_recent`, `max_historical`.
- `study-impact` acepta `--query-team`, `--query-environment` y cuotas explicitas para ejecutar perfiles de query sets sin escritura por defecto.
- Los cleanup batches confirmados pero no aplicados ahora pueden inspeccionarse, expirar y limpiarse con ledger append-only mediante `--expire-cleanup-batches`, `--clean-expired-cleanup-batches` y `--cleanup-batch-age-hours`.
- `inspect-study` agrega vistas de suggested patches, lifecycle de cleanup batches, resolucion de query profiles, dashboard agregado y resumen de competencia de evidencia.
- `compare_cycles` agrega Markdown mas compacto para grouped diffs de Study Mode, con filtros persistidos en el export.
- RIFT/LATTICE refinan la competencia cycle-aware con hints de provenance, trust y governance maturity: ciclos closed con evidencia confiable reciben un hint pequeno; archived/ungoverned low-trust activan cautela cuando compiten en retrieval real.
- PRISM agrega senales PHASE 18A: `suggested_patch_quality`, `patch_roundtrip_governance`, `query_profile_hierarchy_quality`, `pending_cleanup_batch_hygiene`, `provenance_trust_competition_discipline` y `governance_dashboard_quality`.
- Se agregaron fixtures PHASE 18A para decision file invalido con patch sugerido, policy de fase, cleanup batch expirado, query profiles por team/environment y nuevos casos benchmark.
- Se agrego `tests/test_phase18a_study_mode.py` con pruebas de suggested patches, revalidation preview, profile hierarchy/quotas, cleanup batch lifecycle, grouped diff compacto, competition policy y metricas PRISM.

Validaciones PHASE 18A:

- `python -m unittest tests.test_phase18a_study_mode`: OK, 6 tests ejecutados en 0.484s.
- `python -m unittest tests.test_phase17b_operable_batches tests.test_phase18a_study_mode`: OK, 12 tests ejecutados en 1.043s.
- `python -m unittest discover`: OK, 165 tests ejecutados en 38.834s.
- `python -m apps.cli.main hardware`: OK, Python 3.11.9, 12 CPUs, 15788 MB RAM total.
- `python -m apps.cli.main benchmark`: OK, 73 benchmarks ejecutados, `average_wis` 0.7317.
- `python -m apps.cli.main adapt-memory --dry-run`: OK, planifico sin mutar memoria; `planned=0`, `applied=0`.
- `python -m apps.cli.main consolidate-memory --dry-run`: OK, planifico sin mutar memoria; `planned=0`, `applied=0`.
- `python -m apps.cli.main study-intake --dry-run`: OK, 5 fuentes vistas/seleccionadas, 12 claims extraidos, 2 conflictos detectados, `prechange_risk_preview=medium`.
- `study-cycle --suggest-decision-patch --revalidate-suggested-patch --dry-run` con root temporal y cola fixture: OK, 10 patches sugeridos, sin aplicar.
- `python -m apps.cli.main study-cycle --cycle-id cycle_cli_18a --cleanup-overrides --expire-cleanup-batches --cleanup-batch-age-hours 1 --dry-run`: OK, expiracion de cleanup batches en preview, `planned=0`, `applied=0`.
- `python -m apps.cli.main study-impact --dry-run --project local-router --cycle-id cycle_cli_18a --query-set --query-purpose cycle_audit --query-profile router_study_mode --domain systems --query-team core-study --query-environment local --max-per-team 1 --recorded-by cli`: OK, profile jerarquico ejecutado, `query_count=10`, sin escritura.
- `python -m apps.cli.main inspect-study --governance-dashboard --cleanup-batch-lifecycle --query-resolution --query-profile router_study_mode --query-team core-study --query-environment local --project local-router --domain systems --cycle-id cycle_cli_18a --limit 5`: OK, dashboard, lifecycle y resolucion de profile respondieron estable.
- Categorias PRISM: `definition=0.734`, `mechanism=0.7182`, `comparison=0.749`; todas pasaron sus floors.
- Regresiones: global passed, categorias passed, casos passed, metricas secundarias/de disciplina/adaptacion/gobernanza/review/claims/study/local-repo/project-budget/cycle/guardrails/operability/roundtrip/batches/study-mode passed.

Tradeoffs PHASE 18A:

- Los suggested patches son deliberadamente sugerencias, no reparaciones automaticas; algunos archivos invalidos complejos requieren decision humana aunque se pueda revalidar un preview parcial.
- La jerarquia de query profiles ya cubre team/environment y cuotas, pero sigue siendo JSON manual versionado, no descubrimiento automatico de equipos o ambientes.
- El lifecycle de cleanup batches es append-only; conserva trazabilidad, pero el ledger crecera y necesitara compaccion futura.
- Los dashboards CLI son JSON agregable y estable, no una UI grafica.
- La competencia con provenance/trust mejora disciplina cuando la evidencia compite, pero sigue siendo heuristica liviana y no una resolucion semantica de verdad.
- `average_wis` baja levemente frente a PHASE 17B (`0.7336` -> `0.7317`) por dos benchmarks nuevos de Study Mode y cautela adicional.

Pendiente para PHASE 18B:

- Agregar aplicacion opcional de patches sugeridos a un archivo nuevo de preview, sin tocar el original.
- Validar decision files con parches propuestos por lote y reporte de errores restante por item.
- Agregar dashboards Markdown legibles ademas de JSON para revision humana rapida.
- Incorporar sampling historico con cuotas por team/environment y ventanas canonicas por proyecto.
- Compaccion/retention para ledgers de patch suggestions, cleanup batch lifecycle y dashboards.
- Afinar competition policy con pesos configurables por source_kind, trust hint y madurez de ciclo.

## PHASE 18B ejecutada

Cambios aplicados:

- `study-cycle --export-patch-preview` genera un patch-preview separado desde suggested patches sin tocar el decision file original.
- `study-cycle --apply-suggested-patches` revalida/aplica por lote desde preview y reporta items corregidos, items aun invalidos y errores restantes por item; dry-run sigue siendo el default.
- `study-cycle --dashboard-markdown` genera dashboard Markdown ademas de JSON, con proyectos, ciclos con bypass, cleanup batches, query runs y actividad de patches.
- `study-impact` agrega `--canonical-window`, `--max-per-environment` y `--max-per-window` para sampling explicito con ventanas canonicas y cuotas mas finas.
- `study_query_sets.json` sube a `phase18b-1` con ventanas `last_7d`, `last_30d`, `release_window` y `audit_window`, incluyendo definiciones por proyecto.
- `study-cycle --retention-cleanup` agrega retention/cleanup explicito de ledgers operativos: suggestions, previews, batch patch, cleanup lifecycle y dashboard history.
- `inspect-study` agrega vistas para patch previews, batch patch status, Markdown dashboard, canonical window resolution, retention preview y competition weights activos.
- `study_policy.json` sube a `phase18b-1` con politicas de patch preview, batch patch apply, retention y pesos configurables por `source_kind`, `trust_hint`, `governance_maturity` y `cycle_state`.
- RIFT consume pesos configurables de competencia y los aplica prudentemente solo cuando la evidencia de estudio participa en retrieval real.
- PRISM agrega senales PHASE 18B: `patch_preview_operability`, `batch_patch_governance_quality`, `markdown_dashboard_quality`, `canonical_window_sampling_quality`, `ledger_retention_hygiene` y `configurable_competition_weight_quality`.
- Se agregaron fixtures PHASE 18B para Study Mode polish, competition weights, query windows, retention y nuevos casos benchmark.
- Se agrego `tests/test_phase18b_study_mode_polish.py` con pruebas de patch preview export, batch patch apply, dashboard Markdown, canonical windows, retention, competition weights y metricas PRISM.

Validaciones PHASE 18B:

- `python -m unittest tests.test_phase18b_study_mode_polish`: OK, 6 tests ejecutados en 0.510s.
- `python -m unittest tests.test_phase17b_operable_batches tests.test_phase18b_study_mode_polish`: OK, 12 tests ejecutados en 0.997s.
- `python -m unittest discover`: OK, 171 tests ejecutados en 37.001s.
- `python -m apps.cli.main hardware`: OK, Python 3.11.9, 12 CPUs, 15788 MB RAM total.
- `python -m apps.cli.main benchmark`: OK, 75 benchmarks ejecutados, `average_wis` 0.7299.
- `python -m apps.cli.main adapt-memory --dry-run`: OK, planifico sin mutar memoria; `planned=0`, `applied=0`.
- `python -m apps.cli.main consolidate-memory --dry-run`: OK, planifico sin mutar memoria; `planned=0`, `applied=0`.
- `python -m apps.cli.main study-intake --dry-run`: OK, 5 fuentes vistas/seleccionadas, 12 claims extraidos, 2 conflictos detectados, politica `phase18b-1`.
- `python -m apps.cli.main study-cycle --cycle-id cycle_cli_18b --decision-file data/fixtures/study_decision_file_invalid_phase18a.json --export-patch-preview --dry-run`: OK, 9 patches sugeridos, preview revalidado, sin escritura.
- `python -m apps.cli.main study-cycle --cycle-id cycle_cli_18b --decision-file data/fixtures/study_decision_file_invalid_phase18a.json --apply-suggested-patches --dry-run`: OK, batch patch preview con 9 items corregidos, 0 invalidos restantes en ese caso, sin aplicar.
- `python -m apps.cli.main study-cycle --cycle-id cycle_cli_18b --dashboard-markdown --dry-run`: OK, dashboard Markdown generado sin persistir.
- `python -m apps.cli.main study-cycle --cycle-id cycle_cli_18b --retention-cleanup --retention-ledger patch_previews --retention-retain 1 --dry-run`: OK, retention preview sin mutacion.
- `python -m apps.cli.main study-impact --dry-run --project local-router --cycle-id cycle_cli_18b --query-set --query-purpose cycle_audit --query-profile router_study_mode --domain systems --query-team core-study --query-environment local --canonical-window release_window --max-per-environment 1 --max-per-window 3 --recorded-by cli`: OK, profile jerarquico con ventana canonica ejecutado, sin escritura.
- `python -m apps.cli.main inspect-study --governance-dashboard --markdown-dashboard --retention-preview --competition-weights --query-resolution --query-profile router_study_mode --query-team core-study --query-environment local --canonical-window release_window --project local-router --domain systems --cycle-id cycle_cli_18b --limit 5`: OK, inspeccion extendida con dashboard, retention, window y pesos.
- Categorias PRISM: `definition=0.7315`, `mechanism=0.7184`, `comparison=0.749`; todas pasaron sus floors.
- Regresiones: global passed, categorias passed, casos passed, metricas secundarias/de disciplina/adaptacion/gobernanza/review/claims/study/local-repo/project-budget/cycle/guardrails/operability/roundtrip/batches/study-mode/polish passed.

Tradeoffs PHASE 18B:

- Los patch previews preservan el original, pero agregan un artefacto mas al flujo humano.
- Batch patch apply es prudente y solo aplica si el preview revalida; archivos humanos complejos pueden seguir requiriendo correccion manual.
- Los dashboards Markdown son legibles y rapidos, pero no son una UI interactiva.
- La retention conserva trazabilidad append-only; compacta ledgers seleccionados solo bajo comando explicito.
- Las ventanas canonicas y cuotas son repetibles, pero siguen siendo configuracion JSON manual.
- Los pesos de competencia son deliberadamente pequenos; influyen en ranking/tono cuando hay competencia real, sin reemplazar evaluacion semantica.

Pendiente para PHASE 19A:

- Promover patch previews revisados como decision files oficiales con un flujo de apply mas guiado.
- Crear dashboards Markdown agregados por periodo con enlaces a reportes/diffs relacionados.
- Agregar compaction con snapshots resumidos para ledgers de retention y dashboards.
- Afinar sampling con ventanas canonicas por release real y perfiles por dominio/proyecto mas expresivos.
- Permitir pesos de competencia por proyecto desde budgets, no solo desde `study_policy`.
- Preparar un comando Study Mode guiado que encadene intake, review, decision patch, query audit, cleanup y report en dry-run.

## PHASE 19A ejecutada

Cambios aplicados:

- `study-cycle --promote-patch-preview` promueve patch previews revisados a decision files oficiales, validando antes de escribir y manteniendo `dry-run` por defecto.
- La promocion de previews queda auditada en `study_promoted_patch_previews.jsonl` y, si se aplica, tambien indexa el decision file oficial sin tocar el archivo original.
- `study-cycle --period-dashboard` genera dashboards de periodo por dia, semana, ventana canonica o proyecto con referencias a reportes, diffs, decision files y cleanup batches.
- `study-cycle --compact-ledgers` agrega compaction explicita con snapshots resumidos para patch previews, cleanup lifecycle y dashboards.
- `study_query_sets.json` sube a `phase19a-1` con profile `router_guided_release` y ventana concreta `release_2026_04`.
- `project_budgets.json` sube a `phase19a-1` y permite pesos de competencia por proyecto; la precedencia efectiva queda `study_policy -> query_profile -> project_budget`.
- RIFT mezcla pesos globales con pesos del budget del proyecto cuando la memoria recuperada incluye `study:project:*`.
- `study-mode` agrega un flujo guiado end-to-end en preview: intake, review queue, decision patch, query audit, cleanup preview, reporte y dashboard de periodo.
- `inspect-study` agrega vistas para promoted previews, period dashboards, compaction snapshots, pesos efectivos por proyecto y guided runs.
- PRISM agrega senales PHASE 19A: `preview_promotion_governance`, `guided_study_mode_quality`, `period_dashboard_quality`, `ledger_compaction_hygiene`, `project_budget_competition_weight_quality` y `end_to_end_study_flow_readiness`.
- Se agregaron fixtures PHASE 19A (`study_mode_phase19a.json`, budgets/query sets actualizados y casos benchmark nuevos).
- Se agrego `tests/test_phase19a_guided_study_mode.py` con pruebas de promocion de preview, dashboard por periodo, compaction, pesos por budget, flujo guiado y metricas PRISM.

Validaciones PHASE 19A:

- `python -m unittest tests.test_phase19a_guided_study_mode`: OK, 6 tests ejecutados en 0.784s.
- `python -m unittest tests.test_phase17b_operable_batches tests.test_phase18b_study_mode_polish tests.test_phase19a_guided_study_mode`: OK, 18 tests ejecutados en 1.856s.
- `python -m unittest discover`: OK, 177 tests ejecutados en 37.785s.
- `python -m apps.cli.main hardware`: OK, Python 3.11.9, 12 CPUs, 15788 MB RAM total.
- `python -m apps.cli.main benchmark`: OK, 77 benchmarks ejecutados, `average_wis` 0.7281.
- `python -m apps.cli.main adapt-memory --dry-run`: OK, planifico sin mutar memoria; `planned=0`, `applied=0`.
- `python -m apps.cli.main consolidate-memory --dry-run`: OK, planifico sin mutar memoria; `planned=0`, `applied=0`.
- `python -m apps.cli.main study-intake --dry-run`: OK, 5 fuentes vistas/seleccionadas, 12 claims extraidos, 2 conflictos detectados, politica `phase19a-1`.
- `study-cycle --promote-patch-preview --dry-run` con root temporal y preview fixture: OK, promocion validada sin escribir decision file oficial.
- `python -m apps.cli.main study-cycle --cycle-id cycle_cli_19a --period-dashboard --dashboard-period week --dry-run`: OK, dashboard Markdown/JSON generado sin persistir.
- `python -m apps.cli.main study-cycle --cycle-id cycle_cli_19a --compact-ledgers --compact-ledger patch_previews --compact-retain 1 --dry-run`: OK, compaction snapshot en preview sin mutacion.
- `python -m apps.cli.main study-mode --cycle-id cycle_cli_19a --project local-router --query-profile router_guided_release --canonical-window release_2026_04 --domain systems --query-team core-study --query-environment local --dry-run`: OK, flujo guiado completo en preview.
- `python -m apps.cli.main study-impact --dry-run --project local-router --cycle-id cycle_cli_19a --query-set --query-purpose cycle_audit --query-profile router_guided_release --domain systems --query-team core-study --query-environment local --canonical-window release_2026_04 --recorded-by cli`: OK, profile release ejecutado con 12 queries sin escritura.
- `python -m apps.cli.main inspect-study --promoted-previews --period-dashboards --compaction-snapshots --effective-competition-weights --guided-runs --project local-router --domain systems --query-profile router_guided_release --cycle-id cycle_cli_19a --limit 5`: OK, inspeccion extendida respondio con vistas PHASE 19A.
- Categorias PRISM: `definition=0.7291`, `mechanism=0.7184`, `comparison=0.749`; todas pasaron sus floors.
- Regresiones: global passed, categorias passed, casos passed, metricas secundarias/de disciplina/adaptacion/gobernanza/review/claims/study/local-repo/project-budget/cycle/guardrails/operability/roundtrip/batches/study-mode/polish/guided-flow passed.

Tradeoffs PHASE 19A:

- La promocion de previews agrega un paso formal mas; es mas seguro y auditable, pero no es tan rapido como aplicar directamente un patch preview.
- El comando `study-mode` encadena el flujo completo en dry-run, pero todavia no es un asistente interactivo con confirmaciones por paso.
- La compaction con snapshots conserva trazabilidad resumida, aunque sigue requiriendo criterio humano para elegir retention.
- Los dashboards de periodo son Markdown/JSON con referencias, no una UI navegable.
- Los pesos por project budget tienen precedencia clara, pero siguen siendo heuristicas pequenas de ranking/tono, no una resolucion semantica.
- `average_wis` baja frente a PHASE 18B (`0.7299` -> `0.7281`) por dos casos nuevos y senales de gobernanza mas estrictas.

Pendiente para PHASE 19B:

- Promover previews y aplicar decision files en un flujo guiado con checkpoints por paso y resumen de riesgo antes del apply.
- Crear dashboards de periodo persistidos con indices cruzados a reportes, diffs y decision files aplicados.
- Agregar compaction con snapshots historicos consultables y politicas de retention por tipo de ledger.
- Refinar sampling por release real usando metadata de manifest o tags de version, no solo ventanas canonicas manuales.
- Permitir pesos de competencia por proyecto/dominio mas expresivos y audit de por que una memoria gano en retrieval.
- Convertir `study-mode` en una experiencia mas guiada con decision files, query audit y cleanup por lotes revisables.


## PHASE 19B ejecutada

Cambios aplicados:

- `study-mode` ahora expone checkpoints guiados por paso y lotes revisables de query audit/cleanup preview.
- `study-cycle --period-dashboard` puede persistir dashboards con referencias cruzadas a reportes, diffs, decision files y cleanup batches.
- `study-cycle --compact-ledgers` deja historial consultable de snapshots de compaction.
- `study_query_sets.json` incorpora metadatos de release y resolucion de sampling con manifest/tag cuando existe.
- `study_cleanup_operational_ledgers` aplica retention por tipo de ledger con politicas explicitas.
- `inspect-study` agrega guided checkpoints, dashboards persistidos, historial de compaction, release-aware sampling y auditoria de competencia en retrieval.
- RIFT registra `competition_audit` cuando evidencia gobernada/no gobernada compite realmente.
- PRISM agrega senales PHASE 19B para checkpoints guiados, dashboards persistidos, snapshots historicos, release-aware sampling, auditoria de competencia y operabilidad escalonada del flujo de estudio.

Pendiente para PHASE 20A:

- Persistir dashboards de periodo con enlaces cruzados mas ricos y vistas historicas navegables.
- Promover checkpoints guiados con confirmaciones parciales por lote.
- Refinar sampling real por manifests/tags y politicas por proyecto.
- Explicar mejor por que una memoria gano frente a otra en competencia compleja de retrieval.

## PHASE 20A ejecutada

Cambios aplicados:

- Se corrigio el puente `retrieval -> EvidenceContext -> LATTICE`: `run_request` ahora hidrata memorias utiles desde el evento RIFT cuando hay evidencia `central` o `support` suficiente.
- `EvidenceContext.support_snapshot` se refuerza con `primary_evidence`, `support_evidence` y `rejected_evidence` provenientes de RIFT cuando aplica.
- `ask` ya puede poblar `memories_used`, `lattice_claims`, grounding de respuesta y tono cauteloso/conflict-aware para evidencia de Study Mode.
- Si RIFT detecta `competition_audit`, la evidencia final agrega conflicto `study_retrieval_competition` en vez de caer en out-of-base automatico.
- Se persiste auditoria de competencia en `data/runtime/study_retrieval_competition_audit.jsonl` durante ejecuciones persistentes.
- `inspect-study --competition-audit` ahora lee auditoria persistida y expone `winner_memory_id`, `loser_memory_id`, `winning_signal`, `losing_signal`, source kinds, trust/governance/cycle hints y `score_delta`.
- `query_analysis` reconoce mejor queries de estudio/sistemas sobre router, ambiguous requests, deep reasoning, fast path y desacuerdos entre docs/code/tests.
- `evidence.py` y recursos semanticos compartidos agregan aliases y dominio systems para `ambiguous requests`, `deep_reasoning`, `fast_path`, docs/code/tests.
- LATTICE agrega una nota especifica para competencia entre fuentes de estudio recuperadas.
- PRISM agrega senales PHASE 20A: `study_to_ask_bridge_quality`, `grounded_support_snapshot_quality`, `conflict_aware_answer_quality`, `competition_audit_visibility`, `evidence_handoff_integrity` y `retrieval_to_response_alignment`.
- Se agrego fixture `data/fixtures/study_bridge_phase20a.json` y casos benchmark PHASE 20A.
- Se agrego `tests/test_phase20a_study_ask_bridge.py` con pruebas de puente retrieval/evidence, support snapshot poblado, `memories_used`, output conflict-aware, inspect de competition audit y metricas PRISM.

Validaciones PHASE 20A:

- `python -m unittest tests.test_phase20a_study_ask_bridge`: OK, 6 tests ejecutados en 0.672s.
- `python -m unittest tests.test_phase19b_guided_workflow tests.test_phase20a_study_ask_bridge`: OK, 12 tests ejecutados en 1.519s.
- `python -m unittest discover`: OK, 189 tests ejecutados en 42.949s.
- `python -m apps.cli.main hardware`: OK, Python 3.11.9, 12 CPUs, 15788 MB RAM total.
- `python -m apps.cli.main benchmark`: OK, 79 benchmarks ejecutados, `average_wis` 0.7295.
- `python -m apps.cli.main adapt-memory --dry-run`: OK, `planned=0`, `applied=0`.
- `python -m apps.cli.main consolidate-memory --dry-run`: OK, `planned=0`, `applied=0`.
- `python -m apps.cli.main study-intake --dry-run`: OK, 5 fuentes vistas/seleccionadas, 12 claims extraidos, 2 conflictos detectados.
- Root temporal curado para `ask --debug`: `Should ambiguous requests always use deep reasoning?` produjo 4 memorias, 2 claims, evidence `conflict`, policy `conflict_aware` y 1 fila de competencia.
- Root temporal curado para `ask --debug`: `Does the router always use fast path?` produjo 3 memorias, 2 claims, evidence `conflict`, policy `conflict_aware` y 1 fila de competencia.
- Root temporal curado para `ask --debug`: `Summarize the disagreement between docs, code and tests for ambiguous requests.` produjo 3 memorias, 2 claims, evidence `conflict` y policy `conflict_aware`.
- `inspect-study --competition-audit --project curated-router --limit 20` sobre el root temporal curado: OK, 2 filas persistidas visibles.
- Categorias PRISM: `definition=0.7331`, `mechanism=0.7167`, `comparison=0.7381`; todas pasaron sus floors.
- Regresiones: global passed, categorias passed, casos passed, metricas secundarias/de disciplina/adaptacion/gobernanza/review/claims/study/local-repo/project-budget/cycle/guardrails/operability/roundtrip/batches/study-mode/polish/guided-flow/bridge passed.

Tradeoffs PHASE 20A:

- El bridge solo acepta memorias con roles `central`/`support` y score suficiente; evidencia rechazada o distractora sigue fuera del ensamblado final.
- La auditoria se persiste solo en `ask` persistente; `--no-persist` evita escritura como antes.
- La mejora semantica esta calibrada para Study Mode de sistemas/router y sigue siendo heuristica.
- El tono conflict-aware evita falsos out-of-base, pero no decide automaticamente si docs, code o tests deben ganar.
- `average_wis` sube levemente frente a PHASE 19A (`0.7281` -> `0.7295`) pese a agregar dos casos nuevos.

Pendiente para PHASE 20B:

- Afinar seleccion primaria cuando README con score alto compite contra tests/codigo mas confiables.
- Hacer que LATTICE resuma desacuerdos por source kind de forma mas explicita.
- Exponer competencia en replay/reportes de ask ademas del ledger runtime.
- Crear CLI para sembrar fixtures de Study Mode en roots temporales sin scripts auxiliares.
- Calibrar thresholds por proyecto/dominio para roots grandes con ruido de sistemas.
- Agregar snippets al `support_snapshot` para inspeccion humana mas directa.

## PHASE 20B ejecutada

Cambios aplicados:

- `SupportSnapshot` agrega `evidence_snippets` con snippets cortos, source refs, source kind y trust hints para auditoria humana rapida.
- `InferenceResult`, salida CLI de `ask` y replay ahora exponen `retrieval_competition_audit`, no solo el ledger runtime.
- LATTICE refina la seleccion primaria con desempate prudente por source subkind, trust, ciclo, conflicto y relevancia explicita al intent.
- `study_policy.json` sube a `phase20b-1` y declara `response_primary_preference` para configurar preferencias README/docs/code/tests, trust y estado de ciclo.
- README ya no gana por score bruto cuando code/tests/docs tienen soporte mas operacional para la query.
- LATTICE resume desacuerdos por source kind en respuestas conflict-aware: `README says`, `docs say`, `code suggests`, `tests indicate`.
- Las respuestas conflict-aware agregan una linea de fuente actualmente mas fuerte y mantienen incertidumbre cuando el conflicto sigue abierto.
- `inspect-study` agrega vistas `--seeded-fixtures`, `--support-snapshot-snippets` y `--recent-ask-audit`.
- Se agrego CLI `seed-study-fixture` para sembrar fixtures curados de Study Mode en roots temporales sin scripts auxiliares.
- `StudyEngine.seed_study_fixture` persiste memoria curada solo con `--apply`, tagueada con proyecto, ciclo, source kind/subkind, trust, governance maturity y `study:seeded_fixture`.
- PRISM agrega senales PHASE 20B: `primary_evidence_selection_quality`, `source_kind_disagreement_clarity`, `conflict_explanation_quality`, `ask_competition_audit_exposure`, `support_snapshot_snippet_quality` y `seeded_study_validation_operability`.
- Se agrego fixture `data/fixtures/study_bridge_phase20b.json` con conflicto README/docs/code/tests y ruido tangencial de systems.
- Se agrego `tests/test_phase20b_conflict_quality.py` con pruebas de seleccion primaria, desacuerdo por source kind, auditoria en replay/ask, snippets, seeding CLI y metricas PRISM.

Validaciones PHASE 20B:

- `python -m unittest tests.test_phase20b_conflict_quality`: OK, 6 tests ejecutados en 1.218s.
- `python -m unittest tests.test_phase20a_study_ask_bridge tests.test_phase20b_conflict_quality`: OK, 12 tests ejecutados en 1.625s.
- `python -m unittest discover`: OK, 195 tests ejecutados en 42.278s.
- `python -m apps.cli.main hardware`: OK, Python 3.11.9, 12 CPUs, 15788 MB RAM total.
- `python -m apps.cli.main benchmark`: OK, 81 benchmarks ejecutados, `average_wis` 0.7287.
- `python -m apps.cli.main adapt-memory --dry-run`: OK, `planned=0`, `applied=0`.
- `python -m apps.cli.main consolidate-memory --dry-run`: OK, `planned=0`, `applied=0`.
- `python -m apps.cli.main study-intake --dry-run`: OK, 5 fuentes vistas/seleccionadas, 12 claims extraidos, 2 conflictos detectados.
- `python -m apps.cli.main seed-study-fixture --fixture data/fixtures/study_bridge_phase20b.json --dry-run`: OK, 5 memorias planificadas, `applied=0`.
- Root temporal curado con `seed-study-fixture --apply`: OK, 5 memorias sembradas.
- `ask --text "Should ambiguous requests always use deep reasoning?" --debug`: OK, 4 memorias, 2 claims, evidence `conflict`, policy `conflict_aware`, 1 fila de competencia, 4 snippets y desacuerdo README/docs/code/tests.
- `ask --text "Does the router always use fast path?" --debug`: OK, 4 memorias, 2 claims, evidence `conflict`, policy `conflict_aware`, 1 fila de competencia, 4 snippets y desacuerdo README/code/tests.
- `ask --text "Summarize the disagreement between docs, code and tests for ambiguous requests." --debug`: OK, 3 memorias, 2 claims, evidence `conflict`, policy `conflict_aware`, 3 snippets y desacuerdo docs/code/tests.
- `inspect-study --competition-audit --support-snapshot-snippets --recent-ask-audit --seeded-fixtures --project curated-router --limit 20`: OK, 2 filas de competencia, 11 snippets, 2 auditorias recientes de ask y 1 fila de fixture sembrado.
- Categorias PRISM: `definition=0.7324`, `mechanism=0.7156`, `comparison=0.7381`; todas pasaron sus floors.
- Regresiones: global passed, categorias passed, casos passed, metricas secundarias/de disciplina/adaptacion/gobernanza/review/claims/study/local-repo/project-budget/cycle/guardrails/operability/roundtrip/batches/study-mode/polish/guided-flow/bridge/conflict-quality passed.

Tradeoffs PHASE 20B:

- El desempate de evidencia primaria sigue siendo heuristico; mejora README vs code/tests/docs, pero no resuelve verdad semantica profunda.
- Las respuestas conflict-aware son mas largas porque muestran desacuerdo por source kind y fuente mas fuerte.
- `support_snapshot` crece con snippets; mejora auditoria humana, pero aumenta un poco el payload de debug/replay.
- `seed-study-fixture` facilita validaciones manuales, pero sigue siendo una operacion explicita de fixtures, no ingesta real general.
- `average_wis` baja levemente frente a PHASE 20A (`0.7295` -> `0.7287`) por dos casos nuevos y una respuesta mas cauta/explicativa.

Pendiente para PHASE 21A:

- Convertir el resumen de desacuerdo por source kind en una vista mas estructurada dentro de `lattice_claims`.
- Exponer snippets y competencia en reportes Markdown de ask o study-cycle, no solo JSON/replay.
- Hacer configurable la preferencia README/docs/code/tests por proyecto/dominio desde policy/budget.
- Agregar calibracion por path/source_ref para distinguir README normativo frente a README introductorio.
- Mejorar ranking cuando tests y code discrepan entre si, no solo cuando compiten contra README/docs.
- Crear un comando de validacion end-to-end de Study Mode que siembre fixture, ejecute queries y emita un reporte compacto.

## PHASE 21A ejecutada

Cambios aplicados:

- LATTICE agrega `source_disagreement_claim` como estructura explicita dentro de `lattice_claims` para desacuerdos entre README, docs, code y tests.
- Cada claim estructurado incluye `source_kind`, `stance`, `confidence`, `supporting_memory_ids`, `snippet_refs`, intent de query y base de confianza en `provenance`.
- `ask --markdown-report` expone snippets y `retrieval_competition_audit` en un reporte Markdown de conflicto/soporte sin cambiar la salida normal.
- `inspect-study` agrega vistas `--lattice-disagreement`, `--markdown-conflicts`, `--source-policy` y `--seeded-validation-runs`.
- `study_policy.json` sube a `phase21a-1` con preferencias de source kind por dominio/proyecto y calibracion por path/source ref.
- `project_budgets.json` sube a `phase21a-1` y agrega preferencia especifica para `curated-router`, con precedencia sobre la policy global.
- La seleccion primaria distingue README introductorio, README normativo, docs operacionales, code y tests de comportamiento.
- Se mejora el manejo de conflictos code vs tests, incluyendo claims estructurados y tono conflict-aware cuando ambos aparecen como evidencia real.
- Se agrega `validate-study-fixture` para sembrar fixture curado, ejecutar queries clave, recoger competition audit/snippets/claims y emitir reporte compacto.
- PRISM agrega senales PHASE 21A: `structured_disagreement_quality`, `markdown_conflict_audit_quality`, `project_source_preference_governance`, `readme_path_calibration_quality`, `code_test_conflict_resolution_discipline` y `end_to_end_validation_operability`.
- Se agrego fixture `data/fixtures/study_bridge_phase21a.json` y nuevos casos benchmark PHASE 21A.
- Se agrego `tests/test_phase21a_structured_conflict.py` con pruebas de claims estructurados, Markdown, policy efectiva, calibracion README, code-vs-tests, comando end-to-end y metricas PRISM.

Validaciones PHASE 21A:

- `python -m unittest tests.test_phase21a_structured_conflict`: OK, 6 tests ejecutados en 2.307s.
- `python -m unittest discover`: OK, 201 tests ejecutados en 46.606s.
- `python -m apps.cli.main hardware`: OK, Python 3.11.9, 12 CPUs, 15788 MB RAM total.
- `python -m apps.cli.main benchmark`: OK, 83 benchmarks ejecutados, `average_wis` 0.7277.
- `python -m apps.cli.main adapt-memory --dry-run`: OK, planifico sin mutar memoria; `planned=0`, `applied=0`.
- `python -m apps.cli.main consolidate-memory --dry-run`: OK, planifico sin mutar memoria; `planned=0`, `applied=0`.
- `python -m apps.cli.main study-intake --dry-run`: OK, 5 fuentes vistas/seleccionadas, 13 claims extraidos, 6 conflictos detectados, policy `phase21a-1`.
- Root temporal curado con `seed-study-fixture --fixture data/fixtures/study_bridge_phase21a.json --apply`: OK, 7 memorias sembradas.
- `ask --text "Should ambiguous requests always use deep reasoning?" --debug --markdown-report`: OK, 7 memorias, 6 claims, 4 disagreement claims, 6 snippets, evidence `conflict`.
- `ask --text "Does the router always use fast path?" --debug --markdown-report`: OK, 6 memorias, 6 claims, 4 disagreement claims, 5 snippets, evidence `conflict`.
- `ask --text "Summarize the disagreement between docs, code and tests for ambiguous requests." --debug --markdown-report`: OK, 7 memorias, 6 claims, 4 disagreement claims, 6 snippets, evidence `conflict`.
- `inspect-study --competition-audit --support-snapshot-snippets --recent-ask-audit --seeded-fixtures --lattice-disagreement --markdown-conflicts --source-policy --project curated-router --domain systems --limit 20`: OK, 3 filas de competencia, 17 snippets, 12 disagreement claims, policy efectiva `phase21a`.
- `validate-study-fixture --fixture data/fixtures/study_bridge_phase21a.json --dry-run --markdown-report`: OK, 3 queries, 3 auditorias de competencia, 12 disagreement claims.
- Categorias PRISM: `definition=0.7317`, `mechanism=0.7141`, `comparison=0.7385`; todas pasaron sus floors.
- Regresiones: global passed, categorias passed, casos passed, metricas secundarias/de disciplina/adaptacion/gobernanza/review/claims/study/local-repo/project-budget/cycle/guardrails/operability/roundtrip/batches/study-mode/polish/guided-flow/bridge/conflict-quality/structured-conflict passed.

Tradeoffs PHASE 21A:

- Los disagreement claims son auditables y estructurados, pero siguen siendo heuristicas textuales, no verificacion semantica profunda.
- `ask --markdown-report` agrega payload solo cuando se pide explicitamente; la CLI estable normal no cambia.
- La preferencia source-kind por proyecto/dominio es versionable y clara, pero todavia manual.
- La calibracion README normativo vs introductorio depende de marcadores de path/source_ref y puede requerir metadata explicita en fases futuras.
- El comando end-to-end valida fixtures curados de Study Mode, no reemplaza ingesta general de repos reales.
- `average_wis` baja levemente frente a PHASE 20B (`0.7287` -> `0.7277`) por dos casos nuevos y respuestas mas estructuradas/cautas.

Pendiente para PHASE 21B:

- Agregar ids estables y agrupacion mas rica para disagreement claims dentro de `lattice_claims`.
- Exportar reportes Markdown persistibles de ask/study validation con referencias a replay y competition audit.
- Hacer la preferencia README/docs/code/tests configurable tambien por source_ref/path especifico desde budgets.
- Mejorar calibracion de README normativo con metadata explicita en fixtures/ingesta, no solo path markers.
- Afinar ranking cuando tests y code discrepan sobre comportamiento observable y ambos tienen trust alto.
- Crear un comando de validacion end-to-end que compare salida actual contra un baseline guardado por proyecto.

## PHASE 21B ejecutada

Cambios aplicados:

- Se corrigio `seed-study-fixture` para fixtures custom reales: ahora carga JSON con `utf-8-sig`, valida schema y evita fallback silencioso a `{}`.
- `seed-study-fixture` devuelve errores explicitos cuando un fixture custom es invalido; ya no termina con `planned=0` sin explicar el motivo.
- Se agrego soporte explicito para fixtures con `version`, `project`, `cycle_id`, `domain`, `queries` y `memories`.
- Schema custom documentado:
  - requerido top-level: `version`, `project`, `cycle_id`, `queries`, `memories`
  - opcional top-level: `domain`
  - requerido por memoria: `content`, `source_ref`, `source_kind`, `source_subkind`, `trust`
  - opcional por memoria: `gravity_score`, `confidence`, `metadata`, `readme_role`, `tags`
- `data/fixtures/study_bridge_router_small.json` ahora siembra correctamente 7 memorias para `curated-router-small`.
- Se agrego fixture invalido `data/fixtures/study_bridge_router_small_invalid.json` para cubrir errores de validacion.
- Los `source_disagreement_claim` ahora tienen ids estables y `conflict_cluster_id` deterministico por query family, source kind, stance family y source refs.
- LATTICE agrupa disagreement claims por source kind + stance family para reducir duplicacion ruidosa en `lattice_claims`.
- `ask --markdown-report --export-markdown-report` y `validate-study-fixture --export-markdown-report` pueden persistir reportes Markdown con disagreement claim ids, snippets y competition audit.
- `validate-study-fixture` puede escribir/comparar baseline por proyecto con `--write-baseline` y `--compare-baseline`.
- `inspect-study` agrega vistas para disagreement ids, grouped disagreement clusters, reportes Markdown persistidos, source_ref/path policy, baseline comparison, estado de fixtures custom y errores de validacion.
- `study_policy.json` sube a `phase21b-1` con preferencias por `source_ref`, path pattern y metadata README.
- `project_budgets.json` sube a `phase21b-1` y agrega politica especifica para `curated-router-small`.
- La calibracion README normativo vs introductorio usa metadata explicita `readme_role` cuando existe.
- `inspect-study --competition-audit --project ...` ahora incluye filas donde el proyecto aparece como ganador o perdedor de la competencia, no solo en el campo principal `project`.
- PRISM agrega senales PHASE 21B: `disagreement_id_stability`, `grouped_conflict_compactness`, `markdown_report_persistence_quality`, `source_ref_policy_resolution_quality`, `normative_readme_calibration_quality`, `project_baseline_regression_operability`, `custom_fixture_seed_operability` y `fixture_validation_clarity`.
- Se agrego `tests/test_phase21b_custom_fixture_governance.py` con pruebas de seed custom, errores explicitos, ids estables, grupos, reportes persistibles, policy source_ref/path, README metadata, baseline y flujo end-to-end.

Validaciones PHASE 21B:

- `python -m py_compile apps\cli\main.py mythos_core\runtime\study.py mythos_core\lattice\synthesis.py mythos_core\prism\evaluator.py mythos_core\prism\benchmark_runner.py mythos_core\shared\types.py tests\test_phase21b_custom_fixture_governance.py`: OK.
- `python -m unittest tests.test_phase20b_conflict_quality tests.test_phase21a_structured_conflict tests.test_phase21b_custom_fixture_governance`: OK, 18 tests ejecutados.
- `python -m unittest tests.test_phase21b_custom_fixture_governance`: OK, 6 tests ejecutados.
- `python -m unittest discover`: OK, 207 tests ejecutados en 51.969s.
- `python -m apps.cli.main hardware`: OK, Python 3.11.9, 12 CPUs, 15788 MB RAM total.
- `python -m apps.cli.main benchmark`: OK, 85 benchmarks ejecutados, `average_wis` 0.7269.
- `python -m apps.cli.main adapt-memory --dry-run`: OK, `planned=0`, `applied=0`.
- `python -m apps.cli.main consolidate-memory --dry-run`: OK, `planned=0`, `applied=0`.
- `python -m apps.cli.main study-intake --dry-run`: OK, 5 fuentes vistas/seleccionadas, 13 claims extraidos, 6 conflictos detectados, policy `phase21b-1`.
- Root temporal: `seed-study-fixture --fixture data/fixtures/study_bridge_phase21a.json --apply`: OK, 7 memorias sembradas.
- Root temporal: `seed-study-fixture --fixture data/fixtures/study_bridge_router_small.json --apply`: OK, 7 memorias sembradas para `curated-router-small`.
- Root temporal: `seed-study-fixture --fixture data/fixtures/study_bridge_router_small_invalid.json --dry-run`: OK, fixture rechazado con errores explicitos por memoria.
- Root temporal: `inspect-study --seeded-fixtures --project curated-router-small --limit 20`: OK, `study_memories=7`.
- Root temporal: `ask --text "Should ambiguous requests always use deep reasoning?" --debug --markdown-report`: OK, 8 memorias usadas, 7 claims, 5 disagreement claims, 6 snippets, evidence `conflict`.
- Root temporal: `ask --text "Summarize the disagreement between docs, code and tests for ambiguous requests." --debug --markdown-report`: OK, 8 memorias usadas, 8 claims, 6 disagreement claims, 7 snippets, evidence `conflict`, 1 fila de competencia.
- Root temporal: `ask --text "Does the router always use fast path?" --debug --markdown-report`: OK, 9 memorias usadas, 8 claims, 6 disagreement claims, 7 snippets, evidence `conflict`, 1 fila de competencia.
- Root temporal: `inspect-study --competition-audit --support-snapshot-snippets --recent-ask-audit --project curated-router-small --domain systems --limit 20`: OK, `study_memories=7`, 1 fila de competencia y 20 snippets visibles.
- Root temporal: `validate-study-fixture --fixture data/fixtures/study_bridge_router_small.json --dry-run --markdown-report --compare-baseline`: OK, 3 queries, 16 disagreement claims, 2 filas de competencia.
- Root temporal: `validate-study-fixture --fixture data/fixtures/study_bridge_router_small.json --apply --markdown-report --export-markdown-report --write-baseline`: OK, reporte Markdown persistido y baseline escrito.
- Categorias PRISM: `definition=0.7311`, `mechanism=0.7131`, `comparison=0.7385`; todas pasaron sus floors.
- Regresiones: global passed, categorias passed, casos passed, metricas secundarias/de disciplina/adaptacion/gobernanza/review/claims/study/local-repo/project-budget/cycle/guardrails/operability/roundtrip/batches/study-mode/polish/guided-flow/bridge/conflict-quality/structured-conflict/custom-fixtures passed.

Tradeoffs PHASE 21B:

- El schema custom es pequeno y estricto; evita fallos silenciosos, pero exige campos minimos completos por memoria.
- Los ids estables resisten reruns razonables del mismo fixture/query, pero cambios en `source_ref` cambian ids y clusters.
- Los reportes Markdown persistidos son auditables y simples, no una UI visual.
- La calibracion README normativo/introductorio mejora con `readme_role`, aunque conserva fallback heuristico por path.
- La auditoria de competencia por proyecto incluye ganador o perdedor, pero el campo principal `project` de la fila se mantiene por compatibilidad.
- `average_wis` baja levemente frente a PHASE 21A (`0.7277` -> `0.7269`) por dos casos nuevos y validaciones mas estrictas.

Pendiente para PHASE 22A:

- Formalizar schema de fixtures custom en documentacion de usuario y validar con versionado semantico.
- Agregar export de baseline Markdown comparativo, no solo resumen JSON.
- Permitir aplicar fixtures custom desde paquetes/directorios con manifest, no solo un JSON plano.
- Hacer que `recent_ask_audit` tambien pueda filtrar por proyecto ganador o perdedor, igual que competition audit persistida.
- Afinar disagreement clusters para fusionar claims equivalentes entre reruns con source refs migrados.
- Agregar una validacion de CI/smoke que siembre `study_bridge_router_small.json`, ejecute queries canonicas y compare baseline.

## PHASE 22A ejecutada

Cambios aplicados:

- Se formalizo schema semantico para fixtures custom con `fixture_schema_version`, `compatibility_version` y `migration_notes`.
- Se soportan versiones `1.0.0` y `1.0`; fixtures PHASE 21B sin schema siguen funcionando con warning explicito de compatibilidad.
- Fixtures/manifests con version no soportada devuelven error claro, sin fallback silencioso ni `planned=0` inexplicable.
- `seed-study-fixture` y `validate-study-fixture` aceptan `--manifest` y `--package-dir`.
- Se agrego conversion manifest/directorio -> fixture interno sembrable con preview de memories, source refs, path refs y errores por archivo/campo/razon.
- El loader de manifest soporta JSON y YAML simple sin dependencias nuevas.
- Se agrego `data/fixtures/curated_router_study_small_manifest.json` y paquete fixture `data/fixtures/curated_router_study_small`.
- Se agrego `data/fixtures/curated_router_study_small_manifest_invalid.json` para validar errores explicitos.
- `validate-study-fixture` y `smoke-study-fixture` exportan baseline comparativo en Markdown con queries, memories usadas, disagreement ids, snippets, competition audit y deltas.
- `inspect-study` agrega vistas `--fixture-schema`, `--manifest-summary`, `--manifest-build-preview`, `--baseline-markdown`, `--migrated-clusters` y `--package-seed-runs`.
- `recent_ask_audit` puede filtrarse por ganador/perdedor/query/cycle/source kind con `--recent-winner-project`, `--recent-loser-project`, `--recent-query` y `--recent-source-kind`.
- Los clusters de disagreement usan source refs normalizados para conservar continuidad ante migraciones razonables de path.
- Se agrego `smoke-study-fixture` como flujo reproducible local para seed/build, queries canonicas, reporte Markdown, baseline y comparacion.
- `study_policy.json` y `project_budgets.json` suben a `phase22a-1`.
- PRISM agrega senales PHASE 22A: `semantic_fixture_schema_governance`, `manifest_seed_operability`, `package_to_fixture_conversion_quality`, `baseline_markdown_comparison_quality`, `recent_ask_audit_filter_quality`, `migrated_cluster_stability` y `smoke_validation_reproducibility`.
- Se agregaron fixtures/casos benchmark PHASE 22A y `tests/test_phase22a_manifest_smoke.py`.

Validaciones PHASE 22A:

- `python -m py_compile apps\cli\main.py mythos_core\runtime\study.py mythos_core\lattice\synthesis.py mythos_core\prism\evaluator.py mythos_core\prism\benchmark_runner.py mythos_core\shared\types.py tests\test_phase22a_manifest_smoke.py`: OK.
- `python -m unittest tests.test_phase22a_manifest_smoke`: OK, 6 tests ejecutados en 4.374s.
- `python -m unittest tests.test_phase21b_custom_fixture_governance tests.test_phase22a_manifest_smoke`: OK, 12 tests ejecutados en 8.502s.
- `python -m unittest discover`: OK, 213 tests ejecutados en 58.288s.
- `python -m apps.cli.main hardware`: OK, Python 3.11.9, 12 CPUs, 15788 MB RAM total.
- `python -m apps.cli.main benchmark`: OK, 87 benchmarks ejecutados, `average_wis` 0.7262.
- `python -m apps.cli.main adapt-memory --dry-run`: OK, `planned=0`, `applied=0`.
- `python -m apps.cli.main consolidate-memory --dry-run`: OK, `planned=0`, `applied=0`.
- `python -m apps.cli.main study-intake --dry-run`: OK, 5 fuentes vistas/seleccionadas, 13 claims extraidos, 6 conflictos detectados, policy `phase22a-1`.
- Root temporal: `seed-study-fixture --fixture data/fixtures/study_bridge_phase21a.json --apply`: OK, 7 memorias sembradas con warning de compatibilidad.
- Root temporal: `seed-study-fixture --fixture data/fixtures/study_bridge_router_small.json --apply`: OK, 7 memorias sembradas para `curated-router-small`.
- Root temporal: `validate-study-fixture --fixture data/fixtures/study_bridge_router_small.json --dry-run --markdown-report --compare-baseline`: OK, 3 queries, 16 disagreement claims, 2 filas de competencia.
- Root temporal: `validate-study-fixture --fixture data/fixtures/study_bridge_router_small.json --apply --markdown-report --export-markdown-report --write-baseline`: OK, reporte Markdown y baseline comparativo escritos.
- Root temporal: `seed-study-fixture --manifest data/fixtures/curated_router_study_small_manifest.json --dry-run`: OK, 6 memorias planificadas, `applied=0`.
- Root temporal: `seed-study-fixture --manifest data/fixtures/curated_router_study_small_manifest.json --apply`: OK, 6 memorias sembradas desde manifest/directorio.
- Root temporal: `seed-study-fixture --manifest data/fixtures/curated_router_study_small_manifest_invalid.json --dry-run`: OK, rechazo explicito con 4 errores.
- Root temporal: `smoke-study-fixture --manifest data/fixtures/curated_router_study_small_manifest.json --apply --markdown-report --export-markdown-report --write-baseline --compare-baseline`: OK, 3 queries, 3 filas de competencia, baseline Markdown escrito.
- Root temporal: `inspect-study --seeded-fixtures --project curated-router-small --limit 20`: OK, `study_memories=20` tras seeds JSON + manifest del bloque de validacion.
- Root temporal: `ask --text "Should ambiguous requests always use deep reasoning?" --debug --markdown-report`: OK, 8 memorias, 6 claims, 6 snippets, evidence `conflict`, 1 fila de competencia.
- Root temporal: `ask --text "Does the router always use fast path?" --debug --markdown-report`: OK, 9 memorias, 8 claims, 7 snippets, evidence `conflict`, 1 fila de competencia.
- Root temporal: `ask --text "Summarize the disagreement between docs, code and tests for ambiguous requests." --debug --markdown-report`: OK, 10 memorias, 8 claims, 7 snippets, evidence `conflict`, 1 fila de competencia.
- Root temporal: `inspect-study --competition-audit --support-snapshot-snippets --recent-ask-audit --project curated-router-small --domain systems --limit 20`: OK, 2 filas de competencia, 20 snippets y 6 auditorias recientes.
- Root temporal: `inspect-study --recent-ask-audit --recent-loser-project curated-router-small --project curated-router-small --domain systems --limit 20`: OK, 2 filas filtradas por proyecto perdedor.
- Root temporal: `inspect-study --fixture-schema --manifest-summary --manifest-build-preview --baseline-markdown --migrated-clusters --package-seed-runs --manifest data/fixtures/curated_router_study_small_manifest.json --project curated-router-small --domain systems --limit 20`: OK, schema `phase22a`, 6 memories desde manifest, baseline Markdown encontrado y 9 clusters migrados.
- Categorias PRISM: `definition=0.7304`, `mechanism=0.7122`, `comparison=0.7385`; todas pasaron sus floors.
- Regresiones: global passed, categorias passed, casos passed, metricas secundarias/de disciplina/adaptacion/gobernanza/review/claims/study/local-repo/project-budget/cycle/guardrails/operability/roundtrip/batches/study-mode/polish/guided-flow/bridge/conflict-quality/structured-conflict/custom-fixtures/schema/manifest/smoke passed.

Tradeoffs PHASE 22A:

- El schema semantico es estricto; evita fallos silenciosos, pero exige fixtures/manifests mas disciplinados.
- YAML se soporta de forma simple y acotada; no es un parser YAML completo.
- El auto-build desde manifest crea una memoria por fuente, suficiente para paquetes pequenos pero no para seccionado profundo.
- La fusion de clusters migrados es prudente por source ref normalizado; no intenta fusionar migraciones ambiguas.
- El smoke reproducible escribe baseline solo bajo `--apply --write-baseline`; en dry-run no deja huella.
- `average_wis` baja levemente frente a PHASE 21B (`0.7269` -> `0.7262`) por dos casos nuevos y reglas mas estrictas.

Pendiente para PHASE 22B:

- Promover el schema a documentacion de usuario versionada fuera de notas de fase.
- Agregar migraciones explicitas entre versiones de fixture cuando aparezca `1.1.0`.
- Crear soporte YAML mas completo solo si aparecen manifests reales que lo justifiquen.
- Dividir archivos largos en varias memorias por seccion para mejorar retrieval sin parser pesado.
- Hacer que `smoke-study-fixture` emita resumen estilo CI con codigo de fallo por tipo de regresion.
- Afinar baseline Markdown con tablas compactas y referencias a reportes Markdown persistidos de `ask`.

## PHASE 22B ejecutada

Cambios aplicados:

- Se creo documentacion de usuario estable en `docs/study_custom_schema.md` para fixture schema, manifest schema, compatibilidad entre versiones, errores comunes, ejemplos minimos validos, seccionado por headings y `curated_router_study_small` como ejemplo canonico.
- Se formalizo una capa explicita de migracion/versionado semantico en runtime para fixtures y manifests: `1.0` se normaliza a `1.0.0`, `1.1.0` queda reservado y se rechaza con error claro, y los fixtures PHASE 21B sin schema siguen entrando con compatibilidad explicita.
- `seed-study-fixture`, `validate-study-fixture` y `smoke-study-fixture` agregan `--section-aware`; `smoke-study-fixture` agrega `--ci-output`.
- Se amplio soporte YAML liviano para manifests multi-source simples con errores claros por indentacion o shape invalida.
- Manifest/package -> fixture ahora puede dividir archivos largos por secciones usando heuristicas ligeras:
  - headings para Markdown/texto
  - `def`/`class` para Python
  - keys/bloques para config estructurada
- Cada memoria derivada guarda metadata util: `section_title`, `section_index`, `path_ref`, `snippet_preview`, `derived_from_manifest` y `section_aware`.
- El baseline comparativo pasa a Markdown v2 con tablas compactas, resumen por query, disagreement ids, snippets clave, deltas y referencias a reportes persistidos.
- Se definio taxonomia de fallos visible en CLI y docs: `schema_invalid`, `manifest_invalid`, `migration_required`, `seed_failed`, `no_memories`, `no_snippets`, `no_disagreement`, `competition_missing`, `baseline_regression`.
- `smoke-study-fixture` ya puede devolver resumen tipo CI con `passed`, `primary_failure_code`, `failure_codes`, `baseline_status` y resumen minimo por query.
- `inspect-study` agrega vistas PHASE 22B:
  - `--schema-migrations`
  - `--section-memories`
  - `--smoke-summary`
  - `--baseline-markdown-v2`
  - `--fixture-compatibility`
  - `--migration-warnings`
- `inspect-study --fixture-schema` ahora devuelve el contrato PHASE 22B, no el de 22A.
- `curated_router_study_small` queda como caso canonico validado por ambos caminos:
  - fixture JSON
  - manifest/package con seccionado habilitado
- PRISM agrega senales PHASE 22B:
  - `schema_documentation_readiness`
  - `explicit_schema_migration_quality`
  - `yaml_manifest_operability`
  - `section_aware_memory_build_quality`
  - `derived_memory_metadata_quality`
  - `baseline_markdown_readability`
  - `smoke_ci_signal_quality`
  - `validation_failure_taxonomy_quality`
- Se agregaron fixtures y tests PHASE 22B:
  - `data/fixtures/curated_router_study_small_manifest.yaml`
  - `data/fixtures/curated_router_study_small_manifest_invalid.yaml`
  - `data/fixtures/study_bridge_router_small_future.json`
  - `tests/test_phase22b_schema_sections_ci.py`

Validaciones PHASE 22B:

- `python -m py_compile apps\cli\main.py mythos_core\runtime\study.py mythos_core\prism\evaluator.py mythos_core\prism\benchmark_runner.py mythos_core\shared\types.py tests\test_phase22b_schema_sections_ci.py`: OK.
- `python -m unittest tests.test_phase22b_schema_sections_ci`: OK, 6 tests ejecutados en 10.661s.
- `python -m unittest tests.test_phase22a_manifest_smoke tests.test_phase22b_schema_sections_ci`: OK, 12 tests ejecutados en 12.821s.
- `python -m unittest discover`: OK, 219 tests ejecutados en 71.494s.
- `python -m apps.cli.main hardware`: OK, Python 3.11.9, 12 CPUs, 15788 MB RAM total.
- `python -m apps.cli.main benchmark`: OK, 89 benchmarks ejecutados, `average_wis` 0.7257.
- `python -m apps.cli.main adapt-memory --dry-run`: OK, `planned=0`, `applied=0`.
- `python -m apps.cli.main consolidate-memory --dry-run`: OK, `planned=0`, `applied=0`.
- `python -m apps.cli.main study-intake --dry-run`: OK, 5 fuentes vistas/seleccionadas, 13 claims extraidos, 6 conflictos detectados, policy `phase22b-1`.
- Root temporal canonico:
  - `seed-study-fixture --fixture data/fixtures/study_bridge_phase21a.json --apply`: OK, 7 memorias sembradas con warning de compatibilidad.
  - `seed-study-fixture --fixture data/fixtures/study_bridge_router_small.json --apply`: OK, 7 memorias sembradas para `curated-router-small`.
  - `validate-study-fixture --fixture data/fixtures/study_bridge_router_small.json --dry-run --markdown-report --compare-baseline`: OK, 3 queries, 16 disagreement claims, 2 filas de competencia.
  - `validate-study-fixture --fixture data/fixtures/study_bridge_router_small.json --apply --markdown-report --export-markdown-report --write-baseline`: OK, baseline Markdown v2 escrito.
  - `seed-study-fixture --manifest data/fixtures/curated_router_study_small_manifest.json --section-aware --dry-run`: OK, 17 memorias planificadas, `section_count=17`.
  - `seed-study-fixture --manifest data/fixtures/curated_router_study_small_manifest.json --section-aware --apply`: OK, 17 memorias sembradas desde manifest con metadata de seccion.
  - `seed-study-fixture --manifest data/fixtures/curated_router_study_small_manifest.yaml --section-aware --dry-run`: OK, 11 memorias planificadas, compatibilidad `1.0 -> 1.0.0`.
  - `seed-study-fixture --package-dir data/fixtures/curated_router_study_small --section-aware --dry-run`: OK, 17 memorias planificadas desde package-dir.
  - `seed-study-fixture --fixture data/fixtures/study_bridge_router_small_future.json --dry-run`: OK, rechazo explicito con `future_semantic_version_not_supported_yet`.
  - `seed-study-fixture --manifest data/fixtures/curated_router_study_small_manifest_invalid.yaml --dry-run`: OK, rechazo explicito `invalid_simple_yaml_manifest`.
  - `smoke-study-fixture --manifest data/fixtures/curated_router_study_small_manifest.json --section-aware --dry-run --markdown-report --compare-baseline --ci-output`: OK, `passed=true`, `primary_failure_code=ok`, 3 queries y conteos compactos por query.
  - `smoke-study-fixture --manifest data/fixtures/curated_router_study_small_manifest_invalid.yaml --dry-run --ci-output`: OK, `passed=false`, `failure_codes=[manifest_invalid, seed_failed]`.
  - `inspect-study --seeded-fixtures --project curated-router-small --limit 20`: OK, `study_memories=31` en el root canonico.
  - `inspect-study --fixture-schema --schema-migrations --section-memories --smoke-summary --baseline-markdown-v2 --fixture-compatibility --migration-warnings --manifest-summary --manifest-build-preview --manifest data/fixtures/curated_router_study_small_manifest.json --project curated-router-small --limit 20`: OK, contrato `phase22b`, 17 memorias derivadas por seccion, baseline Markdown v2 encontrado y resumen de migracion visible.
- Categorias PRISM: `definition=0.7299`, `mechanism=0.7121`, `comparison=0.7385`; todas pasaron sus floors.
- Regresiones: global passed, categorias passed, casos passed, metricas secundarias/de disciplina/adaptacion/gobernanza/review/claims/study/local-repo/project-budget/cycle/guardrails/operability/roundtrip/batches/study-mode/polish/guided-flow/bridge/conflict-quality/structured-conflict/custom-fixtures/schema/manifest/smoke/section-aware/ci passed.

Tradeoffs PHASE 22B:

- El schema y las migraciones son mas explicitos y seguros, pero hacen la entrada custom mas estricta.
- El soporte YAML sigue siendo deliberadamente liviano; cubre manifests reales simples, no YAML arbitrario.
- El seccionado mejora retrieval y trazabilidad, pero sigue siendo heuristico y no entiende estructura semantica profunda.
- El baseline Markdown v2 es mucho mas legible, aunque sigue siendo un reporte textual y no una UI interactiva.
- La salida tipo CI es compacta y util, pero por ahora comunica fallos via payload/codigos y no via exit codes diferenciados.
- `average_wis` baja levemente frente a PHASE 22A (`0.7262` -> `0.7257`) por dos casos nuevos y validaciones mas exigentes.

Pendiente para PHASE 23A:

- Agregar migraciones reales cuando aparezca `fixture_schema_version` o `manifest_schema_version` `1.1.0`.
- Afinar el parser YAML solo si llegan manifests mas complejos que justifiquen ampliar el shape soportado.
- Permitir seccionado configurable por fuente o por patron de path, no solo con un switch global `--section-aware`.
- Hacer que `smoke-study-fixture` pueda devolver exit codes no cero por taxonomia, ademas del resumen JSON tipo CI.
- Enriquecer baseline Markdown v2 con tablas de diffs mas compactas y enlaces a reportes Markdown persistidos de `ask`.
- Preparar `curated_router_study_small` como smoke candidato de CI automatizada por defecto.
