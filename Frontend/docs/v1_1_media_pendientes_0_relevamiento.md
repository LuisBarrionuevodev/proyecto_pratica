# V1.1-MEDIA-PENDIENTES.0 — Relevamiento de trabajos y fotos pendientes

**Tipo:** relevamiento (sin cambios de código productivo, base, permisos, galerías, pipeline de subida, migraciones ni deploy).
**Fecha:** 2026-11-30.
**Escritura realizada:** solo este documento.
**Contraste:** `v1_1_media_robustez_0_verificacion.md`, `v1_1_media_robustez_2_aviso_pendientes.md`. No se relevó el sistema de media desde cero.

**Criterio de aceptación (respuesta breve):** Digitaliza registra un pendiente **solo si el POST de cierre lleva `evidencias_pendientes_al_cierre=true`** (el cliente lo manda cuando, al Guardar, hay fotos en cola en fase `pending` o `error` sin `archivoId`). Ese flag se **borra** cuando un `complete` deja el ítem **sin archivos PENDING de origen Completar**, o cuando el inspector elige **Finalizar por ahora**. Por eso el aviso **no siempre aparece**: si la primera foto ya está READY y las demás nunca crearon intent, el servidor cree que no queda nada; recargar o salir pierde la cola local y no hay banner. El aviso global **no nombra el trabajo** (solo un conteo). Las fotos ya confirmadas **sí existen** en `GET /ruta-items/:id/archivos` (solo READY); la pantalla de continuación **siempre ofrece «Seleccionar archivos»**, no muestra PENDING, no tiene spinner de carga de galería y el clic en miniatura no abre vista previa. **No se puede saber cuántas fotos se seleccionaron** después de recargar: ese número nunca se persistió.

---

## Qué se contrastó y qué no

Se partió de ROBUSTEZ.0 / ROBUSTEZ.2 y se verificó el código actual del ciclo `evidencias_pendientes_abiertas`, el banner, el listado Completar trabajo y la galería del modal.

No se modificó código. No se escribieron fotos ni se interrumpieron actuaciones de producción. No se incorporaron al repositorio los traces de Luis.

### Traces de Luis (Desktop, fuera del repo)

Archivos leídos **solo para extraer método + path** (sin cuerpos, sin query strings, sin URLs firmadas):

- `C:\Users\pablo\OneDrive\Escritorio\Trace-20261130T201227.json.gz`
- `C:\Users\pablo\OneDrive\Escritorio\Trace-20261130T201710.json.gz`

Son traces de **Performance** de Chrome (`traceEvents`). En este formato **no hay `statusCode`** en los eventos de red inspectados (`ResourceSendRequest` sí; `ResourceReceiveResponse` / `ResourceFinish` no aparecieron). Los traces **no prueban** cuántas fotos se seleccionaron ni qué se veía en pantalla.

Resumen operativo (ids de prueba, no PII):

| Trace | Qué se vio en red |
|-------|-------------------|
| `201227` | Cierre de `ruta_item` 545 + intent + PUT + `complete` 4369; `GET .../archivos` y `GET .../download-url` de esa foto (la UI **pidió** miniatura). Luego cierre de 546 y dos ciclos intent/PUT/`complete` (4370, 4371). Varios `GET .../pendientes/fotos-inspector`. No se vieron requests de error en el recorte de paths. |
| `201710` | Cierre de `ruta_item` 5 + un ciclo completo (4372). Luego **tres `POST .../upload-intents` seguidos sin PUT ni `complete`**. Más tarde, nuevos intents con PUT/`complete` (4373, 4374, otra vez 4372 —idempotente—, 4375). Varios `GET .../archivos`, `detalle/5` y `fotos-inspector`. Encaja con «interrupción alrededor de la confirmación» y reanudación; **no** demuestra galería vacía ni banner visible. |

Coinciden con el análisis preliminar de Luis. El bucket en path (`digitaliza-media-dtdimyzd`) parece entorno de prueba. **No copiar estos archivos al git** sin sanitizar: pueden contener URLs firmadas si se reexportan como HAR.

---

## 1. Cuándo se registra un pendiente

### 1.1 Dónde vive el estado

En `ruta_item`:

| Campo | Quién lo escribe | Efecto |
|-------|------------------|--------|
| `evidencias_pendientes_abiertas` | `POST /actuaciones/completar-trabajo/cerrar/<id>` si el body trae `evidencias_pendientes_al_cierre=true` (`completar_trabajo_cierre_service.py`). Se pone en `False` por `maybe_clear_evidencias_pendientes_abiertas` tras un `complete` sin PENDING de Completar, o por **Finalizar por ahora**. | El ítem FINALIZADO sigue en Completar trabajo y entra al banner. |
| `fotos_pendientes_cerradas_at` / `_by_user_id` | `finalizar_fotos_pendientes_por_ahora` | Saca el ítem de Completar y del banner. No borra fotos READY ni PENDING. |

Filtro de visibilidad: `fotos_pendientes_obligatorias_tras_cierre_clause` en `completar_trabajo_pendiente_filters.py`:

`estado_ruta_item == FINALIZADO` **y** `fotos_pendientes_cerradas_at IS NULL` **y** `evidencias_pendientes_abiertas IS TRUE`.

No exige que existan filas `Archivo` PENDING. Tampoco mira la cola del navegador.

El listado Completar trabajo (`GET .../pendientes`) **filtra por `RutaTrabajo.fecha`**. El banner (`GET .../pendientes/fotos-inspector`, `completar_trabajo_fotos_pendientes_count_service.py`) **no filtra por fecha**: cuenta todos los FINALIZADO con el flag, del inspector, ruta PUBLICADA.

### 1.2 Cuándo se crea

Secuencia en Completar trabajo (`CompletarTrabajoModal.tsx` → `buildCompletarTrabajoCierreBody` → POST cerrar):

1. El inspector toca **Guardar trabajo y subir fotos**.
2. El cliente pone `evidencias_pendientes_al_cierre: true` **solo si** `mediaQueues.hasPendingUpload`.
3. `hasPendingUpload` = `countUploadableQueueItems` > 0 (`actuacionManualMediaSave.ts` + `rutaItemMediaUploadStore.ts`): fase **`pending`** o **`error` sin `archivoId`**.
4. **No** cuenta `preparing` / `uploading` / `verifying` ni `error` **con** `archivoId`.
5. El digest de idempotencia **excluye** `evidencias_pendientes_al_cierre` (`digest_cierre_payload`). Un reintento con la misma key no cambia el flag si el trabajo ya está FINALIZADO (devuelve la fila canónica).

Si el usuario guarda **sin** fotos en cola, el flag **no** se enciende. El servidor **no** sabe que más tarde iba a seleccionar fotos.

Si el POST de cierre **nunca llega** (corte antes de Guardar, o fallo de red del cierre sin recuperación), el trabajo puede seguir `EN_PROCESO` o quedar FINALIZADO según qué haya persistido. **Sin flag no hay banner de fotos.**

### 1.3 Cuándo se actualiza y se cierra

| Evento | Flag | Cola Completar | Banner / listado |
|--------|------|----------------|------------------|
| Cierre con `evidencias_pendientes_al_cierre=true` | `True` | Sigue en memoria | Ítem entra a Completar (FINALIZADO) y al conteo |
| `POST .../archivos/:id/complete` OK y **quedan** PENDING origen Completar | Sin cambio | — | Sigue pendiente |
| `complete` OK y **no quedan** PENDING origen Completar (`maybe_clear_evidencias_pendientes_abiertas`) | `False` | El cliente puede seguir teniendo archivos `pending` locales | **Sale** de Completar y del banner aunque el inspector no haya terminado de seleccionar/subir |
| **Finalizar por ahora** | `False` + `fotos_pendientes_cerradas_at` | Se limpia en cliente | Sale. Fotos extra: Mis trabajos |
| Cola local vacía por recarga | Sin cambio en servidor | Perdida | Depende solo del flag / PENDING |

`maybe_clear` (`media_evidencias_pendientes_service.py`) se llama **siempre** al pasar a READY (`media_complete_service.py`). Pregunta: ¿queda algún `Archivo` PENDING con `upload_origin` Completar o `NULL`? Si no, apaga el flag.

Eso **no** mira:

- cuántos archivos eligió el usuario;
- archivos locales que aún no tienen intent;
- fotos en vuelo cuyo intent todavía no se creó.

### 1.4 Cerrar modal vs salir vs recargar vs Chrome vs corte de red

La cola de Completar vive en un **Map en memoria** por `ruta_item_id` (`rutaItemMediaUploadStore.ts`). No hay `localStorage`, IndexedDB ni `beforeunload` en este flujo. Editar / Cargar más fotos usan el coordinador del modal: al desmontar se pierde.

| Acción | Cola local Completar | Servidor |
|--------|----------------------|----------|
| **X / backdrop sin subida activa** | Se conserva para ese `ruta_item_id` | Sin cambio |
| **Salir y pausar** (A3 de ROBUSTEZ.2) | `cancelUploadForRutaItem`: aborta XHR, epoch++, fases en vuelo → `pending` con mensaje de interrupción. **No** llama `notifyMediaUploadSessionSettled` si la sesión quedó *stale* | Intent ya creado → `PENDING`. Sin intent → el servidor no sabe de esa foto |
| **Continuar subiendo** | Modal abierto; la subida sigue | — |
| **Navegar SPA** (p. ej. Ir a Completar) | Store **sigue** | — |
| **Recargar / F5** | Store **muere** | Solo READY + PENDING de DB |
| **Cerrar Chrome / pestaña** | Igual que recargar | Igual |
| **Offline** | XHR fallan; fases `error` | Depende de en qué paso cortó |

«Segundo plano» en el diálogo de salida **no** significa que la subida continúe con el modal cerrado. ROBUSTEZ.2 ya lo documentó; sigue vigente.

### 1.5 Fases de una foto al salir

| Momento de la interrupción | Cliente | Servidor | ¿Se puede reintentar el mismo archivo? |
|----------------------------|---------|----------|----------------------------------------|
| Seleccionada, **antes del intent** | `File` en memoria | Nada | Solo si la cola sigue (no recargó). Tras recargar: **volver a seleccionar** |
| **Después del intent**, antes o durante PUT | `archivoId` posible | Fila `PENDING` + tal vez bytes parciales en bucket | CONTINUAR SUBIDA reutiliza SHA; no duplica READY. Tras recargar: el `File` se perdió; el PENDING **no se lista** en la galería READY |
| PUT OK, **antes de `complete` / READY** | `verifying` o `error`+`archivoId` | `PENDING` (objeto puede estar en bucket) | `complete` es idempotente; tras recargar no hay `File` local. Un nuevo intent del **mismo SHA** puede reanudar |
| **`complete` READY** | Fase `ready` (se limpia de cola) | READY | Ya está. `GET .../archivos` la trae |
| Recarga **antes** de que el POST cerrar exista | Cola perdida | El servidor **no sabe** que había selección | No hay pendiente de fotos |

Un cierre o recarga **inesperados antes del POST cerrar** pueden ocurrir con fotos ya elegidas: el servidor no tiene flag ni intents.

### 1.6 Cuándo consulta el frontend los pendientes

| Consulta | Cuándo | Demora |
|----------|--------|--------|
| `GET .../pendientes/fotos-inspector` | Montaje de `AppLayout` si rol `relevador`; poll **60 s**; también al `notifyMediaUploadSessionSettled` | Hasta 60 s si la sesión se pausa *stale* (no hay notify). Recargar consulta al toque. Si el GET falla, **se conserva el último conteo** |
| `GET .../pendientes` (listado) | Pantalla Completar, **fecha de la ruta** | Al entrar / paginar / tras acciones del modal |
| `GET .../detalle/:ruta_item_id` | Al abrir el modal | — |
| `GET /ruta-items/:id/archivos` | Al abrir el modal si hay `ruta_item_id` (`useRutaItemReadyArchivos`) | No hay indicador de `loading` en Completar |

**Finalizar por ahora** no llama `notifyMediaUploadSessionSettled` (ROBUSTEZ.2). El banner puede quedar **hasta 60 s** después de cerrar el pendiente a propósito.

### 1.7 Qué es «Finalizar por ahora»

`POST` de `media_finalizar_fotos_por_ahora_service.py` (trabajo ya `FINALIZADO`, con actuación, scope de acceso):

- Escribe `fotos_pendientes_cerradas_at` y `fotos_pendientes_cerradas_by_user_id` (usuario de sesión, no del body).
- Pone `evidencias_pendientes_abiertas = False`.
- Idempotente si ya estaba cerrado.
- **No** borra READY ni PENDING. **No** crea evidencias.

En UI: confirm A2; limpia cola local; toast «Podés agregar fotos más tarde desde Mis trabajos»; cierra el modal; el ítem **sale** de Completar. Cargas posteriores van por **Cargar más fotos** (origen Mis trabajos), que **no** reabre este pendiente ni el banner.

### 1.8 Cuándo desaparece el pendiente (y si puede desaparecer con carga incierta)

Desaparece cuando el flag pasa a `False` (por `maybe_clear` o Finalizar por ahora) o el ítem deja el scope (ruta no PUBLICADA, inspector fuera del grupo).

**Sí puede desaparecer con carga incierta:**

1. Foto 1 llega a READY → `maybe_clear` ve 0 PENDING → apaga el flag.
2. Fotos 2 y 3 siguen en cola local (`pending`) o se perdieron al recargar.
3. El servidor no tiene esas fotos. El banner y Completar tratan el trabajo como **terminado**.

También: sync de detalle fallido **no** asume pendiente (toast de ROBUSTEZ.2). Ausencia de banner **no** prueba que las fotos estén READY ni que se hayan perdido.

---

## 2. Por qué no siempre aparece el aviso

El «aviso» que Luis nombra es sobre todo el **banner** (`InspectorFotosPendientesBanner.tsx`):

- 1 trabajo: `Te faltan subir fotos por una falla de conexión.`
- N: `Te faltan subir fotos en {n} trabajos.`
- Enlace a `/completarTrabajos` **sin** `ruta_item_id` ni fecha.

Ese texto **no** lee la causa: cualquier FINALIZADO con flag entra, también si el inspector salió a propósito.

Condición de aparición: `count > 0` **y** rol `relevador`. Admin no lo pide.

### 2.1 Tabla de escenarios (cierre de modal, navegación, recarga, Chrome, corte)

Leyenda: **Flag** = `evidencias_pendientes_abiertas`. **Cola** = Map en memoria Completar. Los resultados de UI del banner/galería en casos de red son **deducidos del código** salvo donde se indica trace.

| # | Acción | Archivos en memoria | Qué conocía el servidor | ¿Pendiente registrado? | ¿Aviso (banner)? | Por qué |
|---|--------|---------------------|-------------------------|------------------------|------------------|---------|
| A | Cerrar modal **con conexión**, fotos **aún subiendo** (Salir y pausar) | Cola queda; en vuelo → `pending` interrumpido | Cierre ya FINALIZADO. Intents hechos → PENDING; el que no llegó a intent → nada | Flag **true** si el cierre lo prendió **y** `maybe_clear` no corrió (aún hay PENDING **o** ningún `complete`) | **Sí**, al poll o al volver, **si el flag sigue** | Si la foto 1 ya estaba READY y no hay otro PENDING, `maybe_clear` **ya apagó** el flag → **no** hay aviso aunque la cola local tenga más archivos |
| B | Cerrar modal con conexión, **sin** subida activa, modo solo fotos | Cola se conserva | Flag según último `complete` / cierre | Igual que el servidor | Si flag true: al poll. Si `maybe_clear` ya corrió: **no** | El modal cerrado no refresca el banner por sí solo (hace falta notify o 60 s o recarga) |
| C | Recargar **con conexión** durante la subida | Cola **perdida** | Igual que A en el instante del F5 | Solo flag + PENDING/READY | GET al montar: **sí** si flag true; **no** si `maybe_clear` ya limpió | Caso típico de Luis #2: 1 READY + resto sin intent → sin aviso, trabajo fuera de Completar |
| D | Cortar conexión, **cerrar modal**, volver | Cola sigue (SPA) | Intents/`complete` que alcanzaron a salir; el resto error local | Flag true si cierre OK y (PENDING o aún no hubo READY que limpie) | Luis #1: **sí** encaja con PENDING sin `complete` | El banner habla de «falla de conexión» aunque el corte sea del cliente |
| E | Cortar conexión y **recargar** | Cola perdida | Solo lo persistido | Igual que D sin cola | Sí si flag true; no si `maybe_clear` o cierre nunca existió | Los `File` no vuelven |
| F | Esperar a que **todo** termine y cerrar | Cola vacía / READY limpiados | Todas READY; `maybe_clear` apaga flag | No | **No** (correcto) | Evitar aviso cuando la carga terminó: esto **sí** funciona en el camino feliz |
| G | Recargar **antes** del POST cerrar | Cola perdida | Trabajo quizá EN_PROCESO; **sin** flag | No (fotos) | **No** | El servidor nunca supo la selección |
| H | Cerrar Chrome | Igual que recargar | Igual | Igual | Al reabrir sesión: GET conteo | — |
| I | Navegar SPA sin recargar | Cola sigue | Sin cambio | Sin cambio | Hasta 60 s si no hubo `notify` (pausa stale / Finalizar por ahora) | Demora, no ausencia estructural |
| J | Trabajo de **otra fecha** de ruta | — | Flag true | Sí para el banner | Banner **sí**; listado del día **no** | El inspector puede ver el aviso y una lista vacía o sin ese ítem |

**No concluir pérdida ni éxito solo por la ausencia del banner.** Una foto puede estar READY (caso F o C con `maybe_clear`) o nunca haber existido para el servidor (G).

### 2.2 Contraste con las observaciones de Luis

| Observación | Veredicto |
|-------------|-----------|
| 1. El aviso apareció al cortar conexión y salir / recargar | **Plausible y alineado al código:** intent creado, `complete` no, PENDING existe, `maybe_clear` no apaga, flag sigue. Trace `201710`: tres intents seguidos sin PUT/`complete`. |
| 2. Al salir o recargar **mientras subían**, no siempre hubo aviso | **Causa confirmada en código** (no hace falta que «se pierdan» en red): `maybe_clear` trata «0 PENDING Completar» como «terminó». Las fotos solo-locales son invisibles. Además: cierre nunca enviado; poll 60 s; listado filtrado por fecha. |
| 3. Al entrar, no se vieron claro las ya subidas; ofrecía seleccionar más | **Ver §3.** La pantalla está diseñada como **cargador**, no como galería de continuación. READY puede estar en API y aun así verse «vacío» un momento, o PENDING no listarse. |
| 4. El aviso no identifica **qué** trabajo | **Confirmado:** el banner es un entero. El listado móvil sí tiene OT / origen / domicilio; el de escritorio tiene columnas pero el botón sigue diciendo **Completar**. |

---

## 3. Por qué no se muestran las fotos ya subidas

### 3.1 Navegación aviso → trabajo

1. Banner → `/completarTrabajos` (sin query).
2. Listado pide pendientes de **la fecha seleccionada**, scope **grupo de ruta** (`scope_ruta_items_to_inspector`: `RutaGrupoInspector`, no `actuaciones_inspector`).
3. El inspector abre un `ruta_item_id` concreto (el que vea en esa fecha).
4. Modal: `GET detalle/:id` + `GET /ruta-items/:id/archivos`.
5. Si el flag sigue, modo **«Trabajo guardado · subí las fotos que faltan»** (`completarTrabajoSoloFotosMode.ts`).

Si el ítem **ya no está** en Completar (`maybe_clear` o Finalizar por ahora), el aviso no lleva a ese trabajo. Mis trabajos / Cargar más fotos es otro flujo (origen distinto).

### 3.2 Qué consulta trae las confirmadas

`listar_archivos_ruta_item` (`media_list_service.py`):

- Solo `Archivo.status == "READY"`, no borrados.
- Categorías: `FOTO_ACTA`, `FOTO_DOCUMENTACION_LOCAL`, `FOTO_INSPECCION`.
- Scope: `assert_current_user_can_access_ruta_item(..., allow_actuacion_assignment=True)` (grupo **o** asignación a la actuación; INSPECTOR-ACTUACION.1).
- Sin `object_key` ni URL. Las miniaturas piden `GET /archivos/:id/download-url` al entrar en viewport (`useLazyMediaDownloadUrl`).

**PENDING no se devuelve.** Un intent interrumpido no aparece como miniatura.

Los traces muestran `GET /ruta-items/{545|546|5}/archivos`. En 545 hubo `download-url` de la foto READY: **en esa sesión la UI llegó a pedir miniatura**. Eso no contradice que Luis en *otra* entrada viera vacío (carga en curso, otra categoría, PENDING, o error).

### 3.3 Qué espera mostrar la pantalla

`CompletarTrabajoModal` usa tres `MediaUploadSection` (documentación local, actas, inspección). Cada una:

- Miniaturas READY **solo si** `readyServerItems.length > 0`.
- **Siempre** el botón **Seleccionar archivos**.
- Cola local debajo si hay ítems no `ready`.
- `onOpenById` es **noop** (`noopOpenById`): el clic **no** abre visor. El cursor es `pointer` igual (`MediaThumbnailTile`).
- `readyArchivos.loading` **existe en el hook y no se usa** en el modal: mientras llega el GET, `data` es `null` → `readyItemsForCategoria` = `[]` → **cero miniaturas**, sin spinner, con «Seleccionar archivos».
- Si el GET falla: alerta `No se pudieron cargar las fotos ya subidas.` **y** las mismas secciones vacías + seleccionar.

Cargar más fotos (Mis trabajos) **sí** dice que las ya guardadas se muestran abajo y que hay que volver a elegir solo las que faltan. Completar **no** tiene ese copy.

`media_resumen` del listado trae `ready` / `pending` / `max` por categoría (PENDING cuenta en el resumen, no en la galería). En móvil se imprimen líneas `Actas: ready / max`, etc. En escritorio **no**.

### 3.4 Lista vacía vs error

| Situación | Qué ve el inspector |
|-----------|---------------------|
| GET OK, 0 READY | Tres bloques con «Seleccionar archivos». Sin mensaje de «no hay fotos todavía». |
| GET en vuelo | Igual que lista vacía (sin spinner de galería). El modal sí tiene spinner de **detalle**. |
| GET error (red, 403, 5xx) | Warning de fotos ya subidas + seleccionar. |
| READY en **otra** categoría | Miniaturas en ese bloque; los otros vacíos + seleccionar. Los traces de Luis son `FOTO_DOCUMENTACION_LOCAL`. |
| Archivos PENDING | Invisibles en galería. El resumen puede mostrar `pending > 0` en móvil. |

### 3.5 Causa confirmada vs hipótesis

**Confirmado en código (no hace falta borrar ni tocar imágenes):**

1. El modal de continuación es un **selector de subida**, no una galería de consulta. Ofrecer «seleccionar más» es el diseño actual, no un fallo de datos por sí solo.
2. Solo se pintan READY; PENDING y cola perdida no.
3. Hueco de carga: vacío visual mientras `useRutaItemReadyArchivos` no resolvió.
4. Preview desconectada: aunque haya miniatura, el clic no hace nada (puede leerse como «no están»).
5. Completar list/banner y GET archivos **no comparten el mismo scope** (grupo vs grupo-o-asignación). En el flujo típico de Completar el inspector está en el grupo; un 403 de galería es **hipótesis** para el caso «asignado solo a la actuación».

**Hipótesis no demostrada en navegador en este ticket:** que Luis viera exactamente el hueco de `loading`, un 403, o una categoría vacía. El GET de archivos en los traces existió; el de 545 pidió `download-url`. Hace falta QA con 2–3 fotos de prueba y anotar **seleccionadas / confirmadas / visibles** por categoría.

**No es** (con la evidencia actual): que READY se borre al recargar, ni que el listado omita categorías en la API.

---

## 4. Cómo identificar el trabajo

El banner **no** trae identidad. El **listado y el detalle ya tienen** los datos, en la misma respuesta de Completar (sin consulta extra si el ítem está en la página):

| Dato | Campo | Si falta |
|------|--------|----------|
| OT | `orden_trabajo_numero` → `OT {n}` (`formatCrudDialogOtReference`) | `OT —` / `Actuación #{actuacion_id}` |
| Año | No hay campo año de OT. Se puede derivar de `fecha_actuacion` (`YYYY-…`) | Omitir año |
| Tipo / origen | `tipo_iniciador`, `tipo_actuacion` (`completarTrabajoOrigenTipoSegments`) | `—` |
| Fecha | `fecha_actuacion`; el encabezado del modal en modo normal la usa; en solo fotos **se reemplaza** por «Trabajo guardado · subí las fotos que faltan» | Fecha de la bandeja |
| Domicilio | `domicilio_texto` / calle-número (`completarTrabajoDomicilioLinea`) | `—` |
| Establecimiento / local | `nombre_local`, `rubro_nombre`, titular | Rubro o domicilio solos |
| Ancla | `ruta_item_id`, `actuacion_id` | Siempre en la fila |

Propuesta de etiqueta **sin** endpoint nuevo, cuando el ítem está en el listado:

`OT {n} ({año si hay fecha}) · {tipo} · {domicilio o nombre_local}`

Si algún campo falta, saltarlo; no inventar. Si no hay OT: `Actuación #{id} · {domicilio}`.

Para el **banner** (count-only) haría falta **extender** `fotos-inspector` (p. ej. conteo + 1–N resúmenes) o, si `count === 1`, un GET ya existente. No reutilizar ids de otro inspector: conteo y listado aplican `apply_completar_trabajo_inspector_scope` (solo su grupo). El GET de archivos es más amplio (asignación a actuación) pero no se usa para el banner.

**Escritorio:** hay Fecha · OT, origen, domicilio, equipo, estado `FINALIZADO`, botón **Completar** (no «Subir fotos»). **Móvil:** OT, origen, domicilio, chip `TRABAJO GUARDADO · FOTOS PENDIENTES`. El hueco de identidad de Luis encaja más con **banner + desktop** que con la card móvil.

---

## 5. Qué puede recuperarse realmente

| Origen | ¿Se recupera? | Tras recargar | Tras corte de red |
|--------|---------------|---------------|-------------------|
| Foto **READY** | Sí. `GET .../archivos` + download-url | Sí | Sí (ya persistida) |
| **PENDING** (hubo intent) | El registro sí; la galería Completar **no lo muestra**. Reintentar el **mismo archivo** (mismo SHA) puede completar sin duplicar READY | El `File` no. El usuario debe **volver a elegir** un archivo de igual contenido, o el PENDING queda huérfano hasta limpieza | Si el intent existía, el SHA reutiliza |
| Cola local (Completar, misma pestaña, sin recargar) | Sí: Salir y pausar deja los `File`; CONTINUAR SUBIDA | No | Sí, si no recargó |
| `File` solo en memoria | No, si recargó / cerró Chrome | No | No si recargó |
| Cantidad original seleccionada | **No está guardada** en ningún lado | No | No |

**El sistema no puede saber con certeza, después de cada interrupción, cuántas se eligieron y cuáles faltan.**

- El cierre manda un **booleano**, no un entero.
- No hay tabla de «selección del día».
- `media_resumen.pendientes` es `max - ready` (cupo de categoría), **no** «las que eligió y no subió».
- `evidencias_pendientes_total` es cantidad de filas PENDING Completar, no de la cola local.

**No proponer un contador «3 de 5»** basado en lo que ya no existe. Lo honesto:

- **Confirmadas:** las READY que devuelve el GET (y el `ready` del resumen).
- **Inciertas en servidor:** PENDING (no visibles en Completar).
- **Perdidas para reintento automático:** las que nunca tuvieron intent y la pestaña se recargó.
- **Reintentables sin reelegir:** las que siguen en la cola local de esa pestaña.

### Alternativas (no implementadas)

| Idea | Qué gana | Riesgos |
|------|----------|---------|
| No apagar el flag en `maybe_clear` hasta que el **cliente** confirme cola vacía, o Finalizar por ahora | El aviso sobrevive al recargar cuando aún faltaba selección local | Si no hay señal de «terminé», el banner queda con todas READY. Hay que definir el cierre del camino feliz |
| Guardar `fotos_seleccionadas_al_cierre` (entero) | Cota, no identidad de archivos | Mentiría si el usuario quita fotos de la cola después del POST. No recupera bytes |
| IndexedDB / Cache API de los `File` | Reanudar sin reelegir | Privacidad (fotos de actas/locales en disco del teléfono), cupo, permisos, limpieza, varias pestañas, iOS Safari. **Una PWA no garantiza** background upload |
| Service Worker / background fetch | Subir con el modal cerrado | Igual de frágil en móvil; no asumir que «es web app y por eso sigue» |
| Listar PENDING en Completar | Ver «en proceso / incompleta» | No hay miniatura sin objeto válido; no se debe mostrar URL de bucket |
| Continuar en segundo plano de verdad | Menos interrupciones | Hoy **no** existe; el copy de A3 engaña |

---

## 6. Propuesta por etapas (sin cerrar UI todavía)

Objetivo de producto (del ticket): identificar el trabajo, mostrar confirmadas, distinguir reintento vs volver a seleccionar, no avisar si terminó, no prometer fotos que el sistema ya no tiene.

### Etapa 1 — Verdad del pendiente (recomendado como primer ticket; ver §8)

Dejar de tratar «0 PENDING» como «carga completa» **sin** confirmación del cliente.

- Impacto: el banner y Completar siguen mostrando el trabajo si el inspector recarga a mitad de cola local.
- El camino feliz debe **apagar** el flag cuando la sesión de subida termina con cola local vacía (o Finalizar por ahora), para no avisos eternos.
- No cambia intent / PUT / `complete`.
- Riesgo: banner residual si falla el POST de cierre de evidencias; mitigar con Finalizar por ahora ya existente.
- Decisión abierta: ¿endpoint nuevo o reutilizar Finalizar / un `PATCH` de flag? ¿Quién puede apagarlo (solo el inspector del grupo)?

### Etapa 2 — Identidad y listado (UI, datos que ya existen)

- Banner: si `count === 1`, mostrar OT + domicilio (requiere ampliar el GET de conteo **o** un resumen mínimo). Si `count > 1`, «N trabajos» + enlace; opcional lista corta.
- Escritorio: mismo chip / «SUBIR FOTOS» que móvil; no dejar solo el botón Completar.
- Fecha: si el pendiente no es del día visible, indicarlo (el banner no tiene fecha).
- Riesgo: PII en el banner (domicilio) en un layout compartido; seguir el scope del inspector; no listar trabajos ajenos.

### Etapa 3 — Galería de continuación (sin tocar el pipeline)

- Usar `readyArchivos.loading`: skeleton, no «vacío + seleccionar».
- Copy al estilo Cargar más fotos: las de abajo **ya están**; volvé a elegir **solo las que no aparecen**.
- Distinguir vacío real, error de GET, y READY.
- No fingir preview si `onOpenById` es noop: o cablear visor o no usar cursor de botón.
- Opcional: mención de PENDING del `media_resumen` («hay cargas incompletas en servidor; no se muestran aquí»).
- No borrar ni reescribir originales.

### Etapa 4 — Persistencia local de archivos (solo si se decide después)

IndexedDB / SW. Requiere política de privacidad, TTL, cifrado en reposo o no guardar, y QA en el teléfono real. **No** es el primer ticket.

### Decisiones abiertas (no cerrar en este relevamiento)

1. ¿El pendiente debe vivir hasta que el inspector **diga** que terminó, o hasta que el servidor **infiera** (hoy infiere mal)?
2. ¿El banner debe existir fuera de Completar, o basta el listado bien etiquetado?
3. ¿Mostrar PENDING al inspector o solo READY + texto de «incompleto»?
4. ¿Se acepta que, tras recargar, **siempre** haya que volver a seleccionar lo no READY?

---

## 7. Pruebas ejecutadas y pendientes

### Ejecutadas en este ticket

| Qué | Resultado |
|-----|-----------|
| Lectura de ROBUSTEZ.0 / ROBUSTEZ.2 vs código actual | Ciclo del flag, `maybe_clear`, banner 60 s, cola en memoria, GET READY-only, noop preview: **vigentes** |
| Parse sanitizado de los dos traces (paths) | Cierres + completes; en `201710` intents sin PUT; `download-url` en 545. Sin status HTTP en el formato |
| Escritura | Solo este markdown + scripts temporales de parseo **borrados**, no en git |

No se subieron fotos. No se cortó red sobre actuaciones reales. No se usó base de producción.

### Solo deducido del código (no corrido en Chrome/dispositivo)

- Tabla §2 (A–J), en particular `maybe_clear` + recarga = sin banner.
- Hueco de galería por `loading` no usado.
- Desktop sin chip de fotos pendientes.
- Finalizar por ahora sin `notify` → banner hasta 60 s.
- Scope grupo vs asignación.

### Pendiente de navegador / dispositivo real (base y bucket de **prueba**)

Usar 2–3 fotos **conocidas** (nombre o color distinto). Anotar **seleccionadas / confirmadas (`complete` 200) / visibles** (miniatura sí/no) por categoría. No producción.

1. 3 fotos documentación local → Guardar → esperar READY de la 1 → recargar **antes** de las otras. ¿Banner? ¿Ítem en Completar de esa fecha? ¿Miniatura de la 1? ¿El botón invita a seleccionar?
2. 3 fotos → cortar red en el 2.º intent o PUT → salir del modal → ¿banner? Reabrir **sin** recargar: ¿cola local de la 2 y 3?
3. Mismo corte → recargar: ¿PENDING invisible? ¿READY 1 visible?
4. Camino feliz 3/3 → cerrar: **no** debe quedar banner (ni tras 60 s).
5. Finalizar por ahora con 1 READY: ítem sale; banner desaparece (inmediato vs 60 s).
6. Completar en fecha distinta a la del trabajo: banner vs lista vacía.
7. Escritorio vs móvil: identidad del trabajo.
8. Confirmar que un segundo Guardar **no** re-cierra el trabajo (idempotencia) y que re-subir el mismo SHA no duplica READY.

---

## 8. Primer ticket pequeño (sin rehacer la subida)

**No** IndexedDB, **no** background upload, **no** cambiar intent/PUT/`complete`.

**Propuesta: V1.1-MEDIA-PENDIENTES.1 — No apagar `evidencias_pendientes_abiertas` en el primer READY si el inspector no terminó la sesión de carga.**

Alcance tentativo:

1. `maybe_clear_evidencias_pendientes_abiertas` **deja de** borrar el flag solo porque no hay PENDING Completar.
2. El flag se apaga cuando:
   - el cliente confirma fin de sesión con cola local sin archivos incompletos (gancho ya existe: `notifyMediaUploadSessionSettled`, hoy solo refresca el conteo), **o**
   - **Finalizar por ahora** (ya lo hace).
3. Tests de servicio: READY de 1 de N no saca el ítem de Completar ni del conteo; 3/3 con señal de fin sí; Finalizar por ahora sigue igual.
4. Sin cambios de galería ni de copy del banner en este ticket (pueden ser PENDIENTES.2).

Por qué este y no la UI primero: la observación 2 de Luis es **pérdida de información en servidor**. Pintar mejor el banner no crea un pendiente que `maybe_clear` ya borró. La galería vacía se puede atacar en paralelo (loading + copy) **después** de saber que el trabajo sigue siendo alcanzable.

Riesgo a cubrir en el ticket: el camino feliz no debe dejar el aviso colgado. Si el POST de «carga completa» falla, el inspector aún tiene Finalizar por ahora.

Fuera de alcance de .1: persistir `File`, contar seleccionadas, preview, chip de escritorio.

---

## Respuesta al criterio de aceptación

**¿Cuándo sabe Digitaliza que quedaron fotos pendientes?** Cuando el cierre alfanumérico se guardó con `evidencias_pendientes_al_cierre=true`. Ese bit vive en `ruta_item.evidencias_pendientes_abiertas` hasta `maybe_clear` (0 PENDING Completar tras un READY) o Finalizar por ahora. No sabe cuántas ni cuáles.

**¿Por qué no siempre avisa?** Porque `maybe_clear` apaga el pendiente en cuanto no hay PENDING, aunque el navegador aún tuviera (o acabara de perder) archivos sin intent; porque recargar mata la cola; porque el banner es un poll de 60 s y un conteo sin fecha; porque sin POST de cierre no hay flag.

**¿Qué trabajo corresponde?** El de ese `ruta_item_id`. OT, fecha, tipo, domicilio y local **ya vienen** en el listado/detalle, con scope de grupo del inspector. El banner **no** los muestra.

**¿Qué fotos puede mostrar o recuperar?** Solo **READY** en la API de galería. PENDING existe en DB pero Completar no las pinta. Los `File` locales solo si la pestaña sigue viva. Tras recargar, lo no READY hay que **volver a seleccionar**; no hay contador fiable de faltantes y no debe inventarse.
