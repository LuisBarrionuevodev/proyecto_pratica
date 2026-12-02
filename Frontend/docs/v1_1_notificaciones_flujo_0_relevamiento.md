# NOTIFICACIONES-FLUJO.0 — Relevamiento del circuito de notificaciones

**Tipo:** relevamiento (sin cambios de código productivo, datos, migraciones, configuración ni históricos).
**Fecha:** 2026-12-02.
**Escritura realizada:** solo este documento.
**Prueba de cómputo:** función pura de días hábiles (sin base de datos). No se ejecutó el botón **Sincronizar vencimientos**, ni el CLI, ni migraciones.

**Criterio de aceptación (respuesta breve):** Hoy una notificación se cierra operativamente solo con una **reinspección presencial realizada**. No existe cierre por documentación presentada. El expediente del modal es siempre `PRORROGA_NOTIFICACION`: el backend **acepta 0 días** y no mueve el vencimiento, pero la UI lo trata como prórroga. El plazo estándar es **5 días hábiles** desde el día hábil **posterior** a la fecha del acta; sábados, domingos y feriados nacionales fijos (incluido el 8 de diciembre) no cuentan. El caso **01/12/2026 → vencimiento 09/12/2026** coincide con esa regla (el 08/12/2026 es feriado). El botón **Sincronizar vencimientos** no recalcula fechas: materializa o anula iniciadores `REINSPECCION_NOTIFICACION`. En `railway.toml` **no** hay cron de este job (sí hay comentario de `cleanup-pending-media`). No se pudo comprobar Railway en vivo.

---

## Vocabulario

| Lo que ve / pide el negocio | Lo que hay en código |
|-----------------------------|----------------------|
| Notificación (acta) | Tabla `notificacion` + `actuaciones.notificacion_id` |
| Motivos de la notificación | Relación N:N `notificacion_motivo` → catálogo `motivo` (`id` + `nombre`) |
| Plazo legal | `notificacion.plazo_dias` (default 5, persistido por fila) |
| Prórroga | Filas `expediente.tipo_expediente = PRORROGA_NOTIFICACION` + suma en `notificacion.prorroga_dias` |
| Vencimiento | `notificacion.fecha_vencimiento` (persistido; no lo toca el sync) |
| Días restantes | Calculados en cada GET: hábiles inclusive desde hoy hasta `fecha_vencimiento` |
| En plazo / Por vencer | Slice `plazo_slice` sobre `dias_restantes` (≥5 / 1–4) |
| Pendiente reinspección | Iniciador `REINSPECCION_NOTIFICACION` en `PENDIENTE` o `PLANIFICADO`, notificación vencida operativa (`fecha_vencimiento <= hoy`) |
| Gestionar en ruta | Alta a pool / ruta desde la bandeja de pendiente reinspección |
| Sincronizar vencimientos | POST que corre `sync_iniciadores_reinspeccion_notificacion` |
| Faltas subsanadas | `notificacion_resultado_reinspeccion.faltas_subsanadas` ligado a una **actuación de visita** |
| Historial | GET `pendientes/expediente` canal `notificacion` por período / búsqueda, no un estado distinto |

---

## 1. Mapa del flujo actual (con referencias)

```
Cargar / Completar visita de origen
  → attach_notificacion + inicializar_timing_notificacion
  → notificacion (plazo_dias=5, fecha_vencimiento calculada)
        │
        ├─ En plazo (dias_restantes ≥ 5)     GET pendientes/expediente?plazo_slice=en_plazo
        ├─ Por vencer (1–4)                  GET pendientes/expediente?plazo_slice=por_vencer
        │     acciones: Dar prórroga (expediente PRORROGA_NOTIFICACION)
        │
        └─ Al vencer (fecha_vencimiento <= hoy)
              sync (botón / CLI / post-commit de cargar o completar)
              → IniciadorRuta REINSPECCION_NOTIFICACION PENDIENTE
              → tab Pendiente reinspección
                    acciones: Gestionar en ruta / Dar prórroga
                    │
                    ├─ Prórroga con días > 0 y vencimiento futuro
                    │     → iniciador PENDIENTE sin ítem de ruta se ANULA
                    │     → vuelve a En plazo / Por vencer
                    │
                    └─ Completar trabajo (visita REALIZADO)
                          → iniciador CUMPLIDO
                          → NotificacionResultadoReinspeccion (faltas sí/no)
                          → sale de pendientes
                          → Historial: Faltas subsanadas / no subsanadas / reinspección sin resultado
```

Archivos núcleo:

| Capa | Archivo |
|------|---------|
| Modelo notificación | `Backend/app/models/notificacion.py` |
| Motivos | `Backend/app/models/notificacion_motivo.py`, `Backend/app/models/motivo.py`, `Backend/app/domains/catalogos/canonical/motivos.py` |
| Alta del acta | `Backend/app/domains/actuaciones/attach/notificacion.py` |
| Plazo / vencimiento | `Backend/app/domains/actuaciones/services/notificacion_timing_service.py`, `Backend/app/shared/utils/business_days_ar.py`, `Backend/app/shared/utils/feriados_nacionales_ar.py` |
| Expediente de prórroga | `Backend/app/domains/actuaciones/services/expediente_completion_service.py` |
| Edición de prórroga | `Backend/app/domains/actuaciones/services/notificacion_plazo_expediente_edit_service.py` |
| Sync / cola de reinspección | `Backend/app/domains/actuaciones/pipelines/sync_notificaciones_vencidas.py`, `Backend/app/domains/actuaciones/services/notificacion_iniciador_service.py` |
| Bandejas | `Backend/app/domains/actuaciones/services/pendientes_service.py`, `Backend/app/domains/actuaciones/routes/pendientes_notificacion.py` |
| Completar visita | `Backend/app/domains/actuaciones/services/acta_seguimiento_cierre_service.py` |
| Resultado de faltas | `Backend/app/models/notificacion_resultado_reinspeccion.py` |
| UI gestión | `Frontend/src/Containers/GestionNotificacion/GestionNotificacionPage.tsx` |
| Modal plazos / expedientes | `Frontend/src/Containers/GestionNotificacion/components/NotificacionDetalleDocumentalDialog.tsx` |

### 1.1 Cómo se crea la notificación

Confirmado en `attach_notificacion`:

- El acta vive en `notificacion` con unicidad `(numero_acta, anio)`.
- Debe haber **al menos un motivo** de catálogo (`get_motivo_o_falla`). Sin motivos: `ValueError`.
- Motivos canónicos de notificación (`MOTIVOS_NOTIFICACION_CANONICOS`): **Carnet de Sanidad**, **Desinfeccion**, **Refacciones**. El identificador operativo es el `id` de `motivo`, no el texto de la grilla.
- `inicializar_timing_notificacion` setea `plazo_dias = 5` si viene vacío, `prorroga_dias = 0`, `fecha_notificacion = actuación.fecha` y calcula `fecha_vencimiento`.
- Post-commit de Cargar actuación y de Completar trabajo llama `ejecutar_sync_reinspeccion_notificacion_post_cargar_actuacion_canal` (`cargar_actuacion_post_commit.py`): sync **global** idempotente de vencidas. Si esa corrida falla, el acta igual quedó guardada; queda log y hay que reintentar sync.

No se crea iniciador ni ítem de ruta en el alta, salvo que la notificación **ya esté vencida** ese mismo día (el post-commit puede materializarla).

### 1.2 Pestañas y contadores

Confirmado en `gestionNotificacionPlazo.ts` + `notificacion_plazo_slice.py` (mismos umbrales):

| Tab (UI) | Slice | Fuente | Criterio | Contador |
|----------|-------|--------|----------|----------|
| En plazo | `en_plazo` | `GET /actuaciones/pendientes/expediente?source_type=notificacion&plazo_slice=en_plazo` | `dias_restantes ≥ 5` | `meta.total` del GET (cache de base) |
| Por vencer | `por_vencer` | idem, `plazo_slice=por_vencer` | `1 ≤ dias_restantes ≤ 4` | igual |
| Pendiente reinspección | `vencidas_o_hoy` | `GET /actuaciones/pendientes-notificacion` | iniciador `PENDIENTE`/`PLANIFICADO` y `fecha_vencimiento ≤ hoy`, sin reinspección REALIZADO | `operativeBaseTotals.reinspeccion` |
| Historial de notificaciones | `total` | `GET pendientes/expediente` canal notificación, **después** de Filtrar | período, distrito y/o búsqueda; no es “todas las pendientes” | paginación server-side (`historialMeta.total`) |

La tab Historial **no carga sola**: exige período, distrito o búsqueda específica.

Filtros operativos actuales (En plazo / Por vencer / Pendiente): desde, hasta, Nº notificación exacto, calle. **No hay filtro por motivo** en esas tres tabs.

Filtros de historial: mes/año o rango, distrito, contribuyente, calle, Nº notificación, **un motivo por `motivo_id`** (catálogo `fetchMotivos`). Ese `motivo_id` significa “la notificación **incluye** ese motivo”, no “es el único”.

Paginación:

- Operativa: el GET **no manda página**; trae el slice completo y MRT pagina en cliente.
- Historial: `page` / `page_size` en servidor (`gestionNotificacionFiltros4.test.ts`).

### 1.3 Estados de la notificación y del iniciador

La tabla `notificacion` **no tiene** un enum de estado de trámite. El “estado” se deriva:

| Señal | Dónde |
|-------|--------|
| En plazo / por vencer / vencida | `fecha_vencimiento` vs hoy (`dias_restantes`) |
| En cola de ruta | existencia de `IniciadorRuta` tipo `REINSPECCION_NOTIFICACION` |
| En pool / ruta | `estado_operativo_pool` (`notificacion_estado_operativo_pool_service.py`) |
| Cerrada por visita | iniciador `CUMPLIDO` + (opcional) `NotificacionResultadoReinspeccion` |
| Anulada por prórroga | iniciador `ANULADO` (`cerrado_motivo = SYNC_REINSPECCION_NOTIF_REVOCADA`) |

Estados de iniciador que **bloquean** crear otro para la misma notificación: todo lo que no está en `inactive_estados()` (`PENDIENTE`, `PLANIFICADO`, `EN_EJECUCION`, `CUMPLIDO`, `NO_REALIZADO_REPROGRAMAR`). No bloquean: `ANULADO`, `CERRADO`, `CERRADO_NO_EXISTE_LOCAL`.

Eventos que cambian eso:

| Evento | Efecto |
|--------|--------|
| Alta de acta | timing inicial; sync post-commit si ya venció |
| Alta/edición/baja de prórroga | recalcula `fecha_vencimiento`; puede anular iniciador PENDIENTE **sin** ítem de ruta |
| Sync vencidas | crea iniciadores elegibles; anula PENDIENTE obsoletos sin ítem |
| Agregar a ruta | pool / `PLANIFICADO` / ítem; **bloquea prórroga en UI** (`estaBloqueadoParaGestionDocumental`) |
| Completar REALIZADO | `CUMPLIDO`; sale de pendiente; historial toma la visita |
| Completar NO_REALIZADO reencolable | no cuenta como reinspección exitosa; puede volver a pendiente |
| NO_EXISTE_LOCAL | cierre lógico del iniciador (`CERRADO_NO_EXISTE_LOCAL`); no reprogramar |

### 1.4 Relación entre entidades

- **Actuación de origen** (inspección o verificar e informar con nueva inspección) → `notificacion_id`.
- **Contribuyente / establecimiento**: vía `actuaciones.domicilio_id` → `domicilio` → contribuyente / rubro. El iniciador copia domicilio operativo.
- **Expediente de plazo**: N filas `PRORROGA_NOTIFICACION` por notificación (`expediente.notificacion_id`). No es el expediente de envío de comprobación (`ENVIO_ACTA`).
- **Ruta**: `IniciadorRuta` → `RutaPoolDia` / `RutaItem` → `RutaTrabajo`.
- **Reinspección**: actuación `tipo = REINSPECCION` ligada al ítem; el cierre copia `notificacion_id` de origen. Resultado de faltas en tabla aparte, **exigiendo** `actuacion_id` e `inspeccion_id`.

Actuación mixta (notificación + comprobación en la misma fila): los canales siguen en paralelo. El vencimiento de la notificación **no** se suprime por tener comprobación (PR3 en `notificacion_iniciador_service.py`).

### 1.5 Cuándo entra a ruta

Confirmado: no hay “gestionar en ruta” sobre En plazo / Por vencer. Solo sobre **Pendiente reinspección**, que exige:

1. `fecha_vencimiento <= hoy`
2. Sync (u otro disparador) creó iniciador `REINSPECCION_NOTIFICACION`
3. Sin reinspección `FINALIZADO`+`REALIZADO`
4. Listado de lectura también filtra vencida operativa, así una prórroga futura saca la fila **aunque el sync aún no haya corrido**

`Gestionar en ruta` (`OperRutaPoolAccionesCell`): pendiente o en_pool → agregar a ruta/grupo. En pool o ruta borrador/publicada: **Dar prórroga queda bloqueado** (“primero sacalo del pool/ruta”).

### 1.6 Completar una reinspección

Confirmado en Completar trabajo + `acta_seguimiento_cierre_service.py`:

- Con visita realizada y acta de inspección, **es obligatorio** informar `faltas_notificacion_subsanadas` (sí/no).
- Se persiste `NotificacionResultadoReinspeccion` (`faltas_subsanadas`, `fecha_verificacion`, `created_by_user_id`).
- El iniciador pasa a `CUMPLIDO` (cierre de cola). **No** se crea otro iniciador: `CUMPLIDO` bloquea rematerialización.
- Si las faltas **no** se subsanaron, en la misma visita se puede labrar comprobación (flujo administrativo aparte). Eso no reabre la cola de notificación.
- Si hay contraproducencia de visita no realizada (local cerrado, clima, etc.): no se cargan actas ni faltas; reencola o cierra por no existe local. Esos intentos **no** cuentan como reinspección exitosa para el listado.

No hay camino de “cerrar sin visita”.

### 1.7 Historial

`build_seguimiento_notificacion_por_actuacion_id`:

| `seguimiento_notificacion.estado` | Chip UI actual |
|-----------------------------------|----------------|
| `FALTAS_SUBSANADAS` | Faltas subsanadas |
| `FALTAS_NO_SUBSANADAS` | Faltas no subsanadas |
| `REINSPECCION_REALIZADA_SIN_RESULTADO` | Reinspección realizada |
| `SIN_REINSPECCION` | Sin reinspección registrada |

El detalle del modal arma filas de **visita** (fecha, OT, inspectores, actas, motivos de comprobación). Si no hay visita, no inventa números de acta; muestra “—”. **No existe** un estado de cierre documental.

La columna no distingue “subsanadas por documentación”. Hace falta un valor nuevo de `estado` (o un campo `via`) para no reutilizar `FALTAS_SUBSANADAS` y no mostrar OT/acta inventadas.

### 1.8 Roles y permisos

Confirmado en frontend (`roles.ts`, `accessConfig.ts`):

| Rol | `/gestionNotificacion` |
|-----|------------------------|
| `admin` | Sí (menú e Inicio) |
| `usuario` | Sí (todo excepto gestión de usuarios) |
| `relevador` (inspector) | No (rutas permitidas: actuaciones, completar, indicadores, mapa, perfil) |
| `relevamiento` | No |

Backend: JWT en lecturas `/actuaciones/*` y en el POST de sync (fase 1). El inspector tiene denegado `/actuaciones/pendientes…` (`role_permissions.py`). El POST de sync **no** distingue admin vs usuario: cualquier JWT que pase el guard puede dispararlo (rate limit 10/hora por IP). El actor se toma del JWT (`get_current_user_id`), no del body.

No hay permiso fino “solo cerrar documental” / “solo corregir cierre”. Hoy no existe esa acción. Corregir faltas de una visita ya hecha: gestión/edición de actuación (`acta_seguimiento_gestion_service.py`), no un flujo de deshacer documental.

**Supuesto (no verificado en producción):** los usuarios de mesa de notificaciones usan rol `usuario` o `admin`. No se auditó el padrón real.

### 1.9 Indicadores, exportaciones, reportes

Confirmado:

- KPI `reinspecciones_notificacion_realizadas`: visitas `REALIZADO` cuyo iniciador/tipo cae en bucket `REINSPECCION_NOTIFICACION` (`indicadores_ejecutivo_service.py`). Un cierre documental **sin** esa visita **no** debería sumar (hoy no hay forma de crearlo; hay que diseñarlo para que siga sin sumar).
- KPI de notificación **labrada**: filtros que excluyen el `notificacion_id` referencial de origen en la visita de reinspección (`notificacion_labrada_kpi_filters.py`).
- Exportar datos: fetch completo (no la página visible). Historial respeta filtros aplicados incluido `motivo_id`. Operativa exporta el slice, **sin** motivo. PDF/Excel en `exportNotificacionesDataset.ts`.
- La tab Pendiente reinspección **oculta** el botón Exportar en la UI actual.

---

## 2. Cálculo del plazo y vencimiento

### 2.1 Plazo estándar: cinco días hábiles

**Confirmado.** `DEFAULT_PLAZO_DIAS = 5` en `notificacion_timing_service.py`; columna `notificacion.plazo_dias` default 5; UI “Plazo legal (días hábiles)”.

No es configurable por pantalla. Cambiar el default de código **no** reescribe filas ya persistidas (`plazo_dias` es por notificación).

### 2.2 Desde qué día corre

**Confirmado** (`business_days_ar.py`):

1. El día de `fecha_notificacion` **no cuenta**.
2. El día 1 del plazo es el **próximo día hábil posterior**.
3. Se cuentan `plazo_dias` hábiles inclusive desde ese inicio.

### 2.3 Sábados, domingos y feriados

No hábil = sábado, domingo o feriado nacional de `feriados_nacionales_ar.py`:

- Fijos: 1/1, 24/3, 2/4, 1/5, 25/5, 17/6, 20/6, 9/7, **8/12 (Inmaculada Concepción)**, 25/12.
- Móviles: lunes y martes de Carnaval, Viernes Santo (Pascua Meeus/Jones/Butcher).
- `EXTRA_DATES_BY_YEAR` está **vacío**: no hay puentes ni feriados municipales.

Fuente: módulo estático en código, no ANSES, no tabla administrativa, no API.

### 2.4 Días restantes

`_dias_restantes_desde_vencimiento`: si `fecha_vencimiento < hoy` → 0; si no, hábiles **inclusive** de hoy hasta el vencimiento.

El comentario de UI (“el API devuelve 0 si vence hoy”) **no coincide** con el backend: el día del vencimiento, si es hábil, `dias_restantes = 1`. Ese día la fila puede estar en **Por vencer** y, si el sync ya corrió, también en **Pendiente reinspección** (`fecha_vencimiento <= hoy`).

El día del acta, `dias_restantes` puede ser **6** con plazo 5, porque cuenta el día de la notificación (que el plazo no usa). Confirmado con la función el 2026-12-01 → vencimiento 2026-12-09: `contar_dias_habiles_inclusive(2026-12-01, 2026-12-09) = 6`.

### 2.5 Prórrogas

Motor `calcular_vencimiento_notificacion_con_prorrogas` / `aplicar_prorroga_a_vencimiento_acumulado`:

- Cadena cronológica de expedientes activos.
- Si al `fecha_expediente` **aún no había vencido**: suma hábiles **después** del vencimiento vigente (el día de vencimiento no cuenta en la extensión).
- Si **ya estaba vencida** a esa fecha: `plazo_otorgado` hábiles desde la fecha del expediente (mismo criterio: ese día no cuenta).
- `plazo_otorgado <= 0`: **no cambia** el vencimiento (`sumar_dias_habiles_posteriores_a_fecha` y el `if plazo <= 0: return vencimiento_actual`).

Alta y PATCH aceptan `>= 0` (`_parse_prorroga_payload`, schema `ge=0`, UI “0 o más”). Tests: `test_pendiente_reinspeccion_prorroga_insuficiente_sigue_pendiente` (0 días, vencimiento y iniciador intactos).

Solo el **último** expediente activo se edita o borra. Si la reinspección ya se usó (`CUMPLIDO` / ítem REALIZADO / actuación REINSPECCION): 400, no se toca el plazo.

### 2.6 Si ya está en una ruta

La anulación por prórroga / sync **solo** aplica a iniciadores `PENDIENTE` **sin** `RutaItem` activo. Si hay pool o ruta (borrador, publicada, en curso, con inspectores): el iniciador **sigue**. La UI además bloquea Dar prórroga hasta sacarlo del pool/ruta.

Supuesto razonable, no hay test de “prórroga con ítem en ruta publicada”: el vencimiento en `notificacion` sí se recalcularía si se pudiera editar el expediente; la cola no se revoca. Hoy la UI impide esa edición mientras está en pool/ruta.

### 2.7 Ejemplos ejecutados (función pura, 2026)

| Fecha de notificación | Día | Vencimiento con 5 hábiles | Notas |
|-----------------------|-----|---------------------------|--------|
| 2026-03-09 | lunes | 2026-03-16 | test existente |
| 2026-03-06 | viernes | 2026-03-13 | salta sábado/domingo |
| 2026-11-27 | viernes | 2026-12-04 | corrida en este relevamiento |
| 2026-11-28 | sábado | 2026-12-04 | el plazo arranca el lunes 30 |
| 2026-11-29 | domingo | 2026-12-04 | igual |
| 2026-11-30 | lunes | 2026-12-07 | 1–4 dic + 7 dic (el 8 no entra: es el 6.º hábil) |
| **2026-12-01** | **martes** | **2026-12-09** | ver §2.8 |

### 2.8 Caso 01/12/2026, vencimiento 09/12/2026, plazo 5

No se dedujo de una captura. Se ejecutó `calcular_fecha_vencimiento_notificacion_habiles(date(2026,12,1), 5)`.

Desglose:

| Fecha | Qué es | Cuenta |
|-------|--------|--------|
| 01/12 mar | día del acta | no |
| 02/12 mié | hábil 1 | sí |
| 03/12 jue | hábil 2 | sí |
| 04/12 vie | hábil 3 | sí |
| 05–06/12 | sábado y domingo | no |
| 07/12 lun | hábil 4 | sí |
| **08/12 mar** | **feriado Inmaculada Concepción** | **no** |
| **09/12 mié** | **hábil 5 = vencimiento** | sí |

Si alguien contara 5 hábiles sin saltar el 8/12, llegaría al 08/12. Si contara el 01/12 como día 1, llegaría al 07/12. El 09/12 es exactamente “día del acta no cuenta + 5 hábiles + feriado 8/12”.

---

## 3. Botón Sincronizar vencimientos

### 3.1 Qué invoca

UI: `postSyncNotificacionesVencidas` → `POST /actuaciones/pendientes/sync-notificaciones-vencidas`.

Ruta: `pendientes_sync_notificaciones_vencidas.py` → `run_sync_notificaciones_vencidas` → `sync_iniciadores_reinspeccion_notificacion`.

**No modifica** `fecha_vencimiento`, `plazo_dias` ni `dias_restantes`. Solo:

- **Crea** iniciadores `REINSPECCION_NOTIFICACION` `PENDIENTE` para notificaciones vencidas elegibles.
- **Anula** iniciadores `PENDIENTE` sin ítem de ruta si la notificación ya no está vencida (prórroga, borrada, sin fecha).
- Idempotencia: índice único funcional `uq_iniciador_ruta_reinsp_notif_vencida_key`; colisiones → `collisions_idempotent`.

Respuesta 200: `status`, `created`, `eligible_notificaciones`, `skipped_already_blocking`, `collisions_idempotent`, `revoked`, `elapsed_ms`, `started_at`. El tipo TS del front **no declara** `revoked` (el JSON sí lo trae).

Rate limit: 10/hora por IP (`RATE_LIMIT_SYNC_NOTIFICACIONES_VENCIDAS`). 401 sin JWT. 429. 500 genérico si falla.

Tras éxito, la UI invalida caches de las tres tabs operativas y recarga la activa.

### 3.2 Comando / tarea automática equivalente

Sí, **en código**:

- `flask sync-notificaciones-vencidas --actor-user-id N`
- `python -m app.domains.actuaciones.pipelines.sync_notificaciones_vencidas --actor-user-id N`
- Runbook `Backend/docs/ops_sync_notificaciones_vencidas.md` (Task Scheduler Windows cada 10 min)
- Wrapper `Backend/scripts/run_sync_notificaciones_vencidas.ps1`

El wrapper **no pasa** `--actor-user-id`, y el módulo lo exige. Una tarea que use ese `.ps1` tal cual **fallaría** al parsear argumentos. No se ejecutó el script.

Flag transitorio `SYNC_NOTIFICACIONES_VENCIDAS_ON_READ=1`: algunos GET materializan al leer. Documentado como desaconsejado en producción.

Otros disparadores confirmados: post-commit de Cargar actuación y Completar trabajo (sync global; si falla, el alta/cierre ya commitió).

### 3.3 Railway / producción

**Automatización en código:** sí (CLI + pipeline + POST + post-commit).

**Automatización confirmada en producción:** **no**. En `Backend/railway.toml` el `startCommand` es `flask db upgrade` + gunicorn. El único cron comentado es `cleanup-pending-media`, no el sync de notificaciones. No hay servicio cron de este job en el repo.

Para verificarlo sin escribir datos haría falta, con acceso de solo lectura al proyecto Railway:

1. Lista de Cron Jobs / servicios y su schedule.
2. Variables: `SYNC_NOTIFICACIONES_VENCIDAS_ON_READ`, `RATE_LIMIT_STORAGE_URI`.
3. Logs recientes de líneas `sync_reinspeccion_notificacion_inicio` / `_fin` (sin copiar secretos).

Este relevamiento **no** tuvo sesión Railway válida. No se puede afirmar que el job corra solo en prod.

### 3.4 Si no corre, falla, se duplica o coincide con otra gestión

| Situación | Efecto confirmado |
|-----------|-------------------|
| No corre nunca | Las vencidas no aparecen en Pendiente reinspección hasta un POST, un CLI o un post-commit de cargar/completar. En plazo/Por vencer siguen mostrando `dias_restantes` (eso no depende del sync). |
| Falla a mitad | Un solo `commit` al final si `created > 0` o `revoked > 0`. Excepción antes → no persiste el lote. IntegrityError por fila → skip. |
| Dos veces seguidas | Segunda corrida: `skipped_already_blocking` / `collisions_idempotent`; no duplica iniciador bloqueante. |
| Coincide con prórroga | La prórroga ya llama `revoke_reinspeccion_notificacion_iniciadores_obsoletos` en la misma transacción. El sync posterior ve vencimiento nuevo. Carrera: índice único. |
| Coincide con completar visita | `CUMPLIDO` bloquea nueva materialización. |

### 3.5 ¿Conservar el botón?

Recomendación de este relevamiento (no es decisión de producto): **conservarlo como respaldo** mientras no esté demostrado un cron en Railway y un monitoreo. No recalcula vencimientos: el nombre del botón induce a pensar que “arregla fechas”. Si se deja, conviene aclarar en UI que actualiza la **cola de reinspección**, no las fechas. Retirarlo solo cuando haya job periódico verificado y alerta si deja de correr.

---

## 4. Cierre por documentación presentada (brecha)

### 4.1 Qué pide el negocio (acordado)

Persona autorizada revisa expediente, **confirma expresamente**, cierra la notificación **sin visita**. Independiente de motivos (Refacciones no bloquea). Registrar expediente **no** cierra solo. Trazabilidad de quién y cuándo. Sale de pendientes. No crea ni cuenta reinspección, OT, acta ni visita.

Historial propuesto:

- Faltas subsanadas (mediante reinspección) — datos de la visita.
- Faltas subsanadas (por documentación presentada) — expediente y gestión, **sin** inventar visita.

### 4.2 Qué hay hoy

No hay acción, permiso, tipo de expediente ni fila de resultado sin `actuacion_id`. `NotificacionResultadoReinspeccion.actuacion_id` es `nullable=False` y único. El seguimiento historial **solo** nace de una actuación `REINSPECCION` vinculada.

Cerrar “a mano” con una visita ficticia rompería indicadores, exportaciones y el propio historial. **No es una opción.**

### 4.3 Casos a cubrir (relevados)

| Caso | Comportamiento actual | Implicancia del cierre documental |
|------|----------------------|-----------------------------------|
| En plazo / por vencer | Solo prórroga | Debe quitarla de esas tabs (p. ej. dejar de clasificar por vencimiento y marcar cierre) |
| Pendiente reinspección | Iniciador vivo | Hay que **anular/cerrar** el iniciador sin ítem REALIZADO |
| Varios motivos | Se notifican juntos; el resultado de faltas es **un bool por visita**, no por motivo | Ver decisión Luis §9 |
| Expediente ya cargado como prórroga | Sigue `PRORROGA_NOTIFICACION` | Reutilizar o vincular; no duplicar número/año (409 “Ese expediente ya existe”) |
| Expediente nuevo | Alta actual = prórroga | El alta de expediente de cierre debe ser otro tipo o un paso de “resolver” distinto |
| Ruta borrador / pool | Prórroga bloqueada | Cerrar exigiría sacar de pool/ruta o cancelar ítem **sin** visita |
| Ruta publicada / en curso / asignada | Ítem activo; sync no anula | Política: ¿bloquear el cierre hasta desasignar, o cancelar el ítem con motivo administrativo? |
| Visita ya REALIZADO | `CUMPLIDO`; historial de visita | El cierre documental **no aplica** (ya hay reinspección). Corregir faltas = edición de actuación |
| Dos usuarios a la vez | Expediente: 409 por número; sync: único | El cierre documental necesita unicidad por `notificacion_id` (un cierre vigente) y rechazo 409 si ya está cerrada o en visita |

### 4.4 Corregir un cierre equivocado

Hoy no hay “deshacer cierre documental”. Para visitas, la edición de faltas queda auditada (`updated_by_user_id` en resultado). Hace falta, en un ticket posterior: permiso explícito, reabrir cola o no, y no borrar físicamente.

### 4.5 ¿El modelo actual alcanza?

**No**, si se quiere distinguir las dos vías sin inventar visita.

Hace falta como mínimo:

- Un registro de cierre administrativo (tabla nueva **o** ampliar resultado con `actuacion_id` nullable + `via` + `expediente_id`). Lo más limpio: tabla `notificacion_cierre_documental` (o enum `via` en una tabla de cierre unificada) con `notificacion_id`, `expediente_id`, `created_by_user_id`, timestamps, `deleted_at` / anulación.
- Estado de iniciador inactivo que no sea `CUMPLIDO` por visita (p. ej. `CERRADO` con `cerrado_motivo` documental) para no contabilizar reinspección.
- Nuevo `seguimiento_notificacion.estado`, p. ej. `FALTAS_SUBSANADAS_DOCUMENTAL`.
- Regla de elegibilidad del sync: notificación con cierre documental vigente **no** es elegible.

Migración Alembic. Históricos de visita **no se reescriben**.

### 4.6 Alternativa: resolución parcial por motivo vs cierre completo

**No decidido.** Ver §9.

Consecuencia de etapa 1 “cierra toda la notificación”: más simple, un bool/vía, sale de pendientes de una vez, no modela “Refacciones ok / Carnet pendiente”.

Consecuencia de resolución por motivo: tabla puente o flags por `motivo_id`, tabs y KPIs más complejos, reinspección residual solo de motivos abiertos, sync y ruta deben filtrar por motivo pendiente. No hay soporte actual (el resultado es un bool).

---

## 5. Filtro por motivos (Todos / Solo refacciones / Sin refacciones)

Pedido:

| Opción | Resultado |
|--------|-----------|
| Todos | Sin filtro de composición |
| Solo refacciones | El único motivo es Refacciones |
| Sin refacciones | No tienen el motivo Refacciones |

Una con **Refacciones y otro** entra solo en **Todos**.

### 5.1 Cómo se identifica Refacciones

No usar el texto visible de las tres columnas de la grilla como única fuente (`notificacion_motivo_1..3` / `motivo_q` substring). El canónico es el nombre de catálogo **`Refacciones`** (`MOTIVOS_NOTIFICACION_CANONICOS`) resuelto a `motivo.id` en esa base. Semillas en `run.py` / `seed_canonical_service.py`. El `id` puede diferir entre entornos: el filtro debe resolver por nombre canónico (o id configurado), no hardcodear un id.

El filtro historial actual `motivo_id` es **“contiene ese motivo”**. Una notificación Refacciones+Carnet **aparecería** si se elige Refacciones. Eso **no** sirve para “Solo refacciones”. Hay que agregar un parámetro nuevo (p. ej. `motivo_composicion=todos\|solo_refacciones\|sin_refacciones`), no reciclar `motivo_id`.

El filtro **no** habilita ni bloquea el cierre documental.

### 5.2 ¿Front o back?

| Superficie | Paginación hoy | Recomendación |
|------------|----------------|---------------|
| En plazo / Por vencer / Pendiente | Slice completo en cliente | Backend igual, para que **contadores**, export y cache coincidan |
| Historial | Server-side | **Obligatorio en backend**; si no, la página 1 miente |
| Export | Fetch completo | Debe reutilizar el mismo parámetro |

Filtro solo en front: barato en operativa si el slice ya está en memoria, **roto** en historial y en totales de tabs. No conviene.

Desempeño: join a `notificacion_motivo` + `HAVING COUNT` / `NOT EXISTS`. Volumen de operativa es el slice de plazo, no toda la historia; historial ya pagina.

---

## 6. Expediente sin ampliar plazo

### 6.1 ¿Aceptan 0 días?

**Sí**, alta y edición. Default del modal de alta: `prorrogaDias = "0"`. Motor no mueve vencimiento. Tests de 0 días en `test_notificacion_prorroga_motor.py` y PATCH en `test_notificacion_plazo_expediente_edit.py`.

Sigue siendo `tipo_expediente = PRORROGA_NOTIFICACION`. El overline del modal es “Plazos y prórrogas”. El toast no dice “se otorgó prórroga” de forma explícita si no volvió a En plazo (`Expediente registrado correctamente.`), pero el objeto sigue llamándose prórroga.

### 6.2 Cómo se vinculan

`expediente.notificacion_id` + `prorroga_dias_otorgados`. Número+año únicos entre vigentes. Soft delete + reactivación si se reusa el mismo número/año en la misma notificación.

Antes o después del vencimiento: ambos permitidos. 0 días después: iniciador **sigue** PENDIENTE (test `prorroga_insuficiente`). 0 días antes: vencimiento original; **no** entra a ruta antes de tiempo (el iniciador solo nace al vencer).

Si ya hay ruta o reinspección en curso: UI bloquea prórroga en pool/ruta; backend bloquea editar si la reinspección ya se usó.

### 6.3 Representación

Opciones (sin decidir):

**A.** Seguir usando `PRORROGA_NOTIFICACION` con 0 días. Costo bajo. Riesgo: historial y reportes cuentan “plazos otorgados” como cantidad de expedientes (`plazos_otorgados = len(items)`), no como días; un 0 días **suma al contador de prórrogas**. Hay que no etiquetar “prórroga de X días” cuando X=0.

**B.** Nuevo `tipo_expediente` (p. ej. `SOLICITUD_REINSPECCION` / `PRESENTACION_DOCUMENTAL`) con 0 impacto en vencimiento. Más claro; migración de enum; mapear filas 0 días históricas o dejarlas como prórroga legado.

**C.** El mismo expediente de cierre documental (§4), si Luis unifica “presentó papeles” con “pido reinspección sin días”. Son gestiones distintas: una pide visita, la otra cierra sin visita.

Mostrar en historial: número, fecha, usuario, “expediente sin ampliación de plazo” / “solicitud de reinspección”. No decir que se otorgó prórroga efectiva.

### 6.4 Adelantar ruta si presenta antes del vencimiento

**Pendiente de Luis.** Hoy: no. Solo al vencer. Alternativas a relevar con él: (1) mantener espera al vencimiento; (2) permitir “Gestionar en ruta” sobre En plazo si hay expediente de solicitud; (3) botón explícito “pasar a pendiente de reinspección” con confirmación.

---

## 7. Configuración futura del plazo estándar

Hoy el 5 está en:

- `DEFAULT_PLAZO_DIAS` (código)
- default de columna SQLAlchemy / `server_default="5"`
- umbrales de tabs **distintos** (`DIAS_EN_PLAZO_MIN = 5` significa “≥5 días restantes”, no “el plazo legal”)

Para que un admin lo cambie:

1. Tabla o fila de configuración (p. ej. `configuracion_operativa.plazo_notificacion_dias`) con auditoría.
2. `inicializar_timing_notificacion` lee esa config **solo al crear**.
3. Filas históricas conservan su `plazo_dias` y `fecha_vencimiento`. Recalcular masivo **no** es necesario ni deseable.
4. Las tabs En plazo / Por vencer **no** deberían atarse al plazo legal: hoy “en plazo” = ≥5 restantes, coincidencia numérica con el plazo, no la misma regla. Si el plazo pasa a 10, hay que decidir si “en plazo” sigue siendo ≥5 restantes o ≥N. Es otra decisión.
5. Feriados: la misma pantalla futura de catálogos (inspectores, relevadores, rubros, motivos, contraproducencias) es el lugar natural para **feriados / puentes por año**, hoy inexistentes. El plazo configurable y el calendario son dos palancas distintas.

No implementar pantalla en este ticket.

---

## 8. Resultados confirmados, pruebas y huecos

### Confirmado por código y/o tests existentes

- Creación, motivos, timing, slices, sync, prórroga 0, revoke PENDIENTE, bloqueo si reinspección usada, historial de visita, roles de menú, KPIs de reinspección realizada, export.
- Tests: `test_business_days_ar.py`, `test_notificacion_prorroga_motor.py`, `test_pendientes_sync_notificaciones_vencidas_route.py`, `test_notificacion_iniciador_phase_c.py`, `test_seguimiento_historial_v1_1.py`, `test_acta_seguimiento_cierre` (faltas obligatorias).

### Ejecutado en este relevamiento (sin BD)

- Vencimiento 01/12/2026 + 5 hábiles = 09/12/2026.
- Feriados diciembre 2026: 8 y 25.
- Ejemplos viernes/sábado/domingo/lunes de fin de noviembre 2026.

### No verificado (hace falta acceso o no se quiso escribir)

- Cron real en Railway y variables de entorno de producción.
- Que el wrapper `.ps1` se use en algún servidor (y su fallo por falta de actor).
- Padrón de roles de quienes operan Notificaciones gestión.
- Volumen real de filas por slice (desempeño del filtro de motivos).
- Feriados municipales / puentes 2026 no cargados en `EXTRA_DATES_BY_YEAR`.
- El botón de sync en producción (no se pulsó).
- Capturas con datos personales (no se copiaron).

---

## 9. Decisiones funcionales pendientes para Luis

1. **Cierre documental: ¿toda la notificación o por motivo?**  
   Etapa 1 recomendable para no bloquear: cierra el acta completa. Parcial queda para un ticket posterior con modelo por motivo.

2. **Si presentan expediente pidiendo reinspección antes de vencer: ¿se puede adelantar a ruta o se espera el vencimiento original?**

3. **Si la notificación ya está en pool o ruta publicada: ¿el cierre documental exige sacarla antes, o el sistema cancela el ítem con motivo administrativo?**

4. **Expediente de 0 días: ¿se deja como prórroga 0 con otra etiqueta, o hay tipo nuevo?** Relacionado con (2) y con el cierre documental (3 gestiones: prórroga con días / solicitud de visita sin días / cierre sin visita).

5. **¿Quién puede cerrar por documentación y quién puede deshacerlo?** Hoy admin y usuario ven la pantalla; el inspector no. ¿Solo admin? ¿Usuario de mesa? ¿Doble confirmación?

6. **Umbrales En plazo / Por vencer** si mañana el plazo legal deja de ser 5. ¿Siguen 5 y 1–4 restantes, o se redefinen?

7. **Nombre del botón Sincronizar vencimientos** y si se mantiene cuando haya cron verificado.

---

## 10. Propuesta de interfaz (sin implementar)

### Filtro de motivos (todas las tabs de la tabla)

Select único, junto a los filtros actuales:

- Todos los motivos (default)
- Solo refacciones
- Sin refacciones

No reemplaza el combo de historial “un motivo del catálogo” (ese sigue siendo “contiene”). Si conviven: composición (exclusivo) AND motivo_id (contiene) puede vaciar el resultado; en etapa 1, en operativa **solo** el select de composición; en historial, el select de composición **más** los filtros actuales, documentando el AND.

Contadores de tabs: con el filtro aplicado (el usuario entiende que “En plazo · 12” es del recorte). Alternativa: contadores globales y tabla filtrada; es más confuso. Preferir contadores alineados al filtro.

Export: mismo recorte. Pendiente reinspección: si se habilita export más adelante, el mismo parámetro.

### Expediente

En el modal, separar visualmente:

- **Prórroga de plazo** (días ≥ 1) — texto actual de vencimiento nuevo.
- **Expediente sin ampliación** (días = 0 o tipo nuevo) — “No se modifica el vencimiento. No implica cierre.”

No cerrar al guardar. Confirmación expresa solo en la acción de cierre.

### Cierre por documentación

Nueva acción, p. ej. **Cerrar por documentación**, visible en En plazo, Por vencer y Pendiente, **aunque el motivo sea Refacciones**, deshabilitada si:

- ya hay reinspección REALIZADO / resultado de visita;
- (según Luis) está en ruta publicada.

Flujo: elegir o cargar expediente → resumen de notificación y motivos → texto de confirmación (“no se creará visita ni reinspección”) → Confirmar. Auditoría en pantalla de detalle.

Historial: dos chips. Detalle documental: expediente, fecha, usuario; sin bloque de OT/inspectores/actas de visita.

---

## 11. Alternativas técnicas, migración, históricos, riesgos

| Cambio | ¿Migración? | Históricos | Riesgo principal |
|--------|-------------|------------|------------------|
| Filtro composición motivos | No | Compatible | Contadores/export desalineados si se filtra solo en front |
| Etiqueta de prórroga 0 días | No | Filas 0 días ya existen | Seguir diciendo “prórroga” en PDF |
| Tipo expediente nuevo | Sí (enum MySQL) | Dejar 0 días viejos como prórroga o script de reclasificación opt-in | Romper listados que asumen solo `PRORROGA_NOTIFICACION` |
| Cierre documental | **Sí** (tabla o columnas + estado seguimiento) | No tocar `FALTAS_SUBSANADAS` de visitas | Si se reusa `CUMPLIDO`/resultado con actuación dummy: infla KPI y ensucia historial |
| Anular iniciador en ruta | Posible sin migración; hay que definir cancelación de `RutaItem` | Ítems ya FINALIZADO no se tocan | Quitar trabajo a un inspector en ruta del día |
| Plazo configurable | Sí (config); no reescribir `plazo_dias` | Conservar fila a fila | Tabs 5/1–4 quedan semánticamente raras |
| Calendario feriados admin | Sí | Vencimientos ya grabados no se recálculo masivo | Recalcular a mano vs dejar legado |

Compatibilidad: cualquier GET de bandeja debe tratar “cerrada documental” como no pendiente, igual que una visita con resultado, **sin** pasar por `list_reinspeccion_notificacion_operativas` (esa lista exige iniciador vivo y vencida).

Concurrencia: unique `(notificacion_id)` donde `deleted_at is null` en el cierre documental; 409 si hay visita REALIZADO o cierre previo.

---

## 12. Plan de implementación por etapas (propuesto)

No se implementa ahora. Orden pensado para no romper lo que está en uso.

### Etapa 0 — Este ticket

Documento. Decisiones de Luis (§9).

### Etapa 1 — Filtro de motivos (bajo riesgo)

Backend: parámetro de composición en pendientes expediente + pendientes-notificacion + export. Resolver `Refacciones` por catálogo canónico. Tests de las tres opciones y del caso mixto. Front: select en operativa e historial; contadores y export. Pruebas de paginación historial.

### Etapa 2 — Expediente sin ampliar plazo (según decisión 4)

Si se mantiene 0 días: copy de UI, historial y PDF para no afirmar prórroga efectiva; el contador `plazos_otorgados` o se deja de contar filas con 0 días o se aclara. Si tipo nuevo: migración + alta/listado. No adelantar ruta hasta decisión 2.

### Etapa 3 — Cierre documental (núcleo)

Migración + service de cierre (JWT actor, confirmación, expediente obligatorio, no crear actuación). Sync y listados respetan el cierre. UI acción + confirmación. Historial dos vías. Bloqueo de motivos: ninguno. Tests: en plazo, por vencer, pendiente, mixto de motivos, expediente existente vs nuevo, 409 concurrente, no incrementa KPI de reinspección, no crea OT. Según decisión 3: tests de pool/ruta.

### Etapa 4 — Corrección de cierre documental

Permiso, anulación lógica, auditoría, reaparición en pendientes si corresponde. No es etapa 1.

### Etapa 5 — Plazo configurable y calendario

Config de días para **altas nuevas**. Decisión 6 sobre tabs. Feriados/puentes en la futura admin de catálogos. El botón de sync se revisa cuando Railway esté confirmado (decisión 7).

### Etapa 6 (paralela, ops)

Verificar cron Railway (solo lectura). Si no existe, o dejar el botón o agregar job. Arreglar el `.ps1` para `--actor-user-id` si se usa en algún host Windows. No es código de negocio.

---

## 13. Pruebas de aceptación (para cuando se implemente)

Usar **base de prueba** y datos ficticios. Verificar `DATABASE_URL` / `TEST_DATABASE_URL` antes. No producción.

**Filtro**

- Notificación solo Refacciones: visible en Todos y Solo refacciones; no en Sin refacciones.
- Solo Carnet: Todos y Sin refacciones; no Solo refacciones.
- Refacciones + Desinfeccion: solo Todos.
- Historial página 2 conserva el filtro; total de páginas coherente.
- Export PDF/Excel del mismo recorte.

**Expediente 0 días**

- Alta con 0: mismo `fecha_vencimiento`; no entra a pendiente si no vencía.
- Alta con 0 ya vencida: sigue en pendiente; no duplica iniciador.
- Historial/modal no dicen que se otorgó prórroga de días.
- Alta con 5 días: sí mueve vencimiento (regresión).

**Cierre documental**

- Confirmación cancelada: no cambia nada.
- Confirmada en plazo: desaparece de En plazo; historial chip documental; expediente visible; `created_by` = usuario JWT; cero filas nuevas en `actuaciones` tipo REINSPECCION; KPI reinspección igual.
- Con motivo Refacciones: permitido.
- Ya en pendiente: iniciador no queda PENDIENTE/PLANIFICADO; no hay ítem REALIZADO nuevo.
- Segunda confirmación: 409.
- Ya inspeccionada con faltas: acción no disponible; historial sigue siendo de visita.

**Plazo (regresión)**

- 01/12/2026 → 09/12/2026 con calendario actual.
- Viernes → salta finde.
- Sync no altera `fecha_vencimiento` (comparar antes/después en test).

**Sync (solo test DB)**

- Segunda corrida: `created=0`, sin duplicar.
- Tras prórroga futura: `revoked≥1` o la lista operativa ya no muestra la fila.

---

## 14. Qué no hay que hacer al implementar

- No fabricar actuación/OT/acta para “cerrar”.
- No pulsar sync ni correr CLI contra producción para “probar”.
- No recalcular vencimientos históricos al cambiar el default a futuro.
- No usar `motivo_q` de texto como único criterio de Refacciones.
- No hacer que el alta de expediente cierre la notificación.
- No reutilizar el chip `FALTAS_SUBSANADAS` para el cierre documental.
- No commitear ni desplegar este relevamiento como si fuera un fix.
