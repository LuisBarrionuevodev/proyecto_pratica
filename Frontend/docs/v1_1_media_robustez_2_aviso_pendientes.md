# V1.1-MEDIA-ROBUSTEZ.2 — Cuándo aparece el aviso de fotos pendientes

**Tipo:** relevamiento (sin cambios de código productivo, permisos, backend, selectores, galerías ni flujo de subida).
**Fecha:** 2026-11-30.
**Escritura realizada:** solo este documento.
**Contraste:** `v1_1_media_estabilidad_0_relevamiento.md`, `v1_1_media_robustez_0_verificacion.md`. El reintento de Editar (`ROBUSTEZ.1`) y el acceso del inspector participante (`INSPECTOR-ACTUACION.1`) ya están en código; este informe no los modifica.

---

## Qué se relevó (respuesta a la pregunta de alcance)

Se mapearon **todos** los avisos y pantallas de fotos pendientes, no un único modal:

1. El modo **«Trabajo guardado · subí las fotos que faltan»** de Completar trabajo (botones **CONTINUAR SUBIDA** / **SUBIR FOTOS PENDIENTES** y **FINALIZAR POR AHORA**).
2. El aviso al **cerrar Editar actuación** (dos textos distintos: selección no subida vs. datos ya guardados con fotos incompletas).
3. **Cargar más fotos** (Mis trabajos): confirmación al salir y toasts de cola vacía / parcial.
4. El **banner persistente** del Inspector y el distintivo de listado móvil de Completar trabajo.
5. El **panel de progreso** («Subiendo fotos» / «No cierres esta pantalla»), que no es el mismo componente que los ConfirmDialog.

No son el mismo modal ni comparten el mismo estado. Cerrar un modal **no** equivale a recargar o cerrar el navegador.

---

## Vocabulario de una foto (cliente vs servidor)

| Estado | Qué ve el usuario | ¿Está en el servidor? |
|--------|-------------------|------------------------|
| **Seleccionada** (`pending`) | Miniatura en cola local | No. Solo memoria del navegador. |
| **En proceso** (`preparing` / `uploading` / `verifying`) | Panel «Subiendo fotos» | Puede haber intent `PENDING` y/o bytes en el bucket. |
| **Fallida sin intent** (`error`, `archivoId` vacío) | Error en cola; se puede reintentar | No. |
| **Fallida con intent** (`error` + `archivoId`) | Error en cola; complete no llegó a READY | Archivo `PENDING` (o bytes huérfanos hasta limpieza). |
| **Confirmada** (`ready` / galería del servidor) | Miniatura READY | Sí. `POST .../complete` OK. |

La cola de **Completar trabajo** vive en un store en memoria por `ruta_item_id` (sobrevive a cerrar el modal **si no se limpia**). La cola de **Editar** y **Cargar más fotos** vive en el coordinador del modal: al desmontar, se pierde lo que no esté READY.

No hay `beforeunload`. Recargar o cerrar la pestaña pierde la cola local. Las fotos ya READY no se borran.

---

## 1. Mapa de avisos

### A1 — Completar trabajo: modo «solo fotos» (el que pregunta Luis)

| Campo | Valor |
|-------|--------|
| **Texto exacto (encabezado)** | Título: `Completar trabajo`. Subtítulo: `{tipo} · Trabajo guardado · subí las fotos que faltan`. |
| **Bloque interno** | Título de sección: `Fotos pendientes` (en el flujo normal dice `Archivos del trabajo`). |
| **Botón principal** | `CONTINUAR SUBIDA` si hay cola reintentable o archivos por subir; si no, `SUBIR FOTOS PENDIENTES`. |
| **Botón extra** | `FINALIZAR POR AHORA` (solo si no hay sesión de subida activa). |
| **X / Cancelar** | Cierra el modal si no hay subida; si hay subida, ver A3. No hay botón «Cancelar» aparte de la X y el confirm. |
| **Archivo** | `CompletarTrabajoModal.tsx` |
| **Condición que lo muestra** | `isCompletarTrabajoSoloFotosMode` (`completarTrabajoSoloFotosMode.ts`): `ui_policy.solo_evidencias_pendientes`, o `cierre_alfanumerico_readonly`, o `trabajo_guardado_evidencias_pendientes`, o ítem `FINALIZADO` con `media_resumen.tiene_evidencias_pendientes` / `evidencias_pendientes_total > 0`. |
| **Cómo se llega** | 1) Tras **Guardar trabajo** con fotos en cola: el cierre alfanumérico ya persistió (`applyCierreConfirmado` pone `solo_evidencias_pendientes: true`) y el flujo de fotos no quedó todo READY (`success_evidencias_pendientes`). 2) Al **reabrir** un ítem `FINALIZADO` que el backend sigue marcando con evidencias obligatorias abiertas (`completar_trabajo_detalle_service.py`). |
| **Cómo se oculta** | Todas las evidencias obligatorias READY (el modal se cierra solo tras sync backend), o **Finalizar por ahora** (`fotos_pendientes_cerradas_at`), o el ítem deja de aparecer en Completar trabajo. |
| **Momento** | Después de guardar el trabajo, o al volver a abrir ese trabajo. **No** aparece al navegar a otra pantalla por sí solo; sí al reabrir Completar trabajo. |
| **Rol** | Inspector en Completar trabajo. Admin que abre el mismo detalle también ve el modo si el ítem está FINALIZADO con evidencias abiertas. |

Este modo **no** es un ConfirmDialog. Es el mismo modal de Completar trabajo, con formulario alfanumérico oculto.

### A2 — Completar trabajo: confirmación «Finalizar por ahora»

| Campo | Valor |
|-------|--------|
| **Título** | `Finalizar por ahora` |
| **Cuerpo** | `El trabajo ya está guardado.` / `No se subirán más fotos por ahora.` / `Podrás agregar fotos después desde Mis trabajos.` |
| **Botones** | Confirmar: `FINALIZAR POR AHORA`. Cancelar: cierra el confirm y vuelve al modo A1. |
| **Archivo** | `CompletarTrabajoModal.tsx` (`handleConfirmFinalizarPorAhora`, `finalizeConfirmOpen`) |
| **Condición** | Usuario toca **FINALIZAR POR AHORA** en modo A1 y no hay subida activa. |
| **Al confirmar** | `POST` finalizar-por-ahora; limpia cola local; toast `Podés agregar fotos más tarde desde Mis trabajos.`; cierra el modal; el ítem **sale** de Completar trabajo. |
| **Al fallar el POST** | Toast `No se pudo finalizar por ahora. Intentá de nuevo.`; el modo A1 sigue. |

### A3 — Completar trabajo: «¿Salir mientras se suben fotos?»

| Campo | Valor |
|-------|--------|
| **Título** | `¿Salir mientras se suben fotos?` |
| **Cuerpo** | `Podés seguir la subida en segundo plano o salir y reintentar las fotos que no terminaron.` / `Las fotos que ya se guardaron no se borran.` |
| **Botones** | `Continuar subiendo` (cancelar el confirm: el modal **sigue abierto** y la subida sigue). `Salir y pausar subida` (destructivo: aborta la sesión y cierra el modal). |
| **Archivo** | `completarTrabajoModalExitDuringUpload.ts` + `CompletarTrabajoModal.tsx` |
| **Condición** | X o backdrop mientras `mediaSessionActive`. Si está `saving` **sin** sesión de media, o `finalizingPorAhora`, el cierre se **bloquea sin diálogo**. |
| **Importante** | «Segundo plano» **no** significa que la subida siga con el modal cerrado. `Salir y pausar` llama `cancelUploadForRutaItem` (aborta XHR, epoch++). La cola local **queda** en el store de ese `ruta_item_id` hasta recargar la pestaña. |

### A4 — Completar trabajo: toasts ligados al guardado / fotos

| Texto | Cuándo |
|-------|--------|
| `Trabajo completado correctamente.` | Cierre + fotos (o sin fotos) todo OK; el modal se cierra. |
| `Trabajo guardado. Quedan fotos por subir.` | Tras cierre OK y fotos incompletas (`success_evidencias_pendientes` + sync backend `pendiente`). El modal **sigue** en A1. |
| `El trabajo ya estaba guardado. Subí las fotos que faltan cuando tengas conexión.` | Recuperación si el POST de cierre falló por «ya no EN_PROCESO». Pasa a A1. |
| `El trabajo quedó guardado. Subí las fotos que faltan cuando tengas conexión.` | Recuperación de error de red del cierre. Pasa a A1. |
| `El trabajo está guardado. Algunas fotos no se subieron; reintentá las que faltan.` | En A1, CONTINUAR SUBIDA parcial y el detalle sigue pendiente. |
| `No se pudieron subir todas las fotos. Reintentá cuando tengas mejor conexión.` | Parcial sin recuperación, o `onNoGuardado` del recover. |
| `No se pudo sincronizar el estado de las fotos. Revisá tu conexión e intentá continuar la subida.` | Sync GET detalle falló; **no** se asume que las fotos estén pendientes. |
| `Seleccioná fotos para subir.` | Alert info en A1 si el botón corre con cola vacía (`emptyQueueHint`). |

### A5 — Completar trabajo: listado (no es el modal)

| Superficie | Texto | Condición |
|------------|-------|-----------|
| **Móvil** | Chip `TRABAJO GUARDADO · FOTOS PENDIENTES` + líneas `Actas: ready / max` etc. Botón `SUBIR FOTOS` | `rowTieneEvidenciasPendientes` (`trabajo_guardado_evidencias_pendientes` o `media_resumen.tiene_evidencias_pendientes`). `CompletarTrabajosMobileCardList.tsx` |
| **Escritorio** | El botón sigue diciendo `Completar`. La columna Estado muestra `FINALIZADO` (no el chip de fotos). | `CompletarTrabajosMRT.tsx` no usa `rowTieneEvidenciasPendientes`. |
| **Banner global** | Ver A6. | |

El ítem permanece en Completar trabajo mientras esté `EN_PROCESO` **o** `FINALIZADO` con evidencias obligatorias abiertas y **sin** `fotos_pendientes_cerradas_at`.

### A6 — Banner persistente del Inspector

| Campo | Valor |
|-------|--------|
| **Texto** | 1 trabajo: `Te faltan subir fotos por una falla de conexión.` Varios: `Te faltan subir fotos en {n} trabajos.` Enlace: `Ir a Completar trabajos` → `/completarTrabajos`. |
| **Archivo** | `InspectorFotosPendientesBanner.tsx`, `useInspectorFotosPendientesCount.ts` |
| **Dónde** | `AppLayout.tsx`, debajo del header, **todas** las pantallas autenticadas. |
| **Quién** | Solo rol `relevador`. Admin/usuario: no se pide el conteo. |
| **Condición** | `GET` conteo de ítems `FINALIZADO` del inspector, con evidencias obligatorias abiertas y sin finalizar-por-ahora. Poll cada **60 s**. También se refresca tras `notifyMediaUploadSessionSettled` (fin de una sesión de subida). |
| **Oculta** | `count <= 0` o rol distinto de inspector. |
| **No cuenta** | Cola local de Editar / Cargar más fotos. Fotos PENDING de origen Mis trabajos. Ítems ya «finalizados por ahora». |

El texto «falla de conexión» **no** consulta la causa real: cualquier trabajo FINALIZADO con evidencias abiertas entra (también si el inspector salió a propósito o falló el complete).

### A7 — Panel de progreso (dentro de Completar, Editar y Cargar más fotos)

| Fase | Textos | Condición (`MediaUploadProgress.tsx`) |
|------|--------|----------------------------------------|
| Subiendo | `Subiendo fotos` · `{n} / {total}` · `No cierres esta pantalla.` · `Se guardaron {done} fotos. Cargando la foto …` | Sesión activa o archivo en vuelo. |
| Preparando | `Preparando carga…` / `Preparando foto 1 de N…` | Subiendo, 0 READY, aún no en vuelo. |
| Interrumpida | `Carga interrumpida` · `Se guardaron las fotos anteriores. Podés continuar cuando vuelva la conexión.` | Hay `error` y la sesión ya no está activa. |
| Éxito breve | `Fotos cargadas correctamente` · `{done} / {total} · Carga finalizada` | Todo READY; el panel se sostiene un momento y se oculta. |

**Completar:** el panel no pasa `onRetry` (no hay «Reintentar» por archivo ahí; se usa CONTINUAR SUBIDA).
**Editar / Cargar más fotos (manualSave):** tampoco `onRetry` en el panel; el reintento es el botón principal.

«No cierres esta pantalla» se refiere a **no abortar la sesión** (X, cambiar de trabajo, recargar). No es el ConfirmDialog A3.

### A8 — Editar actuación: alerta inline tras PUT con fotos incompletas

| Campo | Valor |
|-------|--------|
| **Texto** | `La actuación se guardó. Algunas fotos todavía no se subieron. El formulario queda bloqueado hasta terminar la carga o cerrar (las fotos no subidas no se recuperan).` |
| **Constante** | `EDIT_FOTOS_PENDIENTES_ALERT` en `actuacionEditSaveSession.ts` |
| **Componente** | `ActuacionDetalleDialog.tsx` (`awaitingPhotosAfterSave`) |
| **Botón principal** | Pasa de `Guardar cambios` a `Continuar subida` (`editSavePrimaryLabel`). |
| **Condición que lo muestra** | `runEditActuacionSaveFlow`: PUT confirmado **y** queda al menos una foto no READY (`countIncompleteQueueItems`, incluye `error` con `archivoId`). |
| **Condición que lo oculta** | CONTINUAR SUBIDA deja todo READY (cierra el modal + toast `Actuación editada correctamente.`), o el usuario confirma salir (A9) y se descarta la cola. |
| **Formulario** | `pointer-events: none` y opacidad 0.72: no se pueden cambiar datos. Las fotos sí siguen en la galería. |
| **Toast asociado** | La galería usa `MENSAJE_EDIT_DATOS_OK_FOTOS_PENDIENTES`: `La actuación se guardó. Algunas fotos todavía no se subieron. Podés continuar la carga.` |

No aparece si se guarda **sin** fotos en cola. No aparece en Ver trabajo.

### A9 — Editar actuación: confirmar al cerrar

Hay **dos** textos, mismo `ConfirmDialog` (`ActuacionDetalleDialog.tsx`).

**Antes de un PUT exitoso** (solo hay selección local):

- Título: `¿Salir sin guardar las fotos seleccionadas?`
- Cuerpo: `Las fotos elegidas todavía no se subieron.`
- Botones: `Salir sin guardar` / `Seguir editando`

**Después de A8** (`awaitingPhotosAfterSave`):

- Título: `¿Salir sin terminar las fotos?`
- Cuerpo: `La actuación ya está guardada. Las fotos que no terminaron de subir no se recuperan al cerrar.` (`MENSAJE_EDIT_FOTOS_CIERRE_SIN_RECUPERAR`)
- Mismos botones.

**Condición:** X o backdrop, `formEditingActive`, `pendingSaveCount() > 0`, y **no** hay subida en curso. Si hay subida en curso o `saving`, el cierre se **ignora** (sin diálogo).

Al confirmar: `discardLocalQueue()` + cierra. READY en servidor se mantienen. Lo no READY de la cola se pierde en el cliente (un `PENDING` de servidor puede seguir existiendo).

### A10 — Cargar más fotos (Mis trabajos)

| Campo | Valor |
|-------|--------|
| **Título del modal** | `Cargar más fotos` |
| **Subtítulo** | `Seleccioná fotos y guardalas cuando estés listo` |
| **Ayuda en galería** | `Las fotos seleccionadas quedan pendientes hasta que presiones GUARDAR FOTOS o CONTINUAR SUBIDA.` + `Las fotos ya guardadas se muestran abajo. Volvé a seleccionar únicamente las que no terminaron de subir.` |
| **Botón principal** | `GUARDAR FOTOS` o `CONTINUAR SUBIDA` (`manualMediaSavePrimaryLabel`) |
| **Extra** | `Volver` |
| **Confirm al salir** | Título `¿Salir sin guardar las fotos seleccionadas?` · Cuerpo `Las fotos elegidas todavía no se subieron.` · `Salir sin guardar` / `Seguir cargando` |
| **Archivo** | `InspectorCargarFotosDialog.tsx` |
| **Condición del confirm** | `pendingSaveCount() > 0` y no hay subida en curso. Con subida en curso, la X no hace nada. |
| **Toast parcial** | `Algunas fotos no terminaron de subir. Las que ya quedaron guardadas se mantienen; tocá CONTINUAR SUBIDA para reintentar solo las faltantes.` (`MANUAL_MEDIA_PARTIAL_MESSAGE`) |
| **Toast éxito** | `Fotos guardadas correctamente.` y cierra. |
| **Cola vacía** | `Seleccioná fotos para guardar.` |
| **Sin ruta_item** | No se ofrece carga (`MENSAJE_FOTOS_SIN_RUTA_ITEM`). No es un aviso de «pendientes». |

No existe **Finalizar por ahora** aquí. No existe el encabezado «Trabajo guardado · subí las fotos…».

### A11 — Toasts de incertidumbre (Editar)

| Texto | Cuándo |
|-------|--------|
| `No pudimos confirmar si se guardó. Revisá la actuación antes de volver a guardar.` | PUT de datos sin respuesta clara (`TableActuaciones` / `MENSAJE_EDIT_DATOS_INCERTOS`). |
| `No pudimos confirmar si algunas fotos quedaron guardadas. Revisá la galería antes de reintentar.` | Excepción en CONTINUAR SUBIDA o tras PUT ya confirmado (`MENSAJE_EDIT_FOTOS_INCERTAS`). |

---

## 2. Tabla de comportamiento por flujo y acción

Leyenda: **READY** = confirmada en servidor. **Cola** = memoria del navegador. **Modal cerrado ≠ pestaña cerrada.**

### Completar trabajo

| Acción | Qué pasa | Qué queda |
|--------|----------|-----------|
| Guardar **sin** fotos | Cierre alfanumérico; toast éxito; modal se cierra. No entra a A1. | Trabajo FINALIZADO. Sin evidencias pendientes de cierre (salvo regla de backend si marcó el flag). |
| Guardar con **todas** las fotos READY | Igual: cierra. | Datos + fotos READY. |
| Fallo **antes** del intent (cola local) | Cierre ya OK → A1 + toast `Trabajo guardado. Quedan fotos por subir.` CONTINUAR SUBIDA reintenta. | Datos guardados. Fotos no. Cola local sigue si no recarga. |
| Fallo **después** del intent | A1. El archivo puede quedar PENDING. CONTINUAR SUBIDA reutiliza SHA (no duplica READY). | Datos + posible PENDING. |
| Perder respuesta de **complete** | A1 o sync `error` (no se asume pendiente). | Puede estar READY y el cliente no enterarse hasta GET archivos. |
| X **durante** subida | A3. Continuar subiendo = modal abierto. Salir y pausar = aborta, cola en store. | READY no se borra. En vuelo puede quedar PENDING. |
| X **sin** subida en A1 | Cierra sin confirm de descarte. La cola del store **sigue** para ese `ruta_item_id` hasta recargar. | Al reabrir el mismo ítem en la misma pestaña, la cola local puede reaparecer. |
| Finalizar por ahora | A2 → ítem fuera de Completar trabajo. | Datos guardados. Fotos extra: Mis trabajos. PENDING de cierre deja de contar para el banner. |
| Cambiar de pantalla (SPA) | Completar se desmonta; store de cola **sigue** en memoria. Banner puede seguir. | Igual que X sin recargar. |
| Recargar / cerrar pestaña | Store y coordinador se pierden. | Solo READY (y PENDING huérfanos en servidor). |
| Reabrir el trabajo | Si el backend sigue con evidencias abiertas → A1 de nuevo, galería READY desde servidor, cola local solo si no recargó. | |
| Abrir uno **ya** con fotos READY y sin flag | No está en Completar trabajo (no pendiente). Se ve en Mis trabajos. | |

La subida **no** continúa con el modal cerrado. Solo sigue si el usuario eligió **Continuar subiendo** y el modal permanece abierto.

### Editar actuación

| Acción | Qué pasa | Qué queda |
|--------|----------|-----------|
| Guardar **sin** fotos | PUT; toast `Actuación editada correctamente.`; cierra. No A8. | Datos. |
| Guardar con fotos **todas** READY | Igual. | Datos + fotos. |
| Fallo antes del intent | PUT OK; A8; botón Continuar subida; **no** se repite el PUT (`ROBUSTEZ.1`). | Datos. Fotos no. |
| Fallo después del intent | A8. `pendingSaveCount` **sí** cuenta `error`+`archivoId`. | Datos + PENDING posible. |
| Perder complete | A8 o toast de fotos inciertas. Revisar galería. | |
| X durante subida | Se ignora (sin A9). | Subida sigue **mientras el modal siga montado**. |
| X con cola / A8 | A9. Salir descarta cola local. Seguir editando mantiene A8. | READY se quedan. Cola local no. |
| Cambiar de pantalla | Desmonta el diálogo → cola local perdida (mismo efecto que confirmar A9, sin el texto). | |
| Recargar / cerrar pestaña | Todo local se pierde. PUT ya hecho no se deshace. | |
| Reabrir | Galería READY del servidor. No hay A8 hasta un nuevo Guardar con cola. Cola previa **no** vuelve. | |
| Continuar subida | Solo fotos; si éxito, cierra + toast edición OK. | |

### Cargar más fotos

| Acción | Qué pasa | Qué queda |
|--------|----------|-----------|
| Guardar sin selección | Toast `Seleccioná fotos para guardar.` Modal abierto. | Nada nuevo. |
| Todas READY | Toast éxito; cierra. | Fotos READY. |
| Fallo antes / después del intent | Modal abierto; botón CONTINUAR SUBIDA; toast parcial A10. | Igual que Editar, sin PUT de datos. |
| X durante subida | Se ignora. | |
| X con selección | Confirm A10. Salir descarta cola. | READY se quedan. |
| Recargar | Cola local perdida. READY se quedan. | |
| Reabrir | Galería servidor. Cola vacía. | |
| Finalizar por ahora | **No existe** en este flujo. | |

---

## 3. Necesario, confuso o posiblemente innecesario

Hechos (código). Las hipótesis van al final de cada ítem.

### Necesario (protección real)

| Aviso | Qué protege |
|-------|-------------|
| **A1** modo solo fotos | El trabajo **ya se guardó**; faltan evidencias de cierre. Sin esta pantalla el inspector creería que Completar terminó. |
| **A2** Finalizar por ahora | Evita abandonar evidencias sin decisión. Escribe `fotos_pendientes_cerradas_at` y saca el ítem de la cola operativa. |
| **A8** alerta Editar + Continuar subida | El PUT ya ocurrió; un segundo Guardar **no** debe repetirlo. El formulario bloqueado evita editar datos a medias. |
| **A9 / A10** confirm al salir | La cola no está en disco. Salir tira la selección (y, en A9 post-PUT, lo no READY). |
| **A7** «No cierres esta pantalla» | Recargar o matar la pestaña aborta XHR; el complete puede no llegar. |
| **A5 móvil** chip + SUBIR FOTOS | Distingue «falta cerrar el trabajo» de «el trabajo está guardado y faltan fotos». |

### Confuso (el aviso aparece, pero el texto o el lugar no coinciden con la causa)

| Aviso | Por qué confunde | Hipótesis (no medida) |
|-------|------------------|------------------------|
| **A6** «falla de conexión» | El conteo es «FINALIZADO + evidencias abiertas», no un log de red. También entra si salió con A3 o nunca eligió fotos tras un cierre con flag. | Luis puede leerlo como error de red cuando el trabajo está ordenado. |
| **A3** «subida en segundo plano» | El botón confirmado **pausa**; no deja subir con el modal cerrado. «Continuar subiendo» solo cierra el *confirm*. | Se puede creer que al tocar Salir las fotos siguen subiendo. |
| **A5 escritorio** botón `Completar` | El mismo ítem en móvil dice `SUBIR FOTOS`. | En tablet/desktop no se ve que el trabajo ya está guardado. |
| **A6** tras Finalizar por ahora | `handleConfirmFinalizarPorAhora` no llama `notifyMediaUploadSessionSettled`. El banner puede seguir hasta 60 s. | Aviso «fantasma» breve. |
| **A4** «cuando tengas conexión» | Se usa también en recover de cierre, no solo en foto. | |

### Posiblemente innecesario (verificar protección antes de quitar)

| Aviso | Riesgo si se elimina |
|-------|----------------------|
| Toast `Trabajo guardado. Quedan fotos por subir.` (A4) junto al encabezado A1 | Doble mensaje. Si se quita el toast y se deja A1, la protección sigue. Si se quitan **ambos**, el inspector puede cerrar y creer que terminó. |
| Ayuda larga de la galería en Cargar más fotos (A10) | Es instrucción, no bloqueo. Quitarla no pierde datos; puede subir la tasa de «pensé que al elegir ya se guardó». |
| Banner A6 en **todas** las pantallas | Sirve para volver a Completar trabajo. Quitar el banner no borra el ítem de Completar; sí pierde el recordatorio fuera de ese módulo. |

**No se recomienda quitar A1, A2, A8 ni A9** sin una alternativa que deje claro que el alfanumérico ya persistió y que la cola local no sobrevive un refresh.

---

## 4. Guía de QA manual (no producción)

Usar **base y almacenamiento de prueba**. No cortar red sobre actuaciones reales. Preferir 2–3 fotos chicas por caso.

### Preparación

- Usuario Inspector de prueba.
- Un trabajo EN_PROCESO (Completar).
- Una actuación con `ruta_item_id` (Editar y Cargar más fotos).
- Chrome DevTools: Network Offline / «Block request» sobre `upload-intents`, PUT del bucket, o `/complete`.
- Anotar: el trabajo **ya puede quedar FINALIZADO** en el primer Guardar aunque las fotos fallen.

### Matriz (repetir 1–9 en cada flujo de la columna)

| # | Caso | Completar trabajo | Editar actuación | Cargar más fotos |
|---|------|-------------------|------------------|------------------|
| 1 | Guardar **sin** fotos | Toast éxito; cierra; **no** A1. Listado: el ítem desaparece si no hay flag de evidencias. | Toast edición OK; cierra; **no** A8. | Toast `Seleccioná fotos para guardar.`; no cierra. |
| 2 | Todas las fotos OK | Toast éxito; cierra. Banner no suma este ítem. | Toast edición OK; cierra. Galería READY al reabrir. | Toast `Fotos guardadas correctamente.`; cierra. |
| 3 | Fallar **antes** del intent (bloquear `upload-intents` o Offline al empezar) | Trabajo guardado; A1; toast «Quedan fotos por subir.» CONTINUAR SUBIDA no debe repetir el POST de cierre. | PUT hecho; A8; botón Continuar subida; formulario bloqueado. Network: un solo PUT. | Modal abierto; CONTINUAR SUBIDA; sin PUT de actuación. |
| 4 | Fallar **después** del intent (bloquear `/complete` o el PUT al bucket) | A1. Al reintentar, no debe duplicar READY (SHA). | A8. Continuar subida reintenta; sin segundo PUT. | Parcial; CONTINUAR SUBIDA. |
| 5 | Perder respuesta de confirmación (throttling / cortar justo en complete) | Puede toast de sync o A1. GET archivos / galería: ¿READY? No asumir por el toast. | Toast fotos inciertas o A8. Revisar galería. | Igual. |
| 6 | Cerrar el modal **durante** la subida | A3. Continuar subiendo: sigue. Salir y pausar: para; cola en store. **No** recargar aún. | X no hace nada hasta que termine. | X no hace nada hasta que termine. |
| 7 | Salir con pendientes y **volver** (sin recargar) | Completar: reabrir el mismo ítem → A1; cola local puede seguir. Listado móvil: chip + SUBIR FOTOS. | Si confirmó A9: cola vacía, READY se ven. Si cambió de ruta SPA sin confirm: cola perdida. | Confirm A10 o Volver: cola vacía al reabrir. |
| 8 | Recargar o cerrar pestaña con pendientes | Cola local desaparece. Ítem FINALIZADO puede seguir en Completar (A1 al abrir) y/o banner A6. PENDING de servidor no se ve en la cola local. | Datos del PUT siguen. Fotos no READY no vuelven a la cola. | Igual. Banner **no** se incrementa por este flujo (origen Mis trabajos). |
| 9 | Abrir una actuación/trabajo **ya** con fotos READY | Si no hay evidencias abiertas: no está en Completar. Mis trabajos: galería llena, sin A8. | Ver / Editar: galería READY, sin alerta. | Galería READY; GUARDAR FOTOS pide seleccionar más. |
| 10 | Cruzar flujos | Tras A2, el ítem no está en Completar; sí en Mis trabajos → Cargar más fotos. Banner debería bajar (puede tardar 60 s). | CONTINUAR SUBIDA no abre Completar. | No ofrece Finalizar por ahora. |

### Extra para Luis (el modal que le preocupa)

1. Completar un trabajo **con** 2 fotos; cortar red en la segunda.
2. Verificar encabezado exacto: `Trabajo guardado · subí las fotos que faltan`.
3. Verificar botones: **CONTINUAR SUBIDA** y **FINALIZAR POR AHORA**.
4. Tocar **Continuar subida** con red OK: ¿cierra y desaparece del listado?
5. Repetir y tocar **Finalizar por ahora**: ¿sale de Completar? ¿aparece el toast de Mis trabajos? ¿el banner cambia?
6. Comparar con Editar: el confirm al cerrar **no** tiene Finalizar por ahora ni Continuar subida en el *dialog* de salida; Continuar subida es el botón del pie del modal de edición.

### Qué se puede simular con tests (ya existen, no hace falta navegador)

| Tema | Tests |
|------|--------|
| Activación de A1 | `completarTrabajoSoloFotosMode.test.ts`, `completarTrabajoPostErrorRecovery.test.ts` |
| Flujos cierre → fotos | `completarTrabajoMediaSubmit.test.ts`, `completarTrabajoFinalizeFlow` |
| A3 política de cierre | `completarTrabajoModalExitDuringUpload.test.ts` |
| A6 copy | `InspectorFotosPendientesBanner.test.tsx` |
| A8 labels y no repetir PUT | `actuacionEditSaveSession.test.ts` |
| A10 label CONTINUAR SUBIDA | `actuacionManualMediaSave.test.ts`, `InspectorCargarFotosDialog.test.tsx` |
| A7 textos | `MediaUploadProgress.test.tsx` |
| Chip móvil A5 | `completarTrabajoMediaPendingDisplay.test.ts` |

### Qué necesita navegador real

- Cortar intent vs complete vs PUT al bucket.
- X durante XHR.
- Recargar vs solo cerrar modal.
- Banner a los 60 s vs inmediato.
- Escritorio vs móvil en Completar (botón Completar vs SUBIR FOTOS).
- Sensación de «molesta» (A1 + toast A4 + banner A6 a la vez).

---

## 5. Recomendación por aviso

| Id | Recomendación | Riesgo si se cambia mal |
|----|---------------|-------------------------|
| **A1** modo solo fotos | **Mantener.** Es el único modo que dice con claridad «el trabajo ya se guardó». | El inspector da el trabajo por cerrado y no sube evidencias de cierre. |
| **A2** Finalizar por ahora | **Mantener.** Es la válvula explícita. | Sin esto, A1 no tiene salida si no hay fotos en el momento. |
| **A3** salir durante subida | **Ajustar copy** (no quitar): el confirm no deja la subida en segundo plano al salir. | Copy actual invita a creer que Salir sigue subiendo. |
| **A4** toast «Quedan fotos por subir» | **Mantener** o unificar con A1 (un solo mensaje). No quitar A1. | Doble aviso puede molestar; quitar ambos es peor. |
| **A5** chip móvil | **Mantener.** En escritorio, **ajustar** el botón `Completar` → algo como `SUBIR FOTOS` cuando `rowTieneEvidenciasPendientes` (cambio futuro, no este ticket). | En desktop el ítem parece trabajo sin cerrar. |
| **A6** banner | **Ajustar texto** (no es siempre «falla de conexión»). **Mantener** el recordatorio. Refrescar al Finalizar por ahora. | Texto alarmista; banner obsoleto hasta 60 s. |
| **A7** panel progreso | **Mantener.** Distinto de A3. | Sin él no hay feedback de N/Total. |
| **A8** alerta Editar | **Mantener.** Protege el PUT ya hecho y el reintento solo-fotos. | Volver a Guardar cambios repetiría el PUT (regresión de ROBUSTEZ.1). |
| **A9** confirm cerrar Editar | **Mantener.** El texto post-PUT es el que evita perder cola creyendo que «ya estaba». | Cerrar de golpe pierde reintentos locales. |
| **A10** Cargar más fotos | **Mantener** confirm y CONTINUAR SUBIDA. No copiar A1/A2 aquí: el trabajo no se está cerrando. | Mezclar Finalizar por ahora en Mis trabajos cambiaría el ciclo de evidencias obligatorias. |

Ningún aviso se recomienda **eliminar** en este ticket. Los únicos candidatos a alivio de ruido son: (1) no duplicar toast A4 si A1 ya está a la vista; (2) suavizar A6. Eso es decisión de Luis tras QA, no un cambio de código ahora.

---

## 6. Pruebas ejecutadas, no ejecutadas y limitaciones

### Ejecutadas (solo lectura de código + tests unitarios ya en el repo)

- Lectura de `CompletarTrabajoModal.tsx`, `ActuacionDetalleDialog.tsx`, `InspectorCargarFotosDialog.tsx`, banner, store de colas, presenters y filtros de evidencias.
- No se modificó código productivo.
- No se re-ejecutó la batería completa en este ticket; los tests citados en §4 están en el árbol y cubren **condiciones**, no el navegador.

### No ejecutadas (requieren QA de Luis en entorno de prueba)

- Los 10 casos × 3 flujos de §4 en dispositivo/emulador.
- Banner con Finalizar por ahora (retraso de 60 s).
- Escritorio vs móvil en el listado Completar.
- Recarga real vs cierre de modal.
- Offline real vs DevTools.

### Limitaciones

- No se inspeccionó producción ni se escribieron datos.
- `evidencias_pendientes_abiertas` es un flag de cierre de Completar trabajo; un PENDING de **Mis trabajos** no debería reabrir Completar (filtro `upload_origin`). Si el flag quedó prendido y las fotos se completaron por otro canal, A1/A6 pueden quedar **desactualizados** hasta que el backend marque el flag en false (el GET detalle recalcula `solo_fotos` con el resumen).
- Completar: cola local **sí** puede sobrevivir a cerrar el modal en la misma pestaña. Editar / Cargar más fotos: **no**.
- El banner puede mostrar un número viejo si el último `GET` falló (`catch` conserva el valor).
- No hay telemetría: no se puede saber desde el servidor cuántas veces se vio A1 vs A8.

---

## Frases útiles para decidir

- **«Este aviso aparece cuando ya se guardó el trabajo pero hay evidencia de cierre sin confirmar READY»** → A1 + A4 + chip A5 + banner A6. Es el caso de Completar, no el de Editar.
- **«Este otro aviso aparece al intentar salir de Editar con fotos en cola»** → A9. Si el PUT ya salió, el cuerpo dice que la actuación está guardada y que lo no subido no se recupera.
- **«Continuar subida» en Completar** es el botón del pie en A1. **«Continuar subiendo»** es el cancelar de A3 (seguir en el modal). No son el mismo control.
- Cerrar el modal de Completar **pausa**; no sigue en segundo plano. Cerrar o recargar el navegador **borra** la cola local.
