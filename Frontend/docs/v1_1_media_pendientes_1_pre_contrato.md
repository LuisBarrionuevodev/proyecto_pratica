# V1.1-MEDIA-PENDIENTES.1-PRE — Contrato seguro del pendiente de fotos

**Tipo:** diseño / contrato (sin cambios de código productivo, datos, migraciones, configuración, galerías ni pipeline de subida).
**Fecha:** 2026-11-30.
**Escritura realizada:** solo este documento.
**Contraste:** `v1_1_media_pendientes_0_relevamiento.md`, `v1_1_media_robustez_2_aviso_pendientes.md`, `v1_1_media_robustez_0_verificacion.md`, código actual.

**Criterio de aceptación (respuesta breve):** El pendiente de Completar debe ser una **marca explícita de «carga de evidencias de cierre no finalizada»**, no un derivado de «quedan filas PENDING». Hoy `maybe_clear_evidencias_pendientes_abiertas` apaga esa marca en el primer `READY` sin PENDING, y el frontend **trata el flag como obsoleto** si el conteo PENDING es 0. Para no cerrar ajenos ni mentir: **dejar de inferir el cierre en `complete`**; cerrar solo con una operación idempotente distinta (sesión de esta pestaña que acaba de terminar bien, o **Finalizar por ahora** si Luis confirma el significado B). Cola vacía al recargar **no** es «terminé». Cliente viejo, sin esa operación: el trabajo **queda visible** (falso pendiente breve), no invisible. No hay migración ni backfill. Translate y el reintento de Editar quedan fuera.

---

## 1. Contrato actual (archivos y funciones)

### 1.1 Marca y visibilidad

| Recurso | Dónde | Semántica actual |
|---------|--------|------------------|
| `ruta_item.evidencias_pendientes_abiertas` | `app/models/ruta_item.py` | Boolean, default `false`. «Hay evidencias de cierre de Completar pendientes.» |
| `ruta_item.fotos_pendientes_cerradas_at` / `_by_user_id` | mismo modelo | «Finalizar por ahora»: saca el ítem de Completar **aunque** el flag se apague aparte. |
| Visibilidad Completar / banner | `fotos_pendientes_obligatorias_tras_cierre_clause` en `completar_trabajo_pendiente_filters.py` | `FINALIZADO` + flag `true` + `fotos_pendientes_cerradas_at IS NULL`. **No** exige PENDING. |
| Listado | `GET /actuaciones/completar-trabajo/pendientes` → `completar_trabajo_pendientes_list_service.py` | Además filtra `RutaTrabajo.fecha`. Scope: **grupo de ruta**. |
| Banner | `GET .../pendientes/fotos-inspector` → `completar_trabajo_fotos_pendientes_count_service.py` | Mismo clause, **sin fecha**. Poll 60 s + `notifyMediaUploadSessionSettled`. |
| Detalle | `completar_trabajo_detalle_service.py` | Si `fotos_pendientes_cerradas_at` está set: 422 y manda a Mis trabajos. |

`media_resumen.tiene_evidencias_pendientes` copia el flag (salvo Finalizar). `evidencias_pendientes_total` es el **conteo de PENDING origen Completar**, no de la cola local (`media_ruta_item_resumen_service.py`).

### 1.2 Quién enciende la marca

| Paso | Archivo | Condición |
|------|---------|-----------|
| Body de cierre | `buildCompletarTrabajoCierreBody.ts` | `evidencias_pendientes_al_cierre: true` solo si se pide. |
| Modal Guardar | `CompletarTrabajoModal.tsx` → `submitCierreOperativo` | `evidenciasPendientesAlCierre: mediaQueues.hasPendingUpload`. |
| `hasPendingUpload` | `countUploadableQueueItems` en `actuacionManualMediaSave.ts` | Fase `pending` **o** `error` **sin** `archivoId`. **No** cuenta `preparing` / `uploading` / `verifying` ni `error` con `archivoId`. |
| Persistencia | `cerrar_completar_trabajo_idempotente` → `cerrar_completar_trabajo_por_ruta_item` | `marcar_evidencias = bool(evidencias_pendientes_al_cierre)`; si true, `item.evidencias_pendientes_abiertas = True`. Nunca pone false en el cierre. |
| Digest | `digest_cierre_payload` | **Excluye** el campo. Reintento con la misma key sobre ítem ya `FINALIZADO` **no reescribe** el flag. |

Sin fotos en cola al Guardar: **no** se crea pendiente. El servidor no adivina una selección futura.

Si el POST de cierre **no llega** (corte antes de Guardar, o el servidor no persistió): no hay marca. La cola local puede existir; recargar la pierde. Recuperación de red (`tryRecoverCompletarTrabajoTrasErrorRed`) reconsulta detalle; no inventa el flag.

Usuario autenticado: el cierre usa el user de sesión, no un `user_id` del body.

### 1.3 Quién apaga la marca

Solo dos caminos productivos:

1. **`maybe_clear_evidencias_pendientes_abiertas`** (`media_evidencias_pendientes_service.py`), llamado **únicamente** desde `completar_carga_archivo` (`media_complete_service.py`) cuando el archivo pasa de `PENDING` → `READY`. Si el archivo **ya** estaba `READY` (idempotencia), **no** se llama.
2. **`finalizar_fotos_pendientes_por_ahora`** (`media_finalizar_fotos_por_ahora_service.py`): flag `false` + `fotos_pendientes_cerradas_at`.

No hay tests que cubran `maybe_clear` por nombre. El comportamiento se asume vía `complete` + listado/banner. Sí hay tests de Finalizar (`test_media_2c2_finalizar_por_ahora.py`) y de visibilidad con flag (`test_media_2d_pendientes_ratificacion.py`, `test_media_2d1_upload_origin_pendientes.py`).

`maybe_clear` apaga si **no** queda ningún `Archivo` PENDING con origen Completar o `NULL`, **sin importar**:

- cuántos `File` hay en el navegador;
- si el `complete` fue de origen **Mis trabajos** (cualquier `complete` del ítem puede apagar la marca de Completar);
- si otra pestaña sigue eligiendo fotos.

Ese es el hallazgo confirmado de PENDIENTES.0.

### 1.4 Efectos sobre banner, listado y modal (sin tocar fotos ni actas)

Apagar el flag **no** borra READY, PENDING, actas, actuación ni el estado `FINALIZADO`. Solo deja de listar el ítem en Completar y de contarlo en el banner.

**Continuar subida** (`saveLabel` en modo solo fotos, `runCompletarTrabajoSoloEvidenciasFlow`): **no** reenvía `POST /cerrar`. Solo `uploadAll` (mismo pipeline intent → PUT → `complete`). Cada `complete` exitoso puede disparar `maybe_clear`. El modal considera éxito definitivo si la cola local «terminó» **y** `waitForCompletarTrabajoEvidenciasBackendSync` clasifica el detalle como `completo`.

Clasificación (`classifyCompletarTrabajoDetalle` en `completarTrabajoPostErrorRecovery.ts`):

- Mira `evidencias_pendientes_total` (PENDING), **no** el flag.
- Test explícito: *«marca completo si total pendiente es 0 aunque quede flag guardado obsoleto»*.

Consecuencia: el frontend **ya infiere** «terminó» igual que `maybe_clear`. Si solo se deja de apagar el flag, el modal puede cerrar como éxito y el banner **seguir** mostrando el trabajo.

`notifyMediaUploadSessionSettled` **no escribe** servidor: refresca listado y banner. No se llama si la subida se pausó *stale* (`cancelUploadForRutaItem`).

### 1.5 Continuar subida vs Finalizar por ahora

| | Continuar subida | Finalizar por ahora |
|--|------------------|---------------------|
| HTTP | intent / PUT / `complete` (pipeline intacto) | `POST /ruta-items/:id/fotos/finalizar-por-ahora` |
| Marca | Puede apagarse por `maybe_clear` | Flag false + timestamp |
| Cola local | Sigue / reintenta | `clearForActiveRutaItem` |
| READY | Se mantienen | Se mantienen |
| PENDING | Pueden pasar a READY | **No se borran**; dejan de contar para Completar |
| Actas / `FINALIZADO` | Sin cambio | Sin cambio |
| Después | Sigue en Completar si el flag sigue | Sale de Completar; detalle 422; extras por Mis trabajos |
| Copy | — | «El trabajo ya está guardado. No se subirán más fotos por ahora. Podrás agregar fotos después desde Mis trabajos.» |

Finalizar **no** llama `notifyMediaUploadSessionSettled` (hasta 60 s de banner fantasma). Idempotente (`already_closed`). Scope: `assert_current_user_can_access_ruta_item(..., allow_actuacion_assignment=True)` — grupo **o** asignación a la actuación. Inspector ajeno: 403 (`test_finalizar_por_ahora_ajeno_403`). Ítem no `FINALIZADO`: 422.

### 1.6 Permisos hoy (resumen)

| Operación | Scope inspector |
|-----------|-----------------|
| Listado Completar / banner | Solo **grupo de ruta** (`scope_ruta_items_to_inspector`) |
| Cierre alfanumérico | Completar (grupo) |
| Intent / `complete` / GET archivos | Grupo **o** asignación (`allow_actuacion_assignment=True`) |
| Finalizar por ahora | Grupo **o** asignación |

Un inspector en la actuación y no en el grupo puede subir/finalizar fotos y **no** ver el ítem en Completar. No se cambia en este diseño salvo decisión de Luis.

---

## 2. Dónde se pierde hoy la señal de pendiente

| # | Caso | Qué pasa | Señal |
|---|------|----------|--------|
| P1 | 1.ª foto `READY`, resto solo en memoria (sin intent) | `maybe_clear` apaga el flag | **Perdida.** Banner y Completar tratan el trabajo como terminado. |
| P2 | Recarga / cierre de Chrome en P1 | Cola local muere; flag ya false | Igual. Hay que volver a seleccionar; el sistema no sabe cuántas faltaban. |
| P3 | Continuar subida: primer `complete` de N | Igual que P1 | Perdida a mitad de reintento. |
| P4 | `complete` de Mis trabajos con 0 PENDING Completar | `maybe_clear` igual | Una carga extra puede apagar el pendiente de cierre. |
| P5 | POST cerrar nunca llegó | Flag nunca true | **Nunca existió.** No se debe inventar. |
| P6 | `hasPendingUpload` false al Guardar (solo fases en vuelo o `error`+`archivoId`) | Cierre **sin** marca | Pendiente de fotos no registrado. |
| P7 | Classify: flag true + PENDING 0 | Modal «completo» | El cliente **descarta** la marca a propósito. |
| P8 | Finalizar por ahora | Marca y timestamp | Señal de Completar cerrada **a propósito** (hoy = alternativa B). |
| P9 | Ítem de otra fecha | Banner sí / lista del día no | Señal existe; la UI no apunta al trabajo. Fuera del contrato de cierre; no se «pierde» en DB. |

**No es pérdida de fotos READY.** Es pérdida de la **cola operativa**. PENDING huérfanos pueden seguir en DB sin verse en Completar.

Cola vacía tras recargar **no** significa que la carga haya terminado: siempre está vacía. Por eso un ACK basado solo en «cola local vacía» es inseguro.

---

## 3. Comparación de alternativas

Restricciones comunes (todas las opciones viables):

- No rehacer intent / PUT / `complete`.
- No decir cuántas faltan si no está persistido.
- No prometer `File` tras recargar.
- No crear pendiente si no hubo selección al cierre.
- Incertidumbre (GET error, `complete` sin respuesta) → **dejar abierto**, no cerrar.
- Translate y Editar: no tocar.

### A0 — No cambiar

Luis #2 sigue. Camino feliz y Finalizar siguen como ahora.

### A1 — Solo dejar de llamar `maybe_clear` (backend)

| | |
|--|--|
| Gana | Recarga a mitad de cola local: el trabajo **sigue** en Completar y el banner. Sin migración. |
| Pierde | El modal viejo/nuevo sigue clasificando PENDING=0 como `completo` y se cierra; el ítem **reaparece** al refrescar. Camino feliz deja banner hasta Finalizar. `complete` de Mis trabajos ya no apaga Completar (efecto colateral útil). |
| Concurrencia | Nadie cierra el pendiente salvo Finalizar. No cierra ajenos por `complete`. |
| Cliente viejo | Banner residual tras 3/3. Conservador, ruidoso. |
| Veredicto | **Insuficiente como ticket único.** Arregla visibilidad; rompe el cierre automático del modal o lo deja inconsistente con el banner. |

### A2 — Quitar inferencia en `complete` + cierre **explícito** de pendiente (recomendado)

Nueva operación, **distinta** de Finalizar, p. ej. `POST /ruta-items/<id>/fotos/evidencias-cierre/completas` (nombre tentativo):

**Servidor acepta cerrar el flag solo si:**

1. Usuario autenticado con acceso de **Completar** (grupo de ruta; ver decisión de permisos).
2. Ítem `FINALIZADO`, no soft-deleted, ruta PUBLICADA.
3. `fotos_pendientes_cerradas_at IS NULL` (si ya Finalizó, idempotente no-op o 200 `already_closed` sin cambiar timestamp).
4. **No** hay PENDING origen Completar (si los hay, 409/422: aún hay carga incierta en servidor).
5. Idempotente si el flag ya es `false`.

**Servidor no acepta** «0 PENDING» como único criterio disparado desde `complete`.

**Cliente solo llama el ACK si:**

- Esta **sesión JS** acaba de terminar un `uploadAll` (o el flujo equivalente de Continuar subida) **y**
- no queda ítem incompleto en **esta** cola (`hasIncompleteUploadInQueue` = false, incluye `error`+`archivoId` y fases en vuelo) **y**
- el ACK no se dispara al **abrir** el modal con cola vacía (recarga) **y**
- un fallo HTTP del ACK o del detalle **no** se interpreta como éxito (`waitFor…` ya distingue `error`).

**Red de seguridad (sin migración):** si llega un `upload-intent` origen Completar y `fotos_pendientes_cerradas_at` es null, **volver a poner** `evidencias_pendientes_abiertas = true`. Cubre: ACK prematuro + otra pestaña que recién crea intent; no cubre archivos que otra pestaña nunca mandó.

| | |
|--|--|
| Gana | Recarga incompleta: pendiente vivo. Camino feliz misma pestaña: ACK y desaparece. `complete` perdido: flag sigue (no hubo ACK). Reintento de ACK: idempotente. |
| No hace | Recuperar `File` perdidos, contar seleccionadas, cerrar pendientes de **otra pestaña con cola solo local**. |
| Migración | **No.** Se reutiliza el boolean. |
| Cliente viejo | Sin ACK + sin `maybe_clear`: banner queda tras 3/3 hasta Finalizar o actualizar. Aceptable como degradación. |

### A3 — Identificador de intento / generación (migración)

Columna p. ej. `evidencias_carga_generation` incrementada en cierre-con-flag y en cada intent Completar. El ACK manda la generación; se ignora si no coincide.

| Ventaja | Riesgo |
|---------|--------|
| Una pestaña no cierra la carga de otra que ya hizo intent | No cubre cola **sin** intent. Migración, clientes viejos sin header, más superficie. **No en este ticket.** |

### A4 — Persistir `N` seleccionadas al cierre

El servidor no conoce N hoy. Un entero no identifica archivos, se desactualiza si se quitan de la cola, y no recupera bytes. **No.**

### A5 — Solo Finalizar (humano) cierra el pendiente

Sin ACK. `maybe_clear` fuera. El 3/3 deja el trabajo en Completar hasta que el inspector toque Finalizar (o se redefina el botón como «listo»).

Simple y seguro en concurrencia. El camino feliz **siempre** pide un segundo gesto. Mezclar ese gesto con el Finalizar actual (salida a Mis trabajos) es la decisión de Luis (§4 y §7).

### Por qué «cola local vacía» no basta (revisión pedida)

| Situación | Cola vacía | ¿Terminado de verdad? |
|-----------|------------|------------------------|
| Recarga | Sí | No: se perdieron `File` |
| Otra pestaña con selección | Sí en **esta** | No |
| `complete` 200 perdido, cliente en `verifying` | No | Tal vez READY |
| `complete` 200 perdido, cliente limpió por error | Sí | Incerto |
| Cupo / skip al agregar | «Vacía» de lo omitido | Nunca se intentó |
| GET detalle 5xx | — | No se puede afirmar; **no cerrar** |

El ACK de A2 se ancla a **«esta sesión acaba de subir»**, no a «ahora no veo archivos».

---

## 4. Concurrencia, clientes antiguos y permisos

### 4.1 Dos inspectores o pestañas, mismo ítem

Hoy el pendiente es **por ítem**, no por usuario ni pestaña. Cualquier miembro del grupo ve Completar; cualquiera con acceso media puede `complete` y, hoy, apagar el flag para todos.

Con A2:

| Evento | Efecto propuesto |
|--------|------------------|
| Pestaña A ACK, B tiene solo `File` locales | Flag false. B sigue subiendo (pipeline). Si recarga B, esas fotos no están y el pendiente **ya no**. Hueco residual **sin** generación. Mitigación: reabrir flag al intent Completar. |
| Pestaña A ACK, B tiene PENDING | ACK **rechazado** (regla 4). Flag sigue. |
| Pestaña A `complete`, B aún eligiendo | Sin `maybe_clear`, flag sigue hasta ACK o Finalizar. |
| Inspector A Finaliza, B sigue en Completar | Hoy: detalle 422. No cambiar sin Luis. |
| Mis trabajos `complete` | Ya no apaga Completar (si se quita `maybe_clear`). |

No hay ETag / `If-Match` hoy. A3 lo introduciría; no se implementa aquí.

### 4.2 Nueva carga mientras otra sesión cierra

ACK concurrente con intent: el intent debe **reabrir** el flag si Finalizar no está set. Orden: ACK commit vs intent commit — si el ACK gana y el intent ya existía PENDING, el ACK debe fallar (regla 4). Si el intent llega **después**, reopen.

Cliente que ACK y luego el usuario selecciona más **en la misma** pestaña: modo solo fotos ya no aplica (flag false). Esas fotos irían a Mis trabajos o habría que reabrir el flag al agregar (fuera del ticket pequeño; documentar como decisión). Recomendación de implementación: al agregar archivos en Completar con flag false y sin `fotos_pendientes_cerradas_at`, el **próximo intent Completar** reabre (misma red de seguridad). Hasta el intent, un F5 pierde esas nuevas selecciones **y** no hay banner — igual que hoy sin flag.

### 4.3 Varios dispositivos

No hay cola compartida. Cada dispositivo tiene su memoria. El flag es único. El dispositivo que ACK deja al otro sin aviso de Completar. Mismo hueco que dos pestañas, más frecuente en celular + escritorio. A3 ayudaría solo tras intent. **Aceptar en .1** o no ACK automático (A5).

### 4.4 Cliente anterior durante el despliegue

| Orden | Cliente viejo | Cliente nuevo |
|-------|---------------|---------------|
| Backend A2 primero (`maybe_clear` off + ACK) | 3/3: classify `completo`, modal cierra, **banner queda** (falso pendiente). Recarga incompleta: **banner queda** (el arreglo). ACK 404 no aplica. Finalizar sigue. | ACK 200, camino feliz limpio. |
| Frontend primero (ACK contra 404) | Sin cambio (sigue `maybe_clear`). | ACK falla; si se trata 404 como éxito → **cierra mal**. El cliente nuevo debe: ACK opcional; 404/501 → **no** asumir cerrado; esperar backend. |
| Juntos | — | Ideal. |

**No** tratar error de red del ACK como cerrado.

Reintento de ACK: 200 idempotente. Doble click Continuar + ACK: inofensivo.

### 4.5 Confirmación de cierre perdida

| Pérdida | Conservador |
|---------|-------------|
| ACK enviado, 200 no llegó, flag ya false | Reintento ACK → already closed. Listado al refrescar ya no trae el ítem. OK. |
| ACK no llegó, flag true | Banner sigue. Usuario puede Continuar (cola vacía) o Finalizar. **No** auto-cerrar. |
| `complete` 200 perdido, objeto READY | Flag sigue (sin `maybe_clear`). Reconciliación SHA / `complete` idempotente. No ACK hasta cola local coherente. |
| POST cerrar perdido | Sin marca. Recuperación actual por GET detalle. No backfill. |

### 4.6 Sale antes de que el servidor reciba la marca

Si no hubo `evidencias_pendientes_al_cierre=true` persistido: **no hay pendiente**. Correcto: no generar uno «por si acaso» (falsos positivos sobre trabajos sin fotos). El alfanumérico puede estar `FINALIZADO` por recuperación; las fotos no registradas no vuelven.

### 4.7 Quién consulta, mantiene y cierra

Propuesta para el ACK (no implementada): **mismo scope que el listado Completar (grupo)**, no el OR de asignación. Así quien no ve el banner no puede apagarlo. Finalizar hoy permite asignación: **no alinearlo en .1** sin Luis.

Admin: hoy el conteo del banner es 0 (`inspector_id` null). El detalle Completar admin puede ver el modo solo fotos. Fuera del inspector no hay banner. El ACK admin: igual que cierre Completar (sin filtro de grupo). Explicitarlo en el ticket de implementación.

---

## 5. Despliegue y reversión

No consultar ni modificar producción. No limpiezas masivas.

### 5.1 Orden seguro (si backend + frontend)

1. **Backend:** (a) endpoint ACK idempotente; (b) reopen del flag en intent Completar si no hay Finalizar; (c) **dejar de llamar** `maybe_clear` desde `complete`. Un release.
2. **Frontend:** ACK solo tras éxito de **esta** sesión de subida; no ACK al abrir con cola vacía; GET/ACK error → pendiente; no usar classify «flag obsoleto = completo» como cierre de banner (el listado manda).
3. **No** migrar filas existentes. Ítems ya apagados por `maybe_clear` **siguen apagados**. Ítems con flag true siguen abiertos. Sin script de backfill.
4. Comunicar a QA: durante el hueco, un cliente cacheado puede ver banner tras un 3/3 hasta hard refresh o Finalizar.

Si se debe elegir una sola parte primero: **backend**. Arregla la recarga incompleta. El camino feliz viejo degrada a «aviso de más», no a «aviso de menos».

### 5.2 Solo una de las partes

- Solo backend: ver §4.4. No rompe Editar ni Translate. Photos READY intactas.
- Solo frontend (ACK 404): **no cerrar** el pendiente. No apagar `maybe_clear` desde el cliente (no puede). No hay arreglo de recarga.

### 5.3 Reversión

- Restaurar la llamada a `maybe_clear` en `complete`.
- El endpoint ACK puede quedar (idempotente, poco uso) o no enrutarse; no hace falta borrar columnas (no hay migración).
- Frontend: dejar de llamar ACK; classify puede volver al test «flag obsoleto».
- Filas que quedaron con flag true durante A2 **siguen visibles** en Completar: es el estado conservador, no un daño. No apagarlas en masa al revertir.

### 5.4 Compatibilidad

Clientes viejos no mandan ACK. Siguen subiendo igual. Dejan pendientes abiertos más tiempo. Finalizar por ahora sigue siendo la válvula.

No versionar el pipeline de bytes.

---

## 6. Pruebas ejecutadas y plan

### Ejecutadas en este PRE

Solo lectura de docs + código (ciclo del flag, `complete`, classify, Finalizar, scopes). **Ninguna** escritura en base, bucket ni UI. Scripts de traces del .0 no se reejecutaron.

### Plan (base y almacenamiento **aislados**, fotos de prueba, no producción)

Preparar: Inspector A (grupo), Inspector B (otro grupo), opcional Inspector C (misma actuación, otro grupo), 3 archivos distintos por caso. Anotar seleccionadas / `complete` 200 / READY visibles. No cortar red sobre actuaciones reales.

1. **Carga completa de varias fotos** — 3/3 misma pestaña. Tras A2: ACK 200, flag false, sale de Completar y del banner (poll o notify). Un solo cierre alfanumérico. Sin duplicar SHA.
2. **Corte entre dos fotos y recarga** — 1 READY, 2 sin intent, F5. Flag **sigue** true. Ítem en Completar de esa fecha. Miniatura READY. No inventar «faltan 2».
3. **Fallo antes / después del intent** — Offline en `upload-intents` vs PUT/`complete`. Antes: solo cola local. Después: PENDING + flag. Recarga: PENDING no en galería READY; flag sigue.
4. **`complete` con respuesta perdida** — Bloquear respuesta (no el POST). Reintento: idempotente READY. Sin ACK hasta cola coherente. Flag no se apaga por el `complete` solo.
5. **Dos sesiones, cargas distintas** — Dos pestañas o A+C. Una termina y ACK; la otra tiene PENDING → ACK 409 y flag vivo. La otra solo locales: documentar hueco + reopen al intent.
6. **Cliente anterior y nuevo** — Viejo contra backend A2: 3/3 banner residual; recarga incompleta banner presente. Nuevo: ACK. ACK contra backend viejo (404): no tratar como cerrado.
7. **Sin fotos seleccionadas** — Guardar: flag false, no ACK, no banner, modal cierra éxito.
8. **ACK repetido y respuesta perdida** — 200 + `already_closed`. Reintento igual. Timeout: listado/banner deciden, no el toast local.
9. **Finalizar por ahora** — Según A y B de Luis (§4). Hoy (B): sale de Completar, READY quedan, cola se limpia, Mis trabajos para extras. Probar A solo si se aprueba el cambio de significado.
10. **Autorizado / no** — Ajeno 403 en ACK y Finalizar. Grupo 200. Asignación-sin-grupo: comportamiento actual vs ACK (grupo-only).
11. **Regresión** — Editar: Continuar subida / no repetir PUT (`ROBUSTEZ.1`). Cargar más fotos. Completar alfanumérico. Hotfix Translate (`translate="no"`, no `insertBefore`). Un `complete` de Mis trabajos **no** debe sacar un pendiente de Completar ajeno a esa carga.

---

## 7. Decisiones que debe tomar Luis

No se implementa Finalizar ni el ACK hasta estas respuestas.

1. **Finalizar por ahora — A o B**  
   - **A.** El trabajo **sigue** en Completar para retomarlo (el botón no saca de la cola operativa).  
   - **B.** (hoy) El inspector declara que **no agregará más por Completar**; sale de la bandeja; extras por Mis trabajos.  
   Efectos (ambos): READY se quedan; `File` en memoria se descartan al confirmar B (hoy se limpia la cola); PENDING no se borran, dejan de gobernar Completar en B.  
   **Este PRE no elige.**

2. **Camino feliz 3/3** — ¿Debe desaparecer solo el pendiente con ACK automático de esa pestaña (A2), o hace falta un gesto («Listo» / Finalizar) (A5)?

3. **Dos pestañas / dos celulares** — ¿Se acepta que un ACK de uno oculte el pendiente al otro si el otro aún no hizo intent? Si no: A3 (migración) o A5.

4. **Permiso del ACK** — ¿Solo grupo de ruta (como el banner) o también asignación a la actuación (como Finalizar / media)?

5. **Pendientes ya apagados por `maybe_clear` en datos reales** — ¿Se dejan cerrados (recomendado, sin backfill) o hay campaña manual de casos conocidos?

6. **Banner vs listado** — El .1 de implementación **no** hace identidad OT/domicilio (eso es UI posterior). ¿El .1 solo garantiza que el ítem **reaparezca** en Completar?

---

## 8. Ticket de implementación pequeño y seguro

**Nombre tentativo:** `V1.1-MEDIA-PENDIENTES.1` — Dejar de inferir el fin de evidencias en `complete`.

| | |
|--|--|
| **Backend** | Sí. Quitar (o no-op) `maybe_clear` desde `completar_carga_archivo`. Endpoint ACK idempotente. Reopen del flag en intent Completar si no hay Finalizar. Tests de P1, 3/3+ACK, 409 con PENDING, 403 ajeno, Mis trabajos no apaga, idempotencia ACK. |
| **Frontend** | Sí, en el **mismo** arco o inmediatamente después. ACK solo tras `uploadAll` exitoso de **esta** sesión. Nunca al montar con cola vacía. Error de ACK/detalle ≠ éxito. Ajustar `classifyCompletarTrabajoDetalle` / sync para **no** tratar «flag true + PENDING 0» como cierre de bandeja. Continuar subida usa el mismo ACK. |
| **Migración** | **No.** |
| **Fuera** | Galería, preview, copy del banner, chip desktop, IndexedDB, SW, Translate, Editar, cambiar significado de Finalizar, backfill, pipeline de bytes, selectores. |

**Finalizar por ahora:** el .1 **no** cambia su semántica. Si Luis elige A, ese es un ticket aparte (dejar de escribir `fotos_pendientes_cerradas_at` o no usarlo como exclusión).

**Criterio de hecho:** con 3 fotos de prueba, cortar entre la 1 y la 2 y recargar, el trabajo **sigue** en Completar y el banner; las READY se listan al reabrir; no hay contador inventado; 3/3 en una pestaña actualizada **sí** sale de la bandeja; un inspector de otro grupo no cierra el pendiente.

---

## Respuesta al criterio de aceptación

**Cómo mantener visible un trabajo con carga posiblemente incompleta:** no apagar `evidencias_pendientes_abiertas` cuando una foto pasa a `READY`. Esa marca solo se enciende si el cierre llevó fotos seleccionadas. Se apaga con un ACK explícito de **esa** sesión de subida (si Luis quiere cierre automático) o con Finalizar (si confirma B), nunca porque la cola del navegador se vea vacía ni porque falle un GET.

**Sin cerrar pendientes ajenos:** el ACK falla si aún hay PENDING Completar; un intent Completar posterior reabre el flag si no hubo Finalizar. Dos pestañas con archivos **solo locales** siguen siendo un hueco; cerrarlo de verdad pide generación (A3) o no ACK automático (A5). Un inspector fuera del grupo no ve ni debería ACK el banner.

**Sin falsas certezas:** no hay N faltantes; no hay recuperación de `File` tras recargar; incertidumbre deja el pendiente **abierto**.

**Clientes viejos:** degradan a «el aviso dura de más», no a «el aviso no sale». Revertir es volver a `maybe_clear`, sin tocar datos en masa.

Siguiente paso: que Luis cierre §7 (sobre todo Finalizar A/B y si el 3/3 puede ACK solo) y recién ahí se implementa el .1.
