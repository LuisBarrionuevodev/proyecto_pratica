# V1.1-OFICIOS-RESULTADOS.0 — Relevamiento de resultados y estadísticas

**Tipo:** relevamiento (sin cambios de código productivo, datos, migraciones, configuración ni históricos).
**Fecha:** 2026-11-30.
**Escritura realizada:** solo este documento.

**Criterio de aceptación (respuesta breve):** Hoy el inspector elige **Sí / No** (`CUMPLE` / `NO_CUMPLE`) y, si elige No, puede colgar una **contraproducencia**. Eso no coincide con las cuatro respuestas pedidas. El oficio “activo o cerrado” vive en `iniciador_ruta.estado_iniciador`, no en la tabla `oficio`. **`NO_CUMPLE` sin contra cierra** el circuito (`CUMPLIDO`, visita `REALIZADO`) y **sí entra** a ratificaciones y a kilos ratificados. **«NO SE RATIFICÓ»** y **«NO PAGÓ TODAVÍA EL DECOMISO»** son contras de catálogo: visita **`NO_REALIZADO`**, reencola a pendientes, **no** suman ratificación ni kilos, y **no** cuentan como actuación realizada. La regla pedida («No trámites» = visita realizada + oficio sigue; kilos solo si «Sí») **exige un resultado nuevo**, no un cambio de etiqueta. Los históricos **no** se pueden reinterpretar en masa: el software trata «NO SE RATIFICÓ» como no realizada, no como levantamiento. El levantamiento actual es `NO_CUMPLE` sin contra.

---

## Vocabulario (para no mezclar capas)

| Lo que ve / pide el negocio | Lo que hay en código |
|-----------------------------|----------------------|
| Oficio activo / pendiente / cerrado | `IniciadorRuta.estado_iniciador` (`PENDIENTE`, `PLANIFICADO`, `CUMPLIDO`, `CERRADO_NO_EXISTE_LOCAL`, …). La tabla `oficio` no tiene estado de circuito. |
| Actuación realizada | `RutaItem.estado_ejecucion == REALIZADO` (y `FINALIZADO`) en ruta `PUBLICADA`, más cargas manuales sin ítem propio. |
| Ratificación (KPI) | Conteos de esas visitas cuyo iniciador/tipo es `RATIFICACION_*_OFICIO`. **No** filtra `CUMPLE`. |
| Kilos del decomiso original | `Decomiso.cantidad` de la actuación que labró el acta de decomiso (`mercaderia_decomisada_kg`). |
| Kilos ratificados | Mismos kilos del **ancla**, imputados a la **primera** visita `REALIZADO` de ratificación de decomiso. **No** filtra `CUMPLE`. |
| «No cumple con contraprocedencia» | Select de `catalog_contraproducencia` bajo No (Completar) o tercera opción (Editar). |

---

## 1. Matriz del comportamiento **actual**

Textos persistidos (canónicos):

- Resultado: enum `CUMPLE` | `NO_CUMPLE` (`actuaciones.resultado_cumplimiento_oficio`).
- Contras de oficio: `NO SE RATIFICÓ`, `NO PAGÓ TODAVÍA EL DECOMISO` (`completar_trabajo_contraproducencia.py`, catálogo, `CONTRAPRODUCCENCIAS_CANONICAS`).

### 1.1 Completar trabajo (canal principal)

UI (`CompletarTrabajoModal.tsx`): **¿Dio cumplimiento?** con `OFICIO_CUMPLE_OPTS` = `Sí` → `CUMPLE`, `No` → `NO_CUMPLE`. Si No, contra **opcional** filtrada por subtipo.

Al enviar (`handleSubmit`): si No **y** hay contra, **solo** manda `contraproducencia` (sin `resultado_cumplimiento_oficio`). Si No **sin** contra, manda `NO_CUMPLE`. El schema **prohíbe** mandar ambos (`test_schema_rechaza_resultado_con_contraproducencia`).

Helper en pantalla: *«Si no elegís ninguna, el caso vuelve a pendientes por no cumplimiento.»* **Eso no es lo que hace el backend.** `NO_CUMPLE` simple **cierra** (`test_no_cumple_simple_cierra_iniciador_cumplido`).

| Elección del inspector | Valor enviado | Oficio (iniciador) | Visita | Actuación realizada (KPI) | Ratificación KPI | Kilos ratificados |
|------------------------|---------------|--------------------|--------|---------------------------|------------------|-------------------|
| Sí | `CUMPLE` | `CUMPLIDO` (sale de pendientes) | `REALIZADO` | Sí | Sí (cualquier REALIZADO del tipo) | Sí, si hay decomiso en el **ancla** y es la primera visita REALIZADO de ratificación de decomiso |
| No, sin contra | `NO_CUMPLE` | `CUMPLIDO` | `REALIZADO` | Sí | **Sí (hoy)** | **Sí (hoy),** misma regla de primera visita — no mira el resultado |
| No + `NO PAGÓ TODAVÍA EL DECOMISO` | solo esa contra | `PENDIENTE`, prioridad ≥ 5 | `NO_REALIZADO` | No (va a No realizadas / bucket **Otras**) | No | No |
| No + `NO SE RATIFICÓ` (solo si tipo clausura) | solo esa contra | `PENDIENTE`, prioridad ≥ 5 | `NO_REALIZADO` | No (No realizadas / bucket **No se ratificó**) | No | No |
| No + LOCAL CERRADO / CLIMA / OTROS / … | esa contra | Reencola (`PENDIENTE`) o, si familia no existe local, `CERRADO_NO_EXISTE_LOCAL` | `NO_REALIZADO` (salvo NO PERMITE con comprobación completa → `REALIZADO`+`CUMPLIDO`) | Según fila anterior | No, salvo NO PERMITE con acta | No, salvo esa excepción REALIZADO |
| No + NO PERMITE INSPECCION **sin** acta | contra | Reencola | `NO_REALIZADO` | No | No | No |
| No + NO PERMITE **con** comprobación | contra | `CUMPLIDO` | `REALIZADO` | Sí | Sí si el tipo es ratificación | Posible si decomiso ancla (no es el caso de uso) |

`getContraproducenciaUxHint` **no** marca reingreso para «NO SE RATIFICÓ» ni «NO PAGÓ…». El backend **sí** las reencola (`STORED_REINGRESO_ALTA`). El inspector no ve el aviso de «vuelve a pendientes» en esas dos.

### 1.2 Editar actuación (Mis trabajos / Gestión)

`ReinspeccionOficioResultadoFields.tsx`: **¿Dio cumplimiento?** con tres valores de UI (`cumplimientoUi`):

- `CUMPLE` → «Sí (cumple)»
- `NO_CUMPLE` → «No (no cumple)»
- `CONTRAPRODUCENCIA` → «No cumple — con contraproducencia» + select de contra

Corrección sucia dispara el flujo de corrección de cierre de oficio (`ActuacionDetalleDialog` + `test_corregir_cierre_oficio.py`). `canEditResultadoOperativo` en modos `ratificacion` / `reinspeccion_oficio` / `verificar_informar`.

Lectura: `Resultado de cumplimiento` muestra el enum crudo (`CUMPLE` / `NO_CUMPLE`). La contra se ve en el campo contraproducencia, no como frase de resultado.

### 1.3 Cargar actuación

No hay campo `resultado_cumplimiento_oficio`. Tipo de actuación + **todo** el catálogo de contras (incluye las dos de oficio). Una ratificación cargada a mano:

- Sin contra: entra al KPI de actuaciones realizadas **manuales**; **no** entra a `kilos_ratificados` (el KPI excluye canal manual).
- `ratificaciones_*_realizadas` salen de cierres de **ruta** por `tipo_iniciador`, no de la grilla de carga.

Cargar y Completar **no** comparten reglas.

### 1.4 Gestión / recorrido de oficios (comprobación)

Bandeja y detalle leen `resultado_cumplimiento_oficio` y `estado_iniciador`. Humanizan `CUMPLE`/`NO_CUMPLE` como Cumple / No cumple. Un `NO_CUMPLE` con iniciador `CUMPLIDO` aparece como circuito cerrado. Las contras de ratificación no tienen etiqueta propia ahí: el recorrido ve sobre todo el enum y el estado del iniciador.

Pendientes de reinspección por oficio: iniciador `PENDIENTE` (y filtros de bandeja). Tras «NO PAGÓ…» / «NO SE RATIFICÓ» el caso **vuelve** a esa cola.

### 1.5 Roles

Inspector del **grupo de ruta**: Completar. Inspector con asignación a la actuación: Editar según `ui_policy` / self-service. Admin: Gestión y corrección de cierre. El resultado no tiene un permiso aparte: viaja con el cierre o el PUT de actuación.

---

## 2. Matriz del comportamiento **solicitado**

### 2.1 Ratificación de decomiso — «¿Se dio cumplimiento?»

| Resultado pedido | Oficio | Actuación realizada | Ratificación + kilos ratificados |
|------------------|--------|---------------------|----------------------------------|
| **Sí, se dio cumplimiento** | Cierra (`CUMPLIDO`) | Sí | Sí (kilos del **ancla**, no tocar el decomiso original) |
| **No: no realizó los trámites… para retirar la mercadería** | Activo / vuelve a pendientes | Sí | No |
| **No: la mercadería no se encontraba en el local** | Cierra, no vuelve | Sí | No |
| **No cumple con contraprocedencia** (resto del catálogo actual, **sin** «No pagó el decomiso») | La consecuencia **operativa actual** de cada contra | Sí (pedido) | No, porque no es «Sí» |

Hoy «No pagó el decomiso» = `NO PAGÓ TODAVÍA EL DECOMISO` (contra, no realizada, reencola). Debe **dejar de ofrecerse** en cargas nuevas y sustituirse por el segundo renglón, **en el select principal**, no abajo.

**Regla de kilos:** `mercaderia_decomisada_kg` no se descuenta. `kilos_ratificados` solo si el resultado es Sí.

### 2.2 Ratificación de clausura

| Resultado pedido | Oficio | Actuación realizada | Ratificación de clausura |
|------------------|--------|---------------------|--------------------------|
| **Sí, se dio cumplimiento** | Cierre actual (`CUMPLIDO`) | Sí | Verificar: hoy el KPI cuenta todo REALIZADO; el pedido es mantener el tratamiento de «Sí» (cuenta). |
| **No: se presentó el levantamiento de clausura** | Cierra, no vuelve (igual que el `NO_CUMPLE` **simple** de hoy) | Sí | **No** cuenta como ratificación |
| **No cumple con contraprocedencia** | Consecuencia actual por contra | Relevar: hoy casi todas son **no** realizadas | No cambiar stats por suposición: hoy van a No realizadas, no al KPI de ratificación |

Dejar de ofrecer **«No se ratificó»** (`NO SE RATIFICÓ`) en cargas nuevas. Sigue existiendo en catálogo/DB para leer históricos.

---

## 3. Diferencias operativas y estadísticas

### 3.1 Huecos de producto (no son solo copy)

1. **No existen** los textos «no realizó los trámites…» ni «la mercadería no se encontraba en el local». Tampoco hay valor de enum para ellos.
2. **«Visita realizada + oficio otra vez pendiente»** no existe. Hoy: contra ⇒ `NO_REALIZADO` + reencola; resultado sin contra ⇒ `REALIZADO` + `CUMPLIDO`. El «No trámites» pedido es la **combinación nueva**.
3. **`NO_CUMPLE` simple (clausura)** ya cierra y cuenta visita realizada, **pero también cuenta como ratificación de clausura y no se distingue de un decomiso No**. Encaja con «levantamiento» en oficio; **no** encaja con el KPI pedido.
4. **«NO SE RATIFICÓ»** en código = no realizada + reencola. El alias histórico que Luis quiere («porque se presentó el levantamiento») es **otro** hecho (cierre + realizada). **No está demostrado** que todos los registros viejos signifiquen levantamiento; el programa los trata como reingreso.
5. Helper de Completar vs backend: No sin contra **no** vuelve a pendientes.
6. KPI `ratificaciones_*` y `kilos_ratificados` **no miran** `CUMPLE`. Un `NO_CUMPLE` de decomiso **suma kilos** si es la primera visita REALIZADO.

### 3.2 Cómo cuenta hoy vs cómo debería (ejemplos)

Escenario: decomiso ancla 12,4 kg en agosto; visita de ratificación en noviembre.

| Resultado en noviembre | Hoy: actuaciones realizadas | Hoy: ratif. decomiso | Hoy: kg ratificados | Hoy: kg decomiso original (ago) | Pedido: actuaciones | Pedido: ratif. + kg ratif. |
|------------------------|----------------------------|----------------------|---------------------|---------------------------------|---------------------|----------------------------|
| Sí / `CUMPLE` | +1 nov | +1 | +12,4 en nov | sin cambio | +1 | +1 y +12,4 |
| No sin contra / `NO_CUMPLE` | +1 | **+1** | **+12,4** | sin cambio | +1 | **0 y 0 kg** (si se usa como «mercadería no estaba» o levantamiento) |
| No + «NO PAGÓ…» | 0 (no realizada) | 0 | 0 | sin cambio | **+1** | 0 |
| Segunda visita REALIZADO al mismo decomiso | +1 | +1 | 0 (ya imputó la primera) | sin cambio | +1 | 0 kg (sigue una sola imputación) |

Clausura `NO_CUMPLE` (levantamiento): hoy **+1 ratificación de clausura**. Pedido: **0**.

«NO SE RATIFICÓ»: hoy no realizada + columna Dashboard «No se ratificó». Pedido para **nuevas** cargas: no ofrecerla. Históricos: ver §5.

Contras clásicas (local cerrado, clima): pedido dice que la visita **cuente como actuación realizada**. Hoy **no** cuentan. Eso es un cambio de definición de «realizada» para todo el bloque contrap, o solo para ratificación. **Decisión abierta.**

### 3.3 Dónde están «No se ratificó» y «No pagó…»

| Superficie | «NO SE RATIFICÓ» | «NO PAGÓ TODAVÍA EL DECOMISO» |
|------------|------------------|--------------------------------|
| Catálogo DB / seed | Sí | Sí |
| Completar, tipo clausura | Sí (bajo No) | Filtrada |
| Completar, tipo decomiso | Filtrada | Sí (bajo No) |
| Completar, reinspección oficio genérica + subtipo | Igual filtro por `tipo_actuacion` | Igual |
| Editar (misma lista de contras) | Sí si subtipo clausura | Sí si subtipo decomiso |
| Cargar actuación | Todo el catálogo, sin filtro | Todo el catálogo |
| Dashboard No realizadas / Productividad / Excel / PDF | Bucket y columna «No se ratificó» | Entra en **Otras** (no tiene columna propia) |
| Tests | `test_no_se_ratifico_reencola_iniciador` | `test_no_pago_decomiso_reencola_iniciador` |

Efecto actual de «NO SE RATIFICÓ»: `estado_ejecucion=NO_REALIZADO`, iniciador `PENDIENTE`, `motivo_no_realizado=OTRO`, no hay `resultado_cumplimiento_oficio`. Quitarla del select **no** cambia filas viejas. Si se deja de ofrecer y no hay equivalente de «levantamiento» distinto de `NO_CUMPLE`, el inspector de clausura usará Sí, No (`NO_CUMPLE`) o otras contras.

---

## 4. Archivos, endpoints, enums y consultas

### Persistencia

- `actuaciones.resultado_cumplimiento_oficio` — enum MySQL `resultado_cumplimiento_oficio_enum` (`CUMPLE`, `NO_CUMPLE`). Ampliar valores **requiere migración**.
- `actuaciones.contraproducencia` — string alineado a `catalog_contraproducencia`.
- `iniciador_ruta.estado_iniciador`, `prioridad`, `fecha_origen`.
- `ruta_item.estado_ejecucion`, `motivo_no_realizado`.
- `decomiso.cantidad` + `decomiso.actuacion_id` (ancla vs visita).

### Cierre / corrección

- `POST /actuaciones/completar-trabajo/cerrar/<ruta_item_id>` — `completar_trabajo_cierre_service.py`, schema `completar_trabajo_cierre_completo_in.py`.
- `reencolar_iniciador_si_oficio_no_cumple`, `aplicar_reencolado_iniciador`.
- PUT actuación + corrección de oficio (`test_corregir_cierre_oficio.py`).

### UI

- Completar: `CompletarTrabajoModal.tsx`, `completarTrabajoReinspeccionOficioUi.ts`, `contraproducenciasPorTipoIniciador.ts`, `buildCompletarTrabajoCierreBody.ts`.
- Editar: `ReinspeccionOficioResultadoFields.tsx`, `ActuacionDetalleDialog.tsx`, `actuacionEditRules.ts`.
- Cargar: `dropdownOptions.ts` (catálogo crudo).

### Indicadores / export

- `indicadores_ejecutivo_service.py` — `actuaciones_realizadas`, `ratificaciones_*`, `mercaderia_decomisada_kg`, `kilos_ratificados`.
- `sum_kilos_ratificados` / `_query_cierres_ratificacion_decomiso_con_ancla` — sin filtro de resultado.
- `visitas_realizadas_por_tipo_iniciador`.
- `contraproducencia_indicador_buckets.py` — `no_se_ratifico`.
- Dashboard: `DashboardProductividadSection.tsx`, `dashboardPdfMappers.ts`, `exportExcelDashboard.ts`, `buildDashboardExportPayload.ts`.

### Lectura histórica / documentos

- Presenters de actuación y comprobación: enum crudo o «Cumple/No cumple».
- PDFs/Excel de dashboard: columna «No se ratificó».
- No hay snapshot aparte del valor en `actuaciones`; un UPDATE posterior cambia lo que muestra Gestión. Actas/PDF ya emitidos **no** se regeneran solos.

---

## 5. Históricos: viabilidad de corrección manual (sin tocar datos en este ticket)

Interpretación deseada por Luis:

- Clausura: «No se ratificó» → «No se ratificó porque se presentó el levantamiento de clausura».
- Decomiso: «No pagó el decomiso» → «No realizó los trámites…».

**Verificación de significado en código:** no coincide del todo.

| Valor guardado | Significado **en el sistema** | Significado **deseado** | ¿Se puede afirmar que todos los casos históricos son el deseado? |
|----------------|------------------------------|-------------------------|------------------------------------------------------------------|
| `NO SE RATIFICÓ` | No realizada + reencola | Levantamiento (cerrar, realizada, no ratificar) | **No.** El código y los tests lo tratan como reingreso. Puede haber mezclado «no pude ratificar, volver» con «presentó levantamiento». El levantamiento operativo actual es `NO_CUMPLE` sin contra. |
| `NO PAGÓ TODAVÍA EL DECOMISO` | No realizada + reencola | Visita realizada + oficio sigue + no ratificar/kilos | **Parcial.** La parte «sigue pendiente» sí. La parte «actuación realizada» **no**. |

**No convertir en masa.** Riesgos si se reescribe el string o se pasa a `NO_CUMPLE`:

- Oficio: una fila ya reencolada podría cerrarse o al revés; hay que reejecutar lógica de iniciador, no solo el texto.
- Pendientes: podría desaparecer o reaparecer un iniciador.
- Vínculos: `actuacion_id` del ítem, ancla del oficio, actas: no se borran al cambiar contra, pero una corrección de cierre puede quitar actas si el usuario las limpia.
- Auditoría: `updated_at` / user de edición; no hay bitácora de «resultado de oficio» aparte.
- Estadísticas: pasar de `NO_REALIZADO` a `REALIZADO` **aumenta** actuaciones y, **hoy**, ratificaciones y kilos (hasta que el KPI filtre `CUMPLE`).
- Documentos ya emitidos: el valor nuevo se verá en Gestión; el papel viejo no cambia.

**¿Se puede corregir a mano desde la interfaz?** En Editar, con `canEditResultadoOperativo`, sí se puede cambiar resultado/contra y disparar corrección de oficio (admin / reglas de edición). El inspector self-service puede estar limitado. Completar no reabre un ítem ya `FINALIZADO` salvo evidencias. **No hay pantalla de «alias histórico».** Un admin podría editar; no es un flujo de Luis-lote.

**Propuesta de lectura sin reescribir:** mantener el valor persistido; en UI/export mostrar etiqueta nueva **solo como display** (`NO SE RATIFICÓ` → texto largo; `NO PAGÓ…` → trámites), con nota de que el estado operativo **sigue siendo el grabado**. Luis revisa casos puntuales después.

---

## 6. Migración y compatibilidad

| Cambio | ¿Migración de schema? | Notas |
|--------|------------------------|--------|
| Solo ocultar las dos contras del select nuevo | No | `filtrarContraproducencias…` + merge de `valorGuardado` (ya conserva legacy). Cargar actuación seguiría ofreciéndolas hasta igualar el filtro. |
| Nuevos resultados principales | **Sí**, si van al enum `resultado_cumplimiento_oficio` (hoy 2 valores). Alternativa: nuevos nombres de catálogo + **nuevo bucket** «REALIZADO + reencola» sin tocar el enum. | Clientes viejos: Pydantic rechaza valores de resultado desconocidos (`OTRO` ya 422). |
| KPI solo `CUMPLE` | No de schema | Cambio de consulta. Históricos `NO_CUMPLE` **dejarían de contar** como ratificación (alineado al pedido de levantamiento). Kilos de un `NO_CUMPLE` REALIZADO **dejarían de sumar**. |
| Backfill de strings | No obligatorio; **no recomendado** | Ver §5. |

**Despliegue:** si el frontend manda un código nuevo y el backend viejo no lo conoce → 422, el trabajo no se cierra. Orden: backend (aceptar + reglas) y después frontend, o juntos. Formularios abiertos: Completar valida en cliente `CUMPLE`/`NO_CUMPLE`; un modal viejo no enviará los textos nuevos.

**Revertir:** reexponer las contras en el select; restaurar consultas de KPI. Filas nuevas con códigos nuevos quedarían ilegibles en UI vieja → hay que mapear lectura (como ya se hace con legacy en el filtro).

No hace falta migración **solo** para dejar de ofrecer opciones, sí para guardar resultados nuevos de forma inequívoca.

---

## 7. Pruebas ejecutadas y plan

### Ejecutadas aquí

Lectura de código y tests existentes (`test_completar_trabajo_stab4`, `test_resultado_cumplimiento_oficio_completar_trabajo`, `test_indicadores_kilos_ratificados`, `test_indicadores_realizadas_base`, filtros de contra). **Ninguna** escritura en oficios, actas ni producción.

### Matriz pendiente (base de prueba)

Para cada resultado (Sí, No trámites, No mercadería, cada contra vigente, históricos de las dos etiquetas viejas), en Completar / Cargar / Editar, inspector y no autorizado:

1. Opción visible y valor HTTP/DB.
2. `estado_iniciador` y presencia en pendientes de oficio / planificación.
3. `estado_ejecucion` y KPI actuaciones realizadas.
4. `ratificaciones_decomiso_realizadas` / `ratificaciones_clausura_realizadas`.
5. `Decomiso.cantidad` del ancla intacto; `kilos_ratificados` solo si Sí.
6. Reabrir detalle/listado/historial: texto mostrado vs valor crudo.
7. Contras (local cerrado, clima, no existe, no permite ± acta): oficio y realizada según tabla actual, salvo decisión de Luis de contarlas como realizadas.
8. Completar vs Editar vs Cargar (Cargar hoy no tiene Sí/No).
9. Un segundo inspector no autorizado: 403. Corrección de cierre: no duplicar iniciador ni actas.

Regresión: Translate, fotos Completar, Verificar e informar (no usa `resultado_cumplimiento_oficio`).

---

## 8. Decisiones abiertas y etapas

### Decisiones para Luis

1. **«No trámites»** = ¿visita `REALIZADO` y el mismo iniciador vuelve a `PENDIENTE`? (Hoy imposible sin código nuevo.)
2. **Contras restantes** (local cerrado, clima, …): ¿pasan a contar como actuación realizada, o se mantiene no realizada?
3. **KPI `ratificaciones_*`:** ¿solo `CUMPLE` de ahora en más, también hacia atrás en el tablero?
4. **Históricos `NO SE RATIFICÓ`:** ¿solo alias visual, o Luis los corrige a mano uno a uno? **No** conversión automática.
5. **Cargar actuación:** ¿mismo select de resultados o se deja fuera (sin circuito de oficio)?
6. **Texto del helper** de Completar (hoy contradictorio): alinearlo cuando exista la regla nueva.

### Etapas (no implementar en este ticket)

Separar **solo UI** de **reglas** y **estadísticas deja el sistema mentiroso**:

- UI que mapea «No trámites» a `NO PAGÓ…` → sigue siendo no realizada.
- UI que mapea «No trámites» a `NO_CUMPLE` → **cierra** el oficio.
- Stats `CUMPLE`-only sin UI nueva → el No de levantamiento deja de inflar ratificación (bien) pero decomiso No actual también deja de sumar kilos (hay que confirmar que ese No nunca fue un Sí).

**Etapa A — Lectura y ocultar opciones (bajo riesgo, sin migración):** no ofrecer «NO SE RATIFICÓ» ni «NO PAGÓ…» en Completar/Editar **nuevos**; conservar valor guardado en el select; alias de display. Cargar: mismo filtro o decisión 5. No cambia oficios ni KPI.

**Etapa B — Contrato de resultados (backend + frontend, probable migración de enum o catálogo + bucket REALIZADO/reencola):** Sí / No trámites / No mercadería (decomiso) / No levantamiento (clausura) / contra. Un release. Tests de la matriz §7.

**Etapa C — Estadísticas:** `ratificaciones_*` y `kilos_ratificados` solo con resultado Sí (`CUMPLE` o el código nuevo equivalente). No tocar `mercaderia_decomisada_kg`. Documentar el quiebre respecto de `NO_CUMPLE` históricos REALIZADO.

A y C sin B: incompleto. B sin C: el «No trámites» REALIZADO **empezaría a contar como ratificación y kilos**. **B y C juntos.**

---

## Respuesta al criterio de aceptación

**¿Qué debe cambiar para cerrar o mantener el oficio, contar la actuación y sumar ratificación/kilos solo cuando corresponda, sin alterar históricos?**

1. **Dejar de usar las dos contras como resultados de negocio** en cargas nuevas; no borrarlas de DB.
2. **Introducir resultados principales** con reglas propias: Sí cierra y ratifica; «trámites» realiza y reencola; «mercadería no estaba» / levantamiento realizan y cierran **sin** ratificar ni sumar kilos.
3. **Filtrar indicadores** de ratificación y kilos ratificados por ese Sí; no reescribir `Decomiso` del ancla.
4. **No migrar automáticamente** «NO SE RATIFICÓ» ni «NO PAGÓ…»: el significado en código no es el alias de Luis. Mostrarlos, permitir corrección manual en Editar, y no tocar papeles ya emitidos.

Hasta que existan B+C, cambiar solo las etiquetas **no** cumple la regla de kilos ni la de «actuación realizada».
