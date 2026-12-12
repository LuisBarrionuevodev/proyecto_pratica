# Relevamientos — protección de carga y continuidad operativa (relevamiento + diseño)

Estado: **investigación y diseño**. No se modificó código, esquema, configuración ni datos.
Fecha: 2026-12-12. Fuente: lectura del repositorio (backend Flask/SQLAlchemy, frontend React) y de sus tests.

Leyenda de evidencia usada en todo el documento:

- **[C]** comprobado leyendo el código (con archivo y líneas).
- **[T]** cubierto por un test existente (se nombra el test).
- **[I]** inferido (consecuencia de cómo se conectan las piezas; no hay test que lo pruebe).
- **[QA]** requiere prueba manual o en entorno aislado.

---

## 1. Resumen ejecutivo

1. **Las filas sin enviar viven solo en `sessionStorage` de la pestaña.** Sobreviven a una recarga, no a cerrar la pestaña, el navegador ni reiniciar el dispositivo. No hay idempotencia: si la respuesta del envío se pierde, el operador no sabe qué filas quedaron guardadas. Además, un error de base en una fila del lote devuelve 500 para todo el lote **aunque las filas anteriores ya se hayan guardado** (el alta hace `commit` por fila).
2. **No existe una identidad estable de "local relevado".** Cada carga crea un `relevamiento` y un `iniciador_ruta` nuevos. Un cambio de rubro o de nombre en la misma dirección se trata como otro establecimiento y genera **otra tarea**. La ficha `establecimiento_operativo` no sirve como identidad para relevamientos: es 1:1 con `domicilio` y exige contribuyente.
3. **No hay ninguna regla de "tres meses desde la última visita".** Toda carga que pase la unicidad mensual genera una tarea nueva, aunque el local se haya inspeccionado la semana anterior.
4. **Relevamiento y reinspección pueden estar pendientes a la vez para el mismo domicilio.** Ningún servicio cruza los dos tipos de iniciador. El viejo relevamiento no "reaparece" después de una reinspección (el reencolado solo toca el iniciador del ítem cerrado), pero si estaba pendiente sigue pendiente.
5. **La fecha guardada es la de la transcripción**, no la del recorrido. La grilla no tiene columna de fecha y el lote usa `date.today()` del servidor.
6. **Una corrección de dirección del inspector no siempre se traslada al relevamiento.** Solo pasa con el resultado "DIRECCIÓN INCORRECTA". En un cierre normal con la dirección corregida, el relevamiento conserva la dirección vieja y la próxima carga en la dirección correcta crea otra identidad.
7. **El turno y "está abierto" del relevamiento no llegan a planificación.** `iniciador_ruta.turno_sugerido` existe pero nadie lo escribe. "Local cerrado" es un resultado de visita que reencola la tarea sin tocar el turno.

**Solución más chica recomendada**, en cuatro partes independientes:

| Parte | Qué agrega | Migración |
|---|---|---|
| 1. Borradores y envío | `localStorage` por usuario, clave de idempotencia por fila, fecha de planilla explícita, referencia del último confirmado | Una columna nula con índice único en `relevamiento` |
| 2. Identidad y datos vigentes | Tabla chica `local_relevado` + FK nula desde `relevamiento` e `iniciador_ruta` | Sí (tabla nueva + 2 columnas) |
| 3. Continuidad de tareas | Regla de última visita y tres meses; absorción del relevamiento por reinspección | Usa la parte 2; sin tablas extra |
| 4. Turnos en el mapa | Indicador TM/TT calculado al leer | No |

Cada parte se divide en tickets chicos (sección 8). Las partes 2 y 3 necesitan decisiones de Luis antes de empezar (sección 9).

---

## 2. Mapa del flujo actual

```mermaid
flowchart TD
  P[Planilla de papel] --> G[Grilla Cargar relevamientos\nsessionStorage por pestaña]
  G -->|validate-batch| V[Validación grid\nfecha = hoy del lote\nunicidad lote en memoria + DB mensual]
  V -->|commit-batch| C[crear_relevamiento_desde_payload\ncommit por fila]
  C --> R[(relevamiento)]
  C --> D[(domicilio\nreusa por calle+numero exactos\no COW)]
  C --> I[(iniciador_ruta RELEVAMIENTO\nPENDIENTE prioridad 1)]
  I --> M[Mapa planificación M4\nsolo PENDIENTE]
  M --> RI[ruta_item ASIGNADO\niniciador PLANIFICADO]
  RI -->|publicar| A[(actuaciones mínima)\niniciador EN_EJECUCION]
  A -->|Completar trabajo| X{Resultado}
  X -->|realizado| CU[iniciador CUMPLIDO]
  X -->|local cerrado / clima / otro| RE[reencolado: PENDIENTE\nprioridad 5, fecha_origen = hoy]
  X -->|no existe local| CN[CERRADO_NO_EXISTE_LOCAL]
  X -->|notificación| N[(notificacion)]
  N -->|vence, job sync| IR[iniciador REINSPECCION_NOTIFICACION\nPENDIENTE prioridad 3]
  IR --> M
  A -->|oficio| O[iniciador REINSPECCION_OFICIO]
  O --> M
```

Vínculos que importan para este ticket:

- `relevamiento.domicilio_id`, `iniciador_ruta.domicilio_id`, `actuaciones.domicilio_id` apuntan a filas de `domicilio`. Esas filas **no son únicas** y se bifurcan por copy-on-write (COW) cuando cambian rubro o contribuyente, o cuando la fila está compartida.
- El iniciador de reinspección toma el domicilio de la actuación de origen. No tiene relación con el iniciador del relevamiento.
- `notificacion` no tiene `domicilio_id`; se llega por `actuaciones.notificacion_id`.

---

## 3. Inventario del comportamiento actual (Paso A)

### 3.1 Carga en la grilla (frontend)

| Pieza | Dato | Dónde se guarda | Qué lo crea/cambia | Qué lo consume | Evidencia |
|---|---|---|---|---|---|
| Borradores | Filas sin `ID`, columnas Relevador, Calle, Número, Rubro, Nombre fantasía, Orientación, Turno, Está abierto + `relevadorIds` | `sessionStorage`, clave `digitaliza:relevamientos:draft:v3:{username}` | Debounce 300 ms y `pagehide` | Hidratación al montar | [C] `Frontend/src/Containers/CargarRelevamientos/utils/relevamientoDraftSessionStorage.ts:36-38,137-168`; [T] `relevamientoDraftSessionStorage.test.ts` |
| Fecha | No hay columna ni campo | — | — | — | [C] `config/columnDefinitions.ts:17-33`; [T] "ciclo serialize → read → buildInitial sin Fecha" |
| Doble clic | Bandera en memoria mientras el envío está en vuelo | `commitBatchInFlightRef` | `handleCommitBatch` | — | [C] `TablaCargarRelevamientosGlideStyled.tsx:358-365,445` |
| Resultado del envío | `ID` + `OK` por fila confirmada | Memoria; sale del draft al tener `ID` | `handleCommitBatch` | `syncRelevamientoDraftsAfterGridChange` | [C] `TablaCargarRelevamientosGlideStyled.tsx:409-439`; [T] "éxito parcial: solo queda la fila no guardada" |
| Último confirmado | No existe | — | — | — | [C] búsqueda sin resultados |

### 3.2 Validación y alta (backend)

| Pieza | Comportamiento | Evidencia |
|---|---|---|
| Lote en memoria | `InMemoryBatchStore` por proceso, TTL 6 h. Otro worker recrea el lote vacío (`ensure_for_request`). | [C] `Backend/app/domains/grid/services/batch_store.py:57-99` |
| Fecha del lote | `fecha_relevamiento_default = date.today()` al iniciar el lote; se usa si la fila no trae fecha. | [C] `batch_store.py:75-80`; `validate_service.py:57-69`; [T] `test_relevamiento_carga_sin_fecha_pr9_4.py` |
| Duplicado dentro del lote | Clave ubicación + rubro + nombre (+ ángulo en esquina) + mes/año, en memoria. | [C] `validate_service.py:181-223`; `relevamiento_dup_key.py:58-83`; [T] `test_relevamiento_batch_dup_store.py`, `test_pr94_batch_duplicado_interno_sin_fecha` |
| Duplicado contra la base | Activos, mismo `domicilio_id` + `rubro_id` + nombre normalizado (+ ángulo en esquina), **mismo mes y año**. El relevador no entra. | [C] `relevamiento_unicidad_service.py:1-9,216-281`; [T] `test_relevamiento_unicidad_pr7_5.py`, `_pr7_6.py`, `_pr9_1.py`, `_f3_2.py` |
| Índice único en base | No hay. | [C] `Backend/app/models/relevamiento.py` (sin `UniqueConstraint`) |
| Alta | Crea `relevamiento`, sincroniza relevadores, crea iniciador, `db.session.commit()` **por fila**. No asigna `created_by_user_id` al relevamiento (sí al iniciador). | [C] `relevamientos/services/create_service.py:140-162` |
| Commit del lote | Atrapa `DocumentoIdentidadError` y `ValueError` por fila. Cualquier otro error (p. ej. `IntegrityError`) sale del bucle → 500, **con las filas anteriores ya confirmadas**. | [C] `Backend/app/domains/grid/routes/batch.py:170-212` |
| Idempotencia | No existe para relevamientos. Sí existe un patrón reutilizable en el cierre de Completar trabajo (tabla con índice único). | [C] búsqueda; `migrations/versions/x9y0z1a2b3c4_media_2b_cierre_idempotency.py` |

### 3.3 Domicilio e identidad

| Pieza | Comportamiento | Evidencia |
|---|---|---|
| `domicilio` | Sin índice único. Coordenadas en `domicilio_geocode`. | [C] `models/domicilio.py`; migración `05a3b9d35a32_sdsd.py:396-407` |
| Reuso al cargar | `filter_by(calle=strip, numero=strip)` sobre texto crudo; la normalización corre **después**. "San Martin" y "SAN MARTÍN" pueden dar filas distintas. | [C] `create_service.py:87-90`; `shared/services/domicilio_repo.py:7-36`; [I] diferencias de escritura |
| Copy-on-write | Se clona la fila si cambia rubro/contribuyente o si está compartida. | [C] `domicilio_update_service.py:34-183`; [T] `test_pr12_domicilio_contamination.py` |
| `establecimiento_operativo` | 1:1 con `domicilio` (`domicilio_id` único). Identidad lógica = documento del contribuyente + calle normalizada + número/esquina; **sin** rubro, nombre ni ángulo. Sin contribuyente no hay ficha. | [C] `models/establecimiento_operativo.py:16-22`; `establecimientos/utils/establecimiento_identidad_logica.py:4,28-55,76-95` |
| Fusión | Ningún camino fusiona fichas. La corrección de ficha devuelve 409 `FUSION_FICHA` (solo mismo contribuyente). | [C] `correccion_establecimiento_scope_service.py:219-248` |

### 3.4 Iniciadores y tareas

| Pieza | Comportamiento | Evidencia |
|---|---|---|
| Estados | `PENDIENTE`, `PLANIFICADO`, `EN_EJECUCION`, `CUMPLIDO`, `NO_REALIZADO_REPROGRAMAR` (sin uso), `CERRADO`, `CERRADO_NO_EXISTE_LOCAL`, `ANULADO`. Inactivos: `ANULADO`, `CERRADO`, `CERRADO_NO_EXISTE_LOCAL`. | [C] `models/iniciador_ruta.py:25-41`; `iniciador_policy_service.py:27-31` |
| Iniciador de relevamiento | Idempotente solo por `relevamiento_id`. No mira otros iniciadores del mismo domicilio. Prioridad 1. | [C] `relevamiento_iniciador_service.py:34-66` |
| Reinspección por notificación | Clave `notificacion_id`; la crea el job de sync al vencer. No mira relevamientos. | [C] `notificacion_iniciador_service.py:305-423,700-819`; [T] `test_notificacion_iniciador_policy.py`, `test_reinspeccion_iniciador_concurrencia.py` |
| Reinspección por oficio | Clave `oficio_id`. No mira relevamientos. | [C] `oficio_iniciador_service.py:38-79` |
| Cierre realizado | Ítem `FINALIZADO` + `REALIZADO`; iniciador `CUMPLIDO`. | [C] `completar_trabajo_cierre_service.py:658-683` |
| No existe local | Iniciador `CERRADO_NO_EXISTE_LOCAL` (cierre lógico). | [C] `completar_trabajo_cierre_service.py:684-691` |
| Local cerrado / clima / otro | Ítem `NO_REALIZADO`; reencolado: `PENDIENTE`, prioridad ≥ 5, `fecha_origen` = hoy (o fecha del acta si es posterior). | [C] `completar_trabajo_cierre_service.py:710-716`; `actuacion_reencolado_service.py:330-361`; [T] `test_hotfix_reencolado_planificacion.py` |
| No permite inspección | Con comprobación completa cuenta como realizado; si no, reencola. | [C] `completar_trabajo_cierre_service.py:692-709` |
| Edición del relevamiento | Solo si su iniciador está `PENDIENTE` (409 en otro caso). La fecha editada no se propaga al iniciador. La UI de gestión no manda fecha. | [C] `relevamientos/services/update_service.py:72,85-89`; `submitRelevamientoRow.ts:125-147` |

### 3.5 Visitas, turnos y mapa

| Pieza | Comportamiento | Evidencia |
|---|---|---|
| Visita realizada (definición usada en indicadores) | Ruta `PUBLICADA` + ítem `FINALIZADO` + `REALIZADO` + `actuacion_id` no nulo. | [C] `indicadores/services/indicadores_operativos_queries.py:1-12,250-260` |
| "Última actuación" | Solo en la ficha de establecimiento: última actuación de cualquier resultado, incluida una no realizada. | [C] `establecimiento_identidad_logica.py:241-250` |
| `relevamiento.turno_carga`, `esta_abierto` | Grilla, gestión y filtro. No llegan a planificación, pool ni mapa. | [C] `relevamiento_presenter.py:94-95`; búsqueda en `rutas_trabajo` sin resultados |
| `iniciador_ruta.turno_sugerido` | Existe, se filtra y se presenta, pero **ningún constructor lo asigna**. Excluido del payload mínimo de pins. | [C] constructores en relevamiento, denuncia, notificación y oficio; `ruta_presenters.py:646,697-717` |
| Pins del mapa | Uno por iniciador `PENDIENTE` agregable, color por prioridad. Popup: dirección, rubro, nombre, ángulo, tipo. | [C] `planificacion/utils/planificacionMapaPins.ts:5-9`; `PlanificacionMapaGeopuntoOperativaCard.tsx` |
| Cambio de turno | No hay reprogramación a otro turno. Solo un reset de UI al cambiar fecha/turno destino y el chequeo de ruta exacta del pool. | [C] `components/operRuta/AgregarARutaOperDialog.tsx`; [T] `test_oper_ruta_6g_asignacion_ruta_turno.py`, `operRuta6g.test.ts` |
| Rutas publicadas | Solo se completan o corrigen cierres; no se agregan ni quitan ítems. | [C] guardas `estado_ruta != "BORRADOR"` en `ruta_items_service.py:21` y servicios hermanos |

---

## 4. Casos completos (Paso B)

IDs y datos ficticios. "Hoy" = comportamiento actual; "Propuesto" = con el diseño de la sección 7.

**Caso 1 — Local nuevo, primera carga y primera inspección**

- Hoy: carga 02/03 (transcripta 05/03). Se crea `relevamiento` R1 (fecha **05/03**), domicilio D1, iniciador I1 `PENDIENTE`. Se planifica, se publica (actuación A1) y se cierra realizado: I1 `CUMPLIDO`. [C]
- Propuesto: R1 con fecha **02/03** (fecha de planilla). Se crea el local L1 (vigente = datos de R1) e I1 con `local_relevado_id = L1`. Al cerrar A1 realizado: `L1.ultima_visita = A1.fecha`.

**Caso 2 — Misma dirección, nueva planilla con otro rubro o nombre**

- Hoy: R2 en D1 con rubro distinto el mismo mes. La unicidad lo permite ("recambio de rubro"). Se crea un iniciador I2 nuevo → **otra tarea**. Si el rubro choca con el de D1, se bifurca D1' por COW. [C] [T] `test_pr76_numero_recambio_rubro_crea_iniciador_nuevo`
- Propuesto: se busca candidato en la dirección lógica. Con un solo local (L1) en una dirección de número → R2 se asocia a L1 y actualiza el rubro vigente si R2.fecha ≥ fecha vigente. Tarea nueva solo según la regla de la parte 3. Si cambian rubro **y** nombre, el operador elige "mismo local" o "otro negocio" (decisión D6).

**Caso 3 — Mismo local repetido en el mismo mes y en otro mes**

- Hoy: mismo mes, mismos rubro y nombre → bloqueado ("Ya existe un relevamiento activo…"). Otro mes → R3 + I3 nuevos, aunque I1 siga pendiente o se haya visitado ayer. [C] [T] PR9.1
- Propuesto: otro mes → R3 asociado a L1, datos vigentes actualizados, tarea solo si se cumplen los tres meses. Mismo mes → se mantiene el bloqueo actual hasta decidir D7.

**Caso 4 — Inspección con notificación y reinspección**

- Hoy: A1 con notificación N1 (vence 20/04). El job de sync crea I4 `REINSPECCION_NOTIFICACION`, prioridad 3, domicilio de A1. [C]
- Propuesto: igual, pero I4 hereda `local_relevado_id` del iniciador de A1 (I1 → L1).

**Caso 5 — Nuevo relevamiento con reinspección pendiente**

- Hoy: R5 en D1 (otro mes) crea I5 `RELEVAMIENTO` `PENDIENTE` junto a I4. Hay dos pins superpuestos. [I] (no hay test; ningún servicio cruza tipos)
- Propuesto: L1 tiene un iniciador activo (I4) → R5 actualiza los datos vigentes y **no crea tarea**.

**Caso 6 — Reinspección completada: ¿reaparece el relevamiento?**

- Hoy: el reencolado solo toca el iniciador del ítem cerrado. I1 `CUMPLIDO` no vuelve. Un I5 que estaba `PENDIENTE` **sigue pendiente**. [C] `actuacion_reencolado_service.py:330-361`; [I] para I5
- Propuesto: cuando nace I4, el I5 pendiente se cierra lógicamente (`CERRADO`, motivo `ABSORBIDO_POR_REINSPECCION`). Al completar I4 no hay nada que reaparezca.

**Caso 7 — Nuevo relevamiento antes y después de tres meses**

- Hoy: no hay regla. Cualquier mes nuevo crea tarea. [C] búsqueda de "meses", "90", "ultima_visita" sin resultados
- Propuesto: última visita A4 el 10/05. R7 con fecha 01/07 → solo datos vigentes. R7' con fecha 15/08 (≥ 10/08) → nueva tarea. Una planilla del 05/05 transcripta el 20/08 → no crea tarea y no pisa datos vigentes más nuevos.

**Caso 8 — Corrección de dirección y carga posterior**

- Hoy: I1 se cierra realizado con calle corregida → COW: actuación e iniciador apuntan a D2; **R1 queda en D1**. Una carga posterior en la dirección de D2 no ve a R1 y crea R8 + I8 como local nuevo. Solo con "DIRECCIÓN INCORRECTA" se mueve R1 a D2. [C] `completar_trabajo_cierre_service.py:89-157,330-424`; [T] `test_pr711_completar_trabajo_cambia_domicilio_relevamiento_intacto`
- Propuesto: el cierre actualiza `L1.domicilio_id = D2` (con auditoría). La carga posterior en D2 encuentra L1. Si D2 ya pertenece a otro local activo → conflicto registrado, sin fusión.

**Caso 9 — Dos negocios en una misma dirección**

- Hoy: número → mismo domicilio, distinto rubro o nombre → dos relevamientos y dos tareas. Esquina → varios permitidos, distinguidos por rubro + ángulo + nombre. [C] [T] `test_relevamiento_flujo_pr7_11.py` (esquina multirrubro)
- Propuesto: dos locales L9a y L9b en la misma dirección lógica. Una carga nueva con ambigüedad (dos candidatos, o sin ángulo en esquina) pide al operador elegir el local o "nuevo local". Nunca se fusiona automáticamente.

**Caso 10 — Local cerrado y siguiente planificación por turno**

- Hoy: ruta TM 12/06 → "LOCAL CERRADO" → ítem `NO_REALIZADO`, iniciador reencolado con prioridad 5 y fecha de hoy. No se registra ni sugiere turno. [C]
- Propuesto: el pin muestra "Sugerido TT (cerrado en TM el 12/06; abierto en TT según relevamiento del 02/03)". Es solo una indicación: no se asigna `turno_sugerido` automáticamente ni se tocan rutas.

---

## 5. Reglas confirmadas vs comportamiento actual

| # | Regla | Estado | Evidencia / comentario |
|---|---|---|---|
| 3.1.a | Conservar borradores ≥ 24 h al cerrar el navegador o reiniciar | **No cumple** | `sessionStorage` por pestaña [C] |
| 3.1.b | No borrar automáticamente a las 24 h | Cumple | No hay TTL [C] |
| 3.1.c | Recuperar primero los borradores | Cumple parcialmente | Se hidratan al montar, pero solo en la misma pestaña [C] |
| 3.1.d | Borrar cada borrador solo si su fila quedó guardada | Cumple parcialmente | Correcto con respuesta completa [T]; con 500 o respuesta perdida no se sabe qué quedó [C] |
| 3.1.e | Éxito parcial no borra fallidas | Cumple parcialmente | Sí por fila [T]; un 500 a mitad deja filas guardadas como pendientes [C] |
| 3.1.f | Respuesta perdida no duplica | Cumple parcialmente | La unicidad mensual bloquea el reintento exacto con error confuso; si el operador cambió rubro o nombre, crea otro [I] |
| 3.1.g | Cambios tras envío incierto no se descartan en silencio | No comprobado | No hay estado "incierto" [C]; [QA] |
| 3.1.h | Recuperar borradores en el cambio de versión | No cumple | v2→v3 descartó drafts [T] "draft v2 en key antigua no se rehidrata" |
| 3.2 | Referencia del último confirmado | No cumple | No existe [C] |
| 3.3.a | Nueva carga actualiza datos vigentes | No cumple | No hay datos vigentes por local; cada carga es un registro aislado [C] |
| 3.3.b | Cambio de rubro o nombre no crea otro local | **No cumple** | Crea relevamiento + iniciador nuevos [T] PR7.6 |
| 3.3.c | La carga repetida no modifica la dirección | Cumple parcialmente | No edita la fila existente, pero puede bifurcarla por COW [C] |
| 3.3.d | No reescribir histórico | Cumple | Actuaciones no se reescriben [C] |
| 3.3.e | Distinguir varios negocios en una dirección sin fusionar | Cumple parcialmente | Por rubro/nombre/ángulo; sin elección explícita [C] |
| 3.4 | Reactivar solo por relevamiento posterior ≥ 3 meses de la última visita | **No cumple** | No hay regla [C] |
| 3.4.b | Carga tardía anterior a la última visita no genera visita | No cumple | La tarea se crea igual [C] |
| 3.5.a | Sin relevamiento paralelo a una reinspección pendiente | **No cumple** | Ningún cruce entre tipos [C] |
| 3.5.b | No reaparece el relevamiento al completar la reinspección | Cumple parcialmente | No reaparece uno cumplido; uno pendiente sigue pendiente [C] [I] |
| 3.5.c | Tratamiento explícito en pool/ruta | No cumple | No hay [C] |
| 3.6.a | Corrección de dirección conserva continuidad | Cumple parcialmente | Solo con "DIRECCIÓN INCORRECTA" [C] [T] |
| 3.6.b | Si la dirección corregida existe, conflicto sin fusión | Cumple parcialmente | Ficha: 409 solo mismo contribuyente; Completar trabajo: reasigna a la fila existente sin aviso (`REASIGNAR_EXISTENTE`) [C] [I] |
| 3.7 | Indicación TM/TT en el mapa | No cumple | Turno y "abierto" no llegan al mapa [C] |
| — | Auditoría `created_by_user_id` en relevamiento | **No cumple** | El alta no lo asigna [C] `create_service.py:140-151` |

---

## 6. Huecos y riesgos (Paso D)

1. **Identidad por rubro o nombre.** La unicidad usa rubro + nombre como discriminadores, así que un cambio de rubro se lee como un local distinto. Es la causa directa de tareas duplicadas en el caso 2. [C] [T]
2. **Unicidad mensual frente a "actualizar".** Mismo mes y mismos datos → bloquea (no actualiza fecha, turno ni abierto). Otro mes → crea tarea. Las dos ramas contradicen 3.3 y 3.4. Ver decisión D7.
3. **Duplicados con claves de envío distintas.** Una clave de idempotencia evita el doble envío de **la misma fila**. Dos filas distintas del mismo local (dos operadores, dos planillas) solo se frenan con la regla de identidad (parte 2) y con un candado por dirección lógica.
4. **Carreras sin índice.** La unicidad mensual es un `SELECT` previo sin índice único: dos altas simultáneas pueden pasar. [I] [QA]
5. **Error de base en el lote.** Filas guardadas + 500 → el operador reintenta y recibe "ya existe", o cambia datos y duplica. [C]
6. **Reaparición de iniciadores.** El reencolado reescribe `fecha_origen` con la fecha de hoy. Después, el único rastro de la fecha original del recorrido es `relevamiento.fecha`. Cualquier regla de antigüedad debe leer `relevamiento.fecha` (o el local), nunca `fecha_origen`. [C]
7. **Correcciones de domicilio.** COW + cierre normal deja al relevamiento en la dirección vieja (caso 8). `REASIGNAR_EXISTENTE` puede mover una actuación a la fila de **otro contribuyente** con la misma calle y número sin avisar. [C] [I]
8. **Datos históricos insuficientes.** `relevamiento.fecha` histórica es, en la práctica, la fecha de transcripción. No hay `created_by_user_id`. Varias filas de `domicilio` por local. No se puede reconstruir la identidad con certeza.
9. **Cargas antiguas pisando información reciente.** Hoy no aplica porque no hay datos vigentes. Al introducirlos, se compara por fecha del recorrido.
10. **Carreras carga / asignación / cierre.** Una carga que lee "sin iniciador activo" mientras otro proceso publica o cierra puede crear una tarea de más. Se resuelve con bloqueo de fila del local (sección 7.3).
11. **Índice en memoria y evento `storage` no garantizan concurrencia.** El índice del lote es por proceso y caduca; el evento `storage` llega después de la escritura y no evita que dos pestañas se pisen. Solo un índice único en MySQL o un candado de base dan garantía entre workers.
12. **Índice único pendiente de reinspección.** El modelo menciona `uq_iniciador_ruta_reinsp_notif_vencida_key` pero no está aplicado (y la regla del proyecto dice no crearlo). La deduplicación de reinspecciones es por aplicación con `FOR UPDATE`. [C] `notificacion_iniciador_service.py:721`

---

## 7. Diseño técnico recomendado (Paso C + E)

### 7.1 Parte 1 — Protección de borradores y envío

**Almacenamiento.**

- `localStorage`, clave `digitaliza:relevamientos:draft:v4:{userId}`. Se usa el id de la sesión autenticada: un username editado no debe cambiar la clave.
- Alcance: usuario + perfil de navegador + dispositivo. Otro navegador, otro dispositivo o modo incógnito no comparten borradores.
- Por fila: `clientRowId`, `cargaKey` (UUID v4, ver abajo), `fields`, `relevadorIds`, `estadoEnvio` (`BORRADOR` | `ENVIANDO` | `INCIERTO` | `ERROR`), `editadoTrasIncierto`, `createdAt`, `updatedAt`.
- Por planilla (cabecera del borrador): `fechaPlanilla` (ver "Fecha").
- Sin vencimiento automático. Las 24 h son un mínimo garantizado por diseño, no un TTL. Opcional: aviso "borrador sin enviar desde hace N días".

**Límites reales del navegador** (se documentan en la UI de ayuda):

- Cuota de ~5 MB por origen. Un lote de planilla ocupa pocos KB.
- Incógnito: se borra al cerrar la ventana.
- Safari/iOS: puede borrar datos de sitios sin uso durante 7 días (ITP). Con uso diario no afecta. [QA]
- El usuario puede borrar datos del sitio; el dispositivo puede perderse.
- `localStorage` es síncrono y por origen: no hay transacciones entre pestañas.

**Fallo al guardar.**

- `setItem` dentro de `try`. Si falla (`QuotaExceededError` u otro error), no se borra la versión anterior, las filas se conservan en memoria y aparece un aviso persistente: "No se pudo guardar el borrador en este dispositivo. No cierres la pestaña hasta enviar."
- Se reintenta en la próxima edición y en `pagehide`.
- No hay fallback silencioso a `sessionStorage`.

**Recuperación de los borradores actuales (v3 → v4).**

- Al primer montaje con la versión nueva: leer `sessionStorage` v3 del mismo usuario, convertir cada fila (nuevo `cargaKey`, `fechaPlanilla` vacía → "fecha a confirmar"), escribir v4 y verificar con una lectura.
- Recién después se elimina v3. Si la escritura v4 falla, v3 queda intacta.
- Limitación: solo se recuperan drafts v3 de la pestaña que esté abierta al desplegar. Lo que ya se perdió al cerrar pestañas no se puede recuperar.

**Dos pestañas.**

- Recomendado: un solo editor por usuario y dispositivo con la Web Locks API (`navigator.locks.request("digitaliza-relevamientos-{userId}", { ifAvailable: true })`). La segunda pestaña abre en solo lectura con "La carga está abierta en otra pestaña" y un botón "Tomar control".
- Soporte: Chrome 69+, Safari 15.4+, Firefox 96+. [QA en los dispositivos reales]
- Sin Web Locks: arrendamiento en `localStorage` con latido. Es **mejor esfuerzo** y no es una garantía.
- El evento `storage` solo refresca la vista de solo lectura. No se presenta como control de concurrencia.

**Clave de envío (idempotencia).**

- `cargaKey` = UUID v4 generado en el navegador al primer contenido con sentido de la fila. No cambia con las ediciones. Una fila copiada o nueva recibe otra clave.
- Contrato: el payload `normalized` del commit (y del alta individual) agrega `carga_key`.
- Persistencia mínima: columna `relevamiento.carga_key VARCHAR(36) NULL` con **índice único**, más `carga_payload_digest CHAR(64) NULL` (SHA-256 del payload canónico).
  - MySQL permite varios `NULL` en un índice único: los registros existentes no necesitan backfill y siguen igual.
  - Una tabla aparte no aporta nada: hoy cada carga crea exactamente un `relevamiento`, y eso se mantiene en la parte 2.
- Alta con `carga_key`:
  1. `SELECT` por clave. Si existe y `created_by_user_id` = actor: digest igual → **replay** (mismo `persisted.id`, `ok: true`, `replay: true`); digest distinto → `ok: false`, código `CARGA_KEY_CONTENIDO_DISTINTO`, con el id ya guardado. Si es de otro usuario → error genérico sin datos.
  2. Si no existe: insertar relevamiento (con `created_by_user_id` desde el JWT, hoy faltante) + iniciador en la misma transacción.
  3. `IntegrityError` en `uq_relevamiento_carga_key` → rollback, releer y aplicar el punto 1. Así queda resuelto entre dos workers: lo serializa MySQL.
  4. La unicidad mensual corre solo en el alta real, nunca en el replay.
- Commit del lote: atrapar `IntegrityError`/`SQLAlchemyError` **por fila** (rollback de la sesión y resultado `ok: false`) para que un error no convierta en 500 a filas ya confirmadas.
- Reconciliación sin reenviar: `POST /relevamientos/cargas/estado` con `{carga_keys: [...]}` → `{key: {relevamiento_id, fecha}}`, filtrado por `created_by_user_id` del JWT. Se usa al cargar la página si hay filas `ENVIANDO`/`INCIERTO`, y antes de reintentar.

**Envío incierto y cambios posteriores.**

- Antes del POST, las filas pasan a `ENVIANDO` (se guarda en storage). Timeout o 5xx → `INCIERTO`.
- Al recargar o reintentar se reconcilia primero. Confirmada → sale del borrador. No encontrada → vuelve a `BORRADOR` con la **misma** clave.
- Si el operador edita una fila `INCIERTO` (se permite, con aviso), se marca `editadoTrasIncierto`. Si la reconciliación encuentra el original guardado, la versión editada **no se descarta**: queda como borrador nuevo (clave nueva) con la etiqueta "Modificada después de un envío ya guardado: revisar". El operador decide enviarla o eliminarla.

**Fecha del recorrido vs fecha de transcripción.**

- Hoy no se distinguen: `relevamiento.fecha` ≈ día de transcripción; `created_at` = momento exacto del alta. [C]
- Propuesta sin migración: `relevamiento.fecha` pasa a significar **fecha del recorrido** y `created_at` queda como fecha de transcripción.
- La fecha la escribe el operador como "Fecha de la planilla", obligatoria antes de enviar, sin valor por defecto silencioso. Una planilla corresponde a un recorrido. Override por fila opcional (decisión D3).
- No se usa el primer tipeo ni el envío como fecha de visita.
- Validaciones en el servidor:
  - formato;
  - no posterior a hoy (calendario `America/Argentina/Buenos_Aires`);
  - no anterior a `hoy − N días` (N a decidir, D4; propuesto 60);
  - la unicidad mensual y la regla de tres meses usan esta fecha.
- La fecha del lote (`fecha_relevamiento_default`) deja de aplicarse cuando la fila trae fecha. Para clientes viejos queda igual que hoy.

**Referencia del último confirmado.**

- `localStorage` `digitaliza:relevamientos:last:v1:{userId}`: snapshot de campos + `relevamiento_id` + fecha del recorrido + hora de confirmación. Se pisa con cada confirmación.
- Se muestra **solo si no hay borradores**: primera fila con `_reference: true`, sin edición, con estilo y rótulo "Último guardado · no se envía", fuera de `rowHasData`, de la validación y de "Mandar todo". No tiene `cargaKey`.
- Alcance: usuario + navegador + dispositivo. En otro dispositivo no aparece (un GET al servidor queda como opción futura, D5).

**Archivos y contratos afectados (parte 1).**

- Frontend: `relevamientoDraftSessionStorage.ts` (reemplazado por un módulo v4), `TablaCargarRelevamientosGlideStyled.tsx`, `api/gridApi.ts` (tipos `carga_key`, `replay`).
- Backend: `grid/schemas/batch.py`, `grid/routes/batch.py` (errores por fila), `relevamientos/mappers/grid/relevamiento_row_mapper.py`, `relevamientos/services/create_service.py`, nuevo endpoint de reconciliación, `validate_service.py` (fecha por fila).
- Migración: `carga_key`, `carga_payload_digest`, `uq_relevamiento_carga_key`.

### 7.2 Parte 2 — Identidad del local y datos vigentes

**Por qué no alcanza lo existente.**

- `domicilio`: compartido entre negocios y bifurcado por COW. No es identidad.
- `establecimiento_operativo`: 1:1 con `domicilio` (no admite dos negocios en una esquina) y exige contribuyente (los relevamientos no lo tienen). Cambiar su semántica pondría en riesgo los flujos de titularidad y vinculación ya probados.
- Alternativa evaluada: encadenar relevamientos con una FK propia (`relevamiento.local_ancla_id`). Es más chica, pero no tiene dónde guardar la dirección vigente después de una corrección (caso 8) ni la última visita. Se descarta.

**Recomendado: tabla `local_relevado`.**

| Columna | Uso |
|---|---|
| `id` | Identidad estable |
| `domicilio_id` | Dirección vigente (la cambian solo las correcciones explícitas) |
| `angulo_esquina` | Discriminador en esquina |
| `rubro_id`, `nombre_fantasia`, `turno_carga`, `esta_abierto` | Datos vigentes |
| `vigente_fecha`, `vigente_relevamiento_id`, `vigente_fuente` (`RELEVAMIENTO` / `INSPECTOR`) | De dónde salieron los datos vigentes |
| `ultima_visita_fecha`, `ultima_visita_ruta_item_id` | Parte 3 |
| `estado` (`ACTIVO` / `CERRADO_NO_EXISTE`), `created_by_user_id`, `created_at`, `updated_at`, `deleted_at` | Auditoría y cierre lógico |

FKs nuevas, nulas: `relevamiento.local_relevado_id` e `iniciador_ruta.local_relevado_id`.

**Resolución al cargar** (servicio nuevo `local_relevado_resolver_service.py`, sin commit):

1. Clave de dirección lógica: `slug(calle_key o calle normalizada) + número` o `ESQ:` + esquina normalizada. Se reutiliza `establecimiento_identidad_logica.py` (calle/número), **sin** contribuyente.
2. Candado `GET_LOCK('local_relevado:{clave}')` (patrón ya usado en `contribuyente_documento_unico_service.py`) para que dos cargas simultáneas del mismo local nuevo no creen dos.
3. Candidatos = locales activos con esa clave.
   - 0 → local nuevo.
   - Número/otro con 1 candidato → mismo local, salvo que cambien rubro **y** nombre (ambos informados) → pedir confirmación (D6).
   - Esquina: mismo ángulo → mismo local; sin ángulo de un lado o con varios candidatos → pedir elección.
   - Más de un candidato → pedir elección.
4. La elección del operador viaja en la fila como `local_relevado_id` o `"NUEVO"`. La validación devuelve los candidatos (id, rubro, nombre, ángulo, última fecha) para mostrarlos en la grilla.
5. Nunca se fusionan locales existentes.

**Actualización de datos vigentes.**

- Solo si `relevamiento.fecha >= local.vigente_fecha` (empate: `created_at` posterior).
- Una carga más vieja queda como historial y no pisa nada.
- La dirección del local no la cambia una carga.
- Las correcciones del inspector (parte 3.6) pisan con `vigente_fuente = INSPECTOR` y su fecha de acta.

**Unicidad mensual.** Se mantiene tal cual hasta que Luis decida D7. Con identidad, la alternativa sería aceptar la segunda carga del mismo mes como actualización de datos vigentes sin tarea nueva.

**Datos existentes.**

- Sin backfill automático. Los relevamientos e iniciadores viejos quedan con `local_relevado_id = NULL` y se comportan como hoy.
- Cuando llega una carga nueva a una dirección sin local, el local nace con esa carga. Los relevamientos viejos de la misma dirección se muestran como "posibles antecedentes" (solo lectura) y no se vinculan solos.
- Un reporte de solo lectura (reutilizando `relevamiento_duplicados_audit_service.py`) puede listar candidatos para una revisión manual futura. No se limpia nada.

### 7.3 Parte 3 — Continuidad de tareas y última visita

**Visita realizada** (propuesta, D1): `ruta_item` `FINALIZADO` + `estado_ejecucion = REALIZADO` + `actuacion_id` no nulo, de **cualquier** tipo de iniciador del local (relevamiento, denuncia, reinspección, oficio). Es la misma definición que ya usan los indicadores [C]. Incluye "no permite inspección" con comprobación completa, porque el sistema ya la marca `REALIZADO` [C].

**No cuentan:** local cerrado, inclemencia, otro (todos `NO_REALIZADO`). No existe local cierra el iniciador y deja el local `CERRADO_NO_EXISTE`. Las actuaciones cargadas a mano sin `ruta_item` (legado) quedan pendientes de D1.

**Fecha de la visita:** `actuaciones.fecha` de la visita realizada.

**Tres meses** (D2): meses calendario. Una carga de relevamiento es elegible si `relevamiento.fecha >= ultima_visita_fecha + 3 meses`. Ejemplo: visita 31/01 → elegible desde 30/04 (fin de mes recortado). Alternativa: 90 días corridos.

**Regla al cargar** (dentro de la transacción del alta, con `SELECT … FOR UPDATE` sobre la fila del local):

1. El local tiene un iniciador activo de cualquier tipo (`PENDIENTE`, `PLANIFICADO`, `EN_EJECUCION`; `CUMPLIDO` no cuenta aunque la política lo trate como "activo" para deduplicar) → no se crea tarea; solo datos vigentes.
2. Sin visita realizada nunca → se crea tarea (primer relevamiento).
3. `relevamiento.fecha < ultima_visita_fecha` → no se crea tarea (carga tardía).
4. `relevamiento.fecha >= ultima_visita_fecha + 3 meses` → se crea tarea.
5. En otro caso → no se crea tarea.

La respuesta por fila informa el motivo (`tarea_creada` / `solo_actualizacion` + razón) para que el operador lo vea.

**Pasar el plazo no reactiva nada.** No hay job ni cron: la regla corre solo cuando entra una carga.

**Mantener la última visita.**

- Los iniciadores de reinspección y de oficio heredan `local_relevado_id` del iniciador de la actuación de origen al crearse.
- `completar_trabajo_cierre_service` en la rama realizada actualiza `local.ultima_visita_*` si la nueva fecha es mayor.
- Iniciadores viejos sin local: no actualizan nada (D8: fallback por dirección lógica o ignorar).

**Prioridad de reinspección.** Al materializar un iniciador de reinspección u oficio para el local L (`materializar_iniciador_reinspeccion_notificacion`, `oficio_iniciador_service`), con el local bloqueado, se busca el iniciador `RELEVAMIENTO` activo de L:

| Estado del relevamiento | Tratamiento |
|---|---|
| `PENDIENTE` sin pool | Cierre lógico: `CERRADO`, `cerrado_motivo = ABSORBIDO_POR_REINSPECCION`, observación con el id de la reinspección. Su pin desaparece porque deja de ser `PENDIENTE`. |
| En pool o `PLANIFICADO` en ruta `BORRADOR` | No se toca. Se marca un conflicto visible ("Hay reinspección para este local") y el planificador elige "Reemplazar por reinspección" o quitarlo. La publicación avisa (D9: advertir o bloquear). |
| `EN_EJECUCION` (ruta publicada) | No se toca. Si se cierra realizado, cuenta como visita. La reinspección sigue porque la justifica la notificación. |

- `CERRADO` es inactivo y el reencolado solo toca el iniciador del ítem cerrado: al completar la reinspección no reaparece nada [C].
- Si la reinspección se revoca (notificación ya no vencida → `ANULADO`), el relevamiento absorbido **no** vuelve solo (D10).
- No impide reinspecciones, oficios ni otras actuaciones.

**Correcciones del inspector (3.6).**

- En el cierre, si el iniciador tiene `local_relevado_id` y la dirección cambió:
  - `local.domicilio_id = domicilio nuevo`, con auditoría (quién, de dónde, a dónde).
  - Antes se buscan locales activos en la dirección lógica nueva. Si hay uno distinto compatible → no se fusiona: se guarda el cierre como hoy y se registra un conflicto para revisión administrativa (D11: aceptar con conflicto o rechazar el cierre).
- "NO ES EL RUBRO" → rubro vigente del local con `vigente_fuente = INSPECTOR`.
- No se reescribe `relevamiento.domicilio_id` histórico, salvo lo que ya hace hoy "DIRECCIÓN INCORRECTA".
- Riesgo a tratar aparte: `REASIGNAR_EXISTENTE` hacia una fila de otro contribuyente debería al menos avisar.

**Carreras.** Orden de bloqueo fijo: `GET_LOCK` por dirección (solo al crear un local) → fila `local_relevado` → iniciadores. Lo usan la carga, la materialización de reinspecciones y el cierre.

### 7.4 Parte 4 — Turnos e indicadores en el mapa

Se distinguen tres datos:

- **Turno observado abierto/cerrado:** relevamiento (`turno_carga` + `esta_abierto`) y visitas (turno de la ruta + resultado: realizada → abierto; "LOCAL CERRADO" → cerrado en ese turno).
- **Turno sugerido:** derivado de las observaciones. `TM`, `TT`, `Ambos`, `Desconocido` o `Contradictorio`.
- **Resultado "local cerrado":** dato de una visita concreta. No equivale a un local cerrado definitivamente ni a una visita realizada.

**Semántica pendiente (D12).** `turno_carga` se muestra como "Turno" en la grilla, pero el nombre sugiere "turno de carga". Hay que confirmar si es el turno en que el relevador vio el local.

**Propuesta.**

- Calcular la sugerencia al leer, en lote (una consulta para todos los pins), con una ventana de observaciones recientes. Regla inicial: la observación más reciente por turno; si en un turno hay abierto y cerrado → `Contradictorio`.
- Se agrega al payload mínimo de pins como `turno_indicador` + `turno_indicador_detalle`.
- En el mapa: pequeño rótulo "TM?" / "TT?" / "TM·TT" en el pin, y en el popup el detalle con fuente y fecha ("Abierto en TT · relevamiento 02/03"; "Cerrado en TM · visita 12/06").
- El texto siempre dice "sugerido". No escribe `iniciador_ruta.turno_sugerido`, no filtra por defecto y no toca rutas existentes.
- Cuidar la performance: el pipeline M4 ya tiene consultas N+1 (`docs/OPER-RUTA-7A-relevamiento-tecnico.md`). La derivación debe ser una sola consulta agregada.

---

## 8. Plan por tickets chicos

Cada ticket es verificable por sí solo. Ninguno se ejecuta sin autorización.

**Parte 1 — Borradores y envío**

| Ticket | Alcance | Migración | Verificación |
|---|---|---|---|
| P1.1 | `created_by_user_id` desde el JWT en el alta de relevamiento; commit del lote atrapa errores de base por fila | No | pytest: fila 2 con `IntegrityError` simulado → fila 1 `ok`, fila 2 `ok: false`, respuesta 200 |
| P1.2 | Borradores v4 en `localStorage` + migración v3 → v4 + aviso de fallo de storage | No | Vitest: recarga, cuota llena, v3 intacta si v4 falla |
| P1.3 | Editor único por pestaña (Web Locks + fallback) | No | Vitest con mock de `navigator.locks`; QA en dos pestañas |
| P1.4 | `carga_key` + digest + índice único + replay + endpoint de reconciliación | Sí (columnas en `relevamiento`) | pytest: replay, digest distinto, dos workers (dos sesiones/hilos), otro usuario |
| P1.5 | Estados `ENVIANDO` / `INCIERTO`, reconciliación al montar, "editado tras incierto" | No | Vitest con respuestas perdidas simuladas |
| P1.6 | Fecha de planilla obligatoria + validaciones en el servidor | No | pytest: futura, demasiado vieja, mes de unicidad = mes de la planilla |
| P1.7 | Referencia del último confirmado | No | Vitest: aparece sin drafts, no entra en "Mandar todo" |

**Parte 2 — Identidad**

| Ticket | Alcance | Migración |
|---|---|---|
| P2.1 | Tabla `local_relevado` + FKs nulas | Sí |
| P2.2 | Resolver de candidatos + candado por dirección + vínculo en el alta (sin cambiar tareas todavía) | No |
| P2.3 | UI de elección de local en la grilla | No |
| P2.4 | Actualización de datos vigentes por fecha | No |

**Parte 3 — Continuidad**

| Ticket | Alcance |
|---|---|
| P3.1 | Herencia de `local_relevado_id` en iniciadores de reinspección y oficio |
| P3.2 | Última visita en el cierre realizado |
| P3.3 | Regla al cargar (activo / tres meses / carga tardía) con motivo en la respuesta |
| P3.4 | Absorción del relevamiento pendiente al nacer una reinspección + conflicto visible en pool/borrador |
| P3.5 | Corrección del inspector → dirección y rubro vigentes del local, con detección de conflicto |

**Parte 4 — Turnos**

| Ticket | Alcance |
|---|---|
| P4.1 | Derivación agregada de observaciones por local (backend, solo lectura) |
| P4.2 | Rótulo y detalle en pin/popup |

Dependencias: P1.x no dependen de las demás partes. P3.x dependen de P2.1–P2.2. P4 depende de P2.1 para agrupar por local (sin P2 se puede agrupar por iniciador, con menos historial).

---

## 9. Decisiones pendientes (para Luis)

| Id | Pregunta | Propuesta |
|---|---|---|
| D1 | ¿Qué cuenta como visita realizada? ¿Las actuaciones legado sin ruta? | Ítem `REALIZADO` con actuación; legado sin ruta: a decidir |
| D2 | ¿Tres meses calendario o 90 días? ¿Desde la fecha del acta o de la ruta? | Calendario, fecha del acta |
| D3 | ¿Una fecha por planilla o por fila? | Por planilla, con override opcional |
| D4 | ¿Antigüedad máxima de la fecha de planilla? | 60 días |
| D5 | ¿Referencia del último confirmado también desde el servidor (otro dispositivo)? | No en el primer corte |
| D6 | Mismo número, cambian rubro y nombre: ¿mismo local automático o preguntar? | Preguntar |
| D7 | ¿Mantener el bloqueo mensual o convertir la repetición del mes en actualización? | Mantener hasta tener la parte 2; luego revisar |
| D8 | Iniciadores históricos sin local: ¿buscar por dirección lógica o ignorar? | Ignorar (sin efectos colaterales) |
| D9 | Relevamiento en pool/borrador con reinspección nueva: ¿advertir o bloquear la publicación? | Advertir |
| D10 | Si la reinspección se revoca, ¿vuelve el relevamiento absorbido? | No; requiere una carga nueva |
| D11 | Dirección corregida que coincide con otro local: ¿aceptar el cierre con conflicto o rechazar? | Aceptar con conflicto registrado |
| D12 | ¿`turno_carga` es el turno en que se observó el local? | Confirmar con operadores |

---

## 10. Matriz de pruebas

Automatizadas en `digitaliza_test` (MySQL `127.0.0.1`) y Vitest con storage simulado. Ninguna contra producción.

| Escenario | Tipo | Resultado esperado |
|---|---|---|
| Recarga F5 y cambio a Denuncias | Vitest | Drafts v4 intactos, misma `cargaKey` y fecha de planilla |
| Cerrar navegador / reiniciar | QA (Chrome, Android, iOS Safari) | Drafts presentes al volver |
| Apagón simulado durante la edición | Vitest (`pagehide` + cuota llena) | Memoria intacta, versión previa en storage, aviso visible |
| Migración v3 → v4 | Vitest | v3 se borra solo después de leer v4 bien |
| Éxito parcial | pytest + Vitest | Solo salen del borrador las filas con `persisted.id` |
| Error de base en la fila 2 | pytest | 200 con fila 1 ok y fila 2 error; sin 500 |
| Respuesta perdida | pytest + Vitest | Reconciliación devuelve el id; reintento = replay; un solo relevamiento |
| Misma clave con contenido distinto | pytest | `CARGA_KEY_CONTENIDO_DISTINTO`; el cliente conserva la versión editada como borrador nuevo |
| Dos workers misma clave | pytest (dos hilos/sesiones) | `COUNT(*) = 1`, ambos responden el mismo id |
| Dos pestañas | QA + Vitest (locks simulados) | Una editable, la otra en solo lectura |
| Dos usuarios | pytest | La reconciliación no expone claves ajenas |
| Local nuevo concurrente | pytest | Un solo `local_relevado` (candado) |
| Carga con reinspección pendiente | pytest | Sin iniciador nuevo; datos vigentes actualizados |
| Reinspección nueva con relevamiento pendiente | pytest | Relevamiento `CERRADO` / `ABSORBIDO_POR_REINSPECCION`; no reaparece al cerrar la reinspección |
| Relevamiento en ruta publicada + reinspección | pytest | Nada cambia en la ruta |
| Tres meses (antes / después / carga tardía) | pytest | Tarea solo en "después"; la tardía no pisa datos vigentes |
| Local cerrado | pytest | No cuenta como visita; turno indicador "cerrado en TM" |
| Corrección de dirección + carga posterior | pytest | Encuentra el mismo local |
| Corrección hacia una dirección con otro local | pytest | Conflicto registrado, sin fusión |
| Dos negocios en una esquina | pytest | Sin ángulo → pide elección; nunca fusiona |
| Turnos contradictorios | pytest + Vitest | Indicador "Contradictorio" con detalle |

---

## 11. Datos históricos

- No se limpia, fusiona ni reescribe nada automáticamente.
- `relevamiento.fecha` histórica representa, en la práctica, el día de transcripción. Las reglas de tres meses no deben confiar en ella para relevamientos sin `local_relevado_id`.
- `created_by_user_id` histórico es nulo en relevamientos. No se infiere.
- Varias filas de `domicilio` por local (COW y variantes de escritura): la identidad nueva arranca desde la próxima carga.
- Relevamientos e iniciadores pendientes de antes del cambio siguen con las reglas actuales hasta que se completen o se anulen manualmente.
- Un reporte de solo lectura con posibles duplicados por dirección lógica sirve para que un administrador decida caso por caso. No es parte de ningún ticket de escritura.
