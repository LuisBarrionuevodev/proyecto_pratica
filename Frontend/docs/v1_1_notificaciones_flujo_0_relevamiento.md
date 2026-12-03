# NOTIFICACIONES-FLUJO.0 — Relevamiento del circuito de notificaciones

**Tipo:** relevamiento (sin cambios de código productivo, datos, migraciones, configuración ni históricos).
**Fecha:** 2026-12-03 (ampliado).
**Escritura realizada:** solo este documento.
**Prueba de cómputo:** función pura de días hábiles (sin base de datos). No se ejecutó el botón **Sincronizar vencimientos**, ni el CLI, ni migraciones.

**Criterio de aceptación (respuesta breve):** Hoy una notificación se cierra operativamente solo con una **reinspección presencial realizada**. No existe cierre por documentación. **Definición acordada:** ese cierre futuro resuelve la **notificación completa**, la saca de pendientes y de trabajo de reinspección, y en historial figura «Faltas subsanadas (por documentación presentada)» sin crear ni contar visita. Desde historial se debe poder **editar el expediente asociado** y **anular el cierre** si hubo error, volviendo a gestionar sin perder historial ni el expediente. El CRUD actual de prórrogas **no** sirve tal cual para anular un cierre: editar/eliminar prórroga recalcula vencimiento y se bloquea si hubo visita; no hay actor en `expediente`. Los **días restantes y el pase En plazo → Por vencer se actualizan al consultar**, sin el botón. El botón (y el post-commit de cargar/completar) solo arma o saca la **cola de reinspección**. `fecha_vencimiento` persistida no la toca un GET. El plazo es **5 días hábiles** desde el hábil posterior al acta; el caso **01/12/2026 → 09/12/2026** es correcto (feriado 08/12). En `railway.toml` no hay cron de sync.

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
| Faltas subsanadas (visita) | `notificacion_resultado_reinspeccion.faltas_subsanadas` ligado a una **actuación de visita** |
| Faltas subsanadas (documentación) | **No existe.** Hay que persistirlo aparte, sin `actuacion_id` de visita |
| Historial | GET `pendientes/expediente` canal `notificacion` por período / búsqueda, no un estado distinto |
| Editar / eliminar prórroga | PATCH/DELETE último `PRORROGA_NOTIFICACION` activo; recalcula vencimiento; bloqueado si la reinspección ya se usó |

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

### 3.6 Observación de Luis: los días y plazos cambian sin pulsar el botón

**Verificado en código (no se pulsó el botón).** Hay **dos mecanismos distintos**. Mezclarlos explica la observación.

#### A. Cálculo al consultar (explica días restantes y cambio de pestaña En plazo / Por vencer)

Cada GET de bandeja deriva `dias_restantes` en el presenter (`_dias_restantes_desde_vencimiento`):

- Lee `notificacion.fecha_vencimiento` **ya guardada**.
- Cuenta días hábiles desde `date.today()` hasta esa fecha.
- **No escribe** la base.

Por eso, al abrir o refrescar Notificaciones gestión (o al cambiar de tab), el número de días **baja solo** cuando pasó un día hábil, y una fila puede pasar de **En plazo** (≥5) a **Por vencer** (1–4) **sin sync**. El umbral vive en front y back (`DIAS_EN_PLAZO_MIN = 5`, `POR_VENCER` 1–4).

`fecha_vencimiento` y `plazo_dias` **no** se recalculan en ese GET. Lo que se ve como “el plazo se mueve” en esas dos tabs es el **reloj + la fecha persistida**, no el botón.

Cuando `fecha_vencimiento < hoy`, `dias_restantes = 0`. Cero **no** entra en En plazo ni en Por vencer: la fila **desaparece** de esas tabs al refrescar. **No** aparece sola en Pendiente reinspección: esa tab exige un iniciador ya materializado.

#### B. Tareas que sí escriben (no son el GET de En plazo / Por vencer)

| Disparo | Qué escribe | ¿Cambia `fecha_vencimiento`? | ¿Crea cola de reinspección? |
|---------|-------------|------------------------------|-----------------------------|
| Abrir En plazo / Por vencer / Historial | Nada (salvo flag ON_READ) | No | No, por defecto |
| Abrir Pendiente reinspección | Nada (salvo flag ON_READ) | No | No, por defecto; **lista** iniciadores ya existentes |
| **Sincronizar vencimientos** | Iniciadores crear/anular | **No** | Sí |
| CLI / cron de sync | Igual | **No** | Sí |
| Cargar actuación o Completar trabajo (post-commit) | Sync global idempotente | **No** | Sí, de **todas** las vencidas elegibles, no solo la acta del momento |
| Alta/edición/baja de prórroga | `prorroga_dias` + `fecha_vencimiento`; puede anular iniciador PENDIENTE sin ítem | **Sí** | Puede sacarla de pendiente si el nuevo vencimiento es futuro |

En el repo **no** está seteado `SYNC_NOTIFICACIONES_VENCIDAS_ON_READ`. Si en Railway estuviera en `1`/`true`/`yes`, **sí** un GET de pendiente o de ciertos listados materializaría iniciadores. Eso **no** está confirmado en producción (hace falta ver variables). Aun así, ese flag **tampoco** recalcula fechas.

**Conclusión para Luis:** lo que ve actualizarse todos los días **sin el botón** es el **cálculo al consultar**. El botón no hace falta para eso. El botón (u otro disparo de sync) hace falta para que, **después de vencer**, la fila entre a **Pendiente reinspección**. Si alguien carga o completa cualquier actuación, ese post-commit puede armar la cola aunque nadie haya pulsado el botón: es automatización **en código**, no un cron verificado.

---

## 4. Cierre por documentación presentada

### 4.1 Definición acordada (esta ampliación)

Cerrar por documentación **resuelve la notificación completa** (todos los motivos). Tras confirmar:

- Deja de aparecer como pendiente (En plazo, Por vencer, Pendiente reinspección).
- No queda como trabajo activo para reinspeccionar (ni pool ni ruta ni cola).
- Historial: chip **«Faltas subsanadas (por documentación presentada)»**.
- No se crea ni se contabiliza visita, OT, acta de reinspección ni KPI de reinspección realizada.
- Registrar un expediente **sigue sin cerrar solo**: hace falta decisión y confirmación expresas.
- Refacciones **no** bloquea.

Desde el historial, si hubo error:

- Poder **editar los datos del expediente asociado** (número, fecha; sin inventar visita).
- Poder **anular el cierre documental**.
- Al anular: la notificación **vuelve a poder gestionarse**.
- No se pierde el historial del cierre (queda anulado, auditable).
- No se pierden ni se borran los demás vínculos del expediente (prórrogas, mismo número, comprobación si existiera).
- **No** se asume reinsertar automáticamente en una ruta concreta.

### 4.2 Qué hay hoy

No hay acción, permiso, tipo de expediente ni fila de resultado sin `actuacion_id`. `NotificacionResultadoReinspeccion.actuacion_id` es `nullable=False` y único. El seguimiento historial **solo** nace de una actuación `REINSPECCION` vinculada. El chip actual es «Faltas subsanadas», sin distinguir vía.

Cerrar “a mano” con una visita ficticia rompería indicadores, exportaciones y el propio historial. **No es una opción.**

El modal **Ver detalle** del historial (`variant=documental`) ya muestra el CRUD de prórrogas **y** el bloque «Reinspección y cierre» con datos de visita (`cierreNotificacionFilas`). No hay botón de anular cierre porque el cierre documental no existe.

### 4.3 Alcance por motivo

**Acordado en esta ampliación:** el cierre documental confirma la **notificación completa**. No hay resolución parcial por motivo en la primera etapa. Una fila con Refacciones y Carnet se da por resuelta entera. El filtro de motivos (§5) sigue siendo solo búsqueda.

Resolución por motivo queda fuera de alcance de la implementación prevista; exigiría modelo nuevo y otra cola residual.

### 4.4 Comparación con el CRUD actual de expedientes y prórrogas

Hoy, desde **Prórrogas** (tabs operativas) y desde **Ver detalle** (historial) corre el mismo card `NotificacionProrrogaExpedientesCard`:

| Capacidad | Qué hace hoy | ¿Reutilizable para cierre documental? |
|-----------|--------------|--------------------------------------|
| Listar expedientes `PRORROGA_NOTIFICACION` | GET por `actuacion_id` | Sí para **ver** prórrogas. El expediente del cierre debe listarse aparte o con tipo distinto, para no etiquetarlo como prórroga |
| Alta | POST expediente; siempre `PRORROGA_NOTIFICACION`; `prorroga_dias >= 0` **recalcula** vencimiento (0 días no lo mueve) | **No** como cierre: el alta no cierra. Reutilizar el formulario de número/fecha sí; no mandar el plazo al motor de vencimiento al cerrar |
| Editar último activo | PATCH número, fecha, `plazo_otorgado`; **siempre** `recalcular_vencimiento_notificacion_desde_expedientes` + `revoke` de iniciadores PENDIENTE sin ítem | Reutilizar **número y fecha** del expediente vinculado al cierre. **No** reutilizar el recálculo de plazo si el usuario solo corrige un error de carga. Si el expediente **también** es una prórroga con días, editar `plazo_otorgado` **sí** debe seguir yendo al motor actual, sin mezclarlo con anular el cierre |
| Eliminar último activo | Soft `deleted_at`; recalcula vencimiento como si esa prórroga no existiera | **No** usar para anular el cierre. Borrar la prórroga no debe deshacer el cierre, y anular el cierre **no** debe borrar el expediente |
| Bloqueo «reinspección usada» | `notificacion_tiene_reinspeccion_operativamente_usada`: iniciador `CUMPLIDO`, ítem REALIZADO, actuación `REINSPECCION` | **No** marcar el cierre documental como «reinspección usada». Si se reusa ese flag, el historial **dejaría de permitir** editar el expediente, en contra del pedido |
| Confirmación | `ConfirmDialog` al eliminar prórroga (destructivo, explica recálculo de plazo) | Reutilizar el patrón de diálogo. Textos distintos: anular cierre ≠ eliminar expediente |
| Permisos de rol | `admin` y `usuario`: sí. Inspector (`relevador`): la UI no muestra Gestión; el PATCH `/actuaciones/:id/notificacion/expedientes-prorroga/:id` está denegado (`relevador_may_access` corta `/actuaciones/…` salvo completar/gestión puntual) | Misma base: mesa (`usuario`/`admin`). Anular cierre: conviene el mismo rol o uno más restringido (sigue en §9) |
| Auditoría | `expediente` tiene `created_at` / `updated_at` / `deleted_at`. **No** tiene `created_by_user_id` ni `updated_by_user_id` | El cierre **no** puede apoyarse solo en expediente. Hace falta actor JWT en la fila de cierre y en la anulación (`created_by` / `anulled_by` o equivalente), como `NotificacionResultadoReinspeccion` |
| Soft delete de prórroga | La fila queda; no entra a la suma de días; se puede reactivar el mismo número/año | Patrón a copiar para **anular** el cierre (`deleted_at` o `anulado_at`), no borrar. El expediente vinculado **sigue activo** |

**Qué no hay que mezclar**

1. El motor `recalcular_vencimiento_notificacion_desde_expedientes` solo mira filas `PRORROGA_NOTIFICACION` no borradas. Un tipo nuevo de expediente de cierre, o un vínculo en tabla de cierre, **no** entra a ese motor: las prórrogas históricas no se alteran al cerrar ni al anular.
2. `revoke_reinspeccion_notificacion_iniciadores_obsoletos` solo anula `PENDIENTE` **sin** ítem de ruta. No sirve para sacar un trabajo de ruta publicada. Ver §4.7.
3. Eliminar la última prórroga hoy **reabre plazo** (el vencimiento vuelve atrás) pero **no** es “anular cierre”: no hay cierre. Implementar anulación como servicio **distinto**.

### 4.5 Editar expediente y anular cierre desde el historial (propuesta de comportamiento)

**Editar expediente asociado** (sin anular):

- Disponible en Ver detalle si hay cierre documental vigente.
- Campos: número y fecha del expediente vinculado. Si ese expediente es además prórroga con días, el plazo otorgado sigue las reglas actuales (último activo, recálculo). Si es solo respaldo del cierre, no mandar `plazo_otorgado` al motor.
- Confirmación liviana (guardar cambios), no destructiva.
- Auditoría: `updated_at`; el cierre conserva quién lo cerró.
- No reabre pendientes.

**Anular cierre documental:**

- Confirmación expresa distinta («se reabre la gestión; no se borra el expediente ni el registro del cierre»).
- Soft-anula el cierre vigente (`anulado_at`, `anulado_por_user_id`, motivo opcional).
- El chip de historial deja de ser el de documentación vigente; el evento anulado permanece consultable en el detalle (no se pierde trazabilidad).
- La notificación **vuelve a ser gestionable** según plazo y antecedentes (§4.8). **No** se la mete sola en una ruta, grupo ni pool anteriores.
- 409 si mientras tanto hubo visita REALIZADO o un segundo cierre.

Permisos: JWT actor, no `user_id` del front. Inspector sin acceso a esta pantalla. Confirmar con Luis si anular es solo `admin`.

### 4.6 ¿El modelo actual alcanza?

**No.** Hace falta migración:

- Tabla de cierre documental (recomendado) o ampliación que **no** exija `actuacion_id` de visita: `notificacion_id`, `expediente_id`, `created_by_user_id`, timestamps, anulación. Unicidad: un cierre **vigente** por notificación.
- Iniciador: estado inactivo que **no** sea `CUMPLIDO` de visita. `CERRADO` ya es inactivo (`inactive_estados`) y **no** suma KPI (el KPI mira ítem `REALIZADO`). Motivo p. ej. `CIERRE_DOCUMENTAL`. No reutilizar `CUMPLIDO`: el CRUD de prórroga lo trata como «reinspección usada» y bloquearía editar expediente.
- `seguimiento_notificacion.estado` nuevo: `FALTAS_SUBSANADAS_DOCUMENTAL` → etiqueta «Faltas subsanadas (por documentación presentada)». El detalle documental muestra expediente y gestión, **sin** OT/inspectores/actas de visita.
- Elegibilidad del sync y de `list_reinspeccion_notificacion_operativas`: si hay cierre vigente, **no** materializar ni listar.

Históricos de visita **no se reescriben**. El chip viejo «Faltas subsanadas» sigue significando visita.

### 4.7 Rutas: borrador, publicada, asignada, en curso, completada

Análisis **por estado**, sin implementar. No se asume reinsertar en la misma ruta al anular.

Hay un precedente **parcial** en `anular_iniciador_por_origen_service.py` (baja de relevamiento/denuncia): saca ítems de ruta **BORRADOR**, descarta pool, anula iniciador; **bloquea** si hay OT, actuación, REALIZADO o ruta no borrador con ítem abierto. Sirve de referencia para borrador/pool, **no** cubre cierre administrativo sobre ruta publicada.

| Situación al intentar cerrar | Qué hay hoy | Cerrar por documentación | Al anular el cierre |
|------------------------------|-------------|--------------------------|---------------------|
| Solo En plazo / Por vencer, sin iniciador | No hay trabajo de ruta | Marcar cierre; la fila sale de esas tabs aunque el vencimiento siga en el futuro (el slice debe excluir cierre vigente, no solo mirar días) | Vuelve a En plazo o Por vencer según `dias_restantes` del momento. Sin ruta |
| Pendiente, iniciador `PENDIENTE`, sin pool ni ítem | Sync puede anularlo si deja de estar vencida; si no, sigue en cola | Pasar iniciador a `CERRADO` (motivo documental) **o** anularlo. No crear ítem | Si sigue vencida: nuevo `PENDIENTE` (o reactivar) en **cola**, no en una ruta. Si volvió a estar en plazo: no crear iniciador |
| En pool (`EN_POOL`) | UI bloquea prórroga; hay que sacarlo a mano para gestionar plazo | El cierre debe **sacar del pool** (descartar), sin visita. Si no, el mapa/planificación lo sigue mostrando | No volver al pool solo. Queda pendiente de cola si vencida |
| Ruta **borrador**, ítem abierto, con o sin grupo, **sin OT** | Se puede «Sacar de ruta». Anulación de origen hace soft delete del ítem borrador | Reutilizar esa idea: soft delete del ítem borrador + descartar pool + cerrar iniciador. No FINALIZADO/REALIZADO | No reponer el ítem en ese borrador. Cola si vencida |
| Ruta borrador **con OT** ya asignada | Anulación de origen **bloquea**. Completar trabajo usa esa OT | Cerrar sin visita **no** debe dejar OT “realizada”. O se bloquea el cierre hasta sacar de ruta, o se anula el ítem **sin** marcar REALIZADO y sin borrar la OT histórica de otra visita | No reasignar esa OT. Trabajo nuevo, si aplica, se planifica a mano |
| Ruta **publicada**, ítem `PENDIENTE_ASIGNACION` o `ASIGNADO` (inspectores del día, no empezado) | Sync **no** anula (hay ítem activo). Completar todavía no corrió | **No** completar como REALIZADO. Opciones: (1) exigir que mesa lo saque de la ruta publicada antes de cerrar; (2) cancelar/anular el ítem con motivo administrativo, inspector deja de verlo en Completar. (2) toca la ruta del día: hace falta confirmación extra | No reinsertar en esa ruta publicada. El trabajo, si sigue vencido, vuelve a **pendientes de planificar** |
| Ruta **en curso**, ítem `EN_PROCESO` (inspector en la visita) | Carrera real con Completar | **409 / bloquear** el cierre documental. Gana la visita si ya se está ejecutando, o se pide finalizar/cancelar Completar primero | No aplica si el cierre no llegó a persistir |
| Ítem `FINALIZADO` + `REALIZADO` (visita hecha) | Iniciador `CUMPLIDO`; historial de visita | Cierre documental **no disponible**. El historial es el de reinspección. Corregir faltas = edición de actuación | No hay cierre documental que anular |
| `FINALIZADO` + `NO_REALIZADO` reencolable (local cerrado, clima) | Iniciador vuelve a `PENDIENTE` | Tratar como pendiente de cola: se puede cerrar documental; no contar ese intento como visita de faltas | Igual que pendiente sin ruta, salvo que exista **otro** ítem abierto |
| `CERRADO_NO_EXISTE_LOCAL` | Cola lógica cerrada | Cierre documental en general **no aplica** (el origen ya no se reprograma). Fuera de este pedido salvo que mesa quiera dejar constancia documental | No reabrir en ruta |

Recomendación de diseño (sigue siendo decisión de producto en publicada/OT): **en borrador y pool, el sistema saca el trabajo al confirmar el cierre; en publicada o en curso, no silenciar al inspector**: bloquear o pedir confirmación de cancelación de ítem. En ningún caso marcar REALIZADO ni crear acta.

### 4.8 Concurrencia: cierre, reapertura y visita

| Cruce | Resultado esperado |
|-------|-------------------|
| Dos cierres documentales a la vez | Un vigente. El segundo 409 |
| Cierre vs Completar REALIZADO | Si la visita commitea primero: el cierre 409 (ya hay reinspección). Si el cierre commitea primero: Completar debe rechazar (iniciador no planificable / no activo) |
| Cierre vs Completar NO_REALIZADO | El cierre puede ganar si el ítem ya no está EN_PROCESO; no crear resultado de faltas |
| Anular cierre vs nuevo cierre | Solo un vigente; anular + cerrar otra vez = nuevo evento de auditoría, mismo o distinto expediente |
| Anular cierre vs visita en curso | Si al anular alguien ya planificó y está EN_PROCESO, no desarmar esa visita |
| Editar expediente vs anular | Independientes: editar no anula; anular no borra expediente. Unique número/año sigue valiendo |
| Sync en medio del cierre | El sync no debe crear iniciador si el cierre vigente ya está flushed. Orden: persistir cierre → cerrar iniciador → commit. Elegibilidad del sync lee el cierre |

Índice único de iniciador bloqueante: al pasar a `CERRADO` (inactivo) se **libera** la clave y un sync ingenuo **crearía otro PENDIENTE**. Por eso la elegibilidad **tiene** que excluir cierre documental vigente. Si no, al confirmar el cierre el próximo post-commit de cualquier carga **reabriría** la cola sola.

### 4.9 Qué estado recuperar al anular (sin meterla en una ruta)

Regla: **reabrir gestión, no rehacer la planificación**.

1. Cierre vigente → anulado (histórico).
2. `fecha_vencimiento` **no** se toca por el solo hecho de anular (las prórrogas siguen siendo las que había).
3. Clasificación al refrescar:
   - Si `dias_restantes ≥ 5` → En plazo.
   - Si 1–4 → Por vencer.
   - Si 0 / vencida y **no** hay visita REALIZADO → puede volver a Pendiente reinspección **cuando** exista iniciador `PENDIENTE` (creado al anular o en el próximo sync). No asignar grupo, pool ni ruta anteriores.
4. Si entre el cierre y la anulación alguien cargó una prórroga con días, vale el vencimiento ya recalculado por el CRUD actual.
5. Si entre medio hubo visita REALIZADO, anular el cierre documental **no aplica** o 409: el trámite ya es de reinspección.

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
- `dias_restantes` se calcula en cada GET; `fecha_vencimiento` no la toca el sync ni el GET.
- Post-commit de Cargar/Completar dispara el mismo sync de cola (no de fechas).
- CRUD de prórroga: último activo; PATCH/DELETE recalcula vencimiento; bloqueo si visita usada; `expediente` sin `created_by_user_id`.
- Historial **Ver detalle** ya abre el mismo CRUD de prórrogas que Prórrogas.
- Inspector no puede PATCH de prórroga (allow-list).
- `CERRADO` es inactivo y **libera** el único de iniciador: el sync volvería a crear cola si no se excluye el cierre documental.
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

**Ya acordado:** el cierre documental resuelve la **notificación completa**. Historial: «Faltas subsanadas (por documentación presentada)». Anular desde historial reabre gestión **sin** reinsertar en una ruta concreta.

1. ~~Cierre total vs por motivo~~ — **cerrado:** total.

2. **Si presentan expediente pidiendo reinspección antes de vencer: ¿se puede adelantar a ruta o se espera el vencimiento original?**

3. **Ruta publicada / asignada / con OT, aún no ejecutada:** ¿el cierre documental exige que mesa la saque antes, o el sistema cancela el ítem con confirmación extra (sin marcar REALIZADO)? En borrador/pool el relevamiento recomienda que el sistema la saque al confirmar.

4. **Expediente de 0 días: ¿se deja como prórroga 0 con otra etiqueta, o hay tipo nuevo?** Sigue separado del cierre: una cosa es pedir visita sin días, otra es cerrar sin visita.

5. **¿Quién puede cerrar y quién puede anular?** Hoy `admin` y `usuario` operan la pantalla; el inspector no. ¿Anular solo admin? ¿Mismo perfil de mesa con doble confirmación?

6. **Umbrales En plazo / Por vencer** si mañana el plazo legal deja de ser 5.

7. **Nombre del botón Sincronizar vencimientos.** La observación de que los días se actualizan solos **es el cálculo al consultar**, no el botón. El botón sigue siendo para la cola de reinspección.

8. **Al anular un cierre ya vencido:** ¿crear el iniciador `PENDIENTE` en el mismo request, o dejar que el próximo sync lo materialice? No planificar ruta en ningún caso.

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

Nueva acción, p. ej. **Cerrar por documentación**, visible en En plazo, Por vencer y Pendiente, **aunque el motivo sea Refacciones**, deshabilitada si ya hay reinspección REALIZADO, si el ítem está `EN_PROCESO`, y —según decisión 3— si está en ruta publicada.

Flujo: elegir o cargar expediente → resumen (notificación completa, todos los motivos) → confirmación (“no se creará visita ni reinspección”) → Confirmar.

Historial: chip «Faltas subsanadas (por documentación presentada)». Detalle: expediente, fecha, usuario que cerró; **sin** OT/inspectores/actas de visita. Acciones: **Editar expediente** (no reabre) y **Anular cierre** (confirmación distinta, no borra el expediente). Tras anular, la fila puede volver a pendientes según plazo; no se asigna sola a una ruta.

---

## 11. Alternativas técnicas, migración, históricos, riesgos

| Cambio | ¿Migración? | Históricos | Riesgo principal |
|--------|-------------|------------|------------------|
| Filtro composición motivos | No | Compatible | Contadores/export desalineados si se filtra solo en front |
| Etiqueta de prórroga 0 días | No | Filas 0 días ya existen | Seguir diciendo “prórroga” en PDF |
| Tipo expediente nuevo | Sí (enum MySQL) | Dejar 0 días viejos como prórroga o script de reclasificación opt-in | Romper listados que asumen solo `PRORROGA_NOTIFICACION` |
| Cierre documental | **Sí** (tabla de cierre + estado seguimiento) | No tocar `FALTAS_SUBSANADAS` de visitas | Si se reusa `CUMPLIDO` o una visita dummy: infla KPI, bloquea editar prórroga y ensucia historial |
| Anular cierre | Misma tabla (anulación lógica) | Conservar evento + expediente | Un sync posterior recrea cola si no se filtra el cierre vigente; no reinsertar en ruta |
| Anular iniciador en ruta | Posible sin migración de esquema; hay que definir cancelación de `RutaItem` | Ítems ya FINALIZADO no se tocan | Quitar trabajo a un inspector en ruta del día |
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

### Etapa 3 — Cierre documental (núcleo) + anulación desde historial

Migración de cierre (no `CUMPLIDO`, no visita). Service de cierre (JWT, confirmación, expediente, notificación completa, saca cola/pool/borrador según §4.7). Sync y slices **excluyen** cierre vigente. Chip e historial. KPI reinspección intacto.

Misma etapa o inmediata siguiente: **anular** (soft, auditoría, no borrar expediente, no reinsertar en ruta) y **editar expediente vinculado** sin pasar por el recálculo de prórroga salvo que la fila sea prórroga real. Tests de concurrencia con Completar, de `CERRADO` que no reabra el sync, de En plazo/Por vencer/Pendiente, de reapertura según `dias_restantes`.

### Etapa 4 — Permiso fino de anulación (si Luis restringe a admin)

Si anular queda para el mismo rol que cierra, esta etapa no existe. Si es solo admin: guard de rol + UI.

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
- Confirmada en plazo: desaparece de En plazo **aunque el vencimiento sea futuro**; historial chip «Faltas subsanadas (por documentación presentada)»; expediente visible; actor JWT; cero actuaciones REINSPECCION nuevas; KPI igual.
- Refacciones (sola o con otros): permitido; cierra todo.
- Pendiente sin ruta: iniciador no queda PENDIENTE/PLANIFICADO; no hay ítem REALIZADO.
- Pool / ruta borrador: deja de ser trabajo activo (pool descartado / ítem borrador soft-deleted).
- Segunda confirmación: 409.
- Ya inspeccionada: acción no disponible.
- Completar EN_PROCESO: cierre 409.
- Editar expediente desde historial: cambia número/fecha; **no** reabre ni borra el cierre.
- Anular cierre: confirmación distinta; expediente sigue; chip vigente desaparece; detalle conserva el evento anulado; si sigue en plazo vuelve a En plazo/Por vencer; si está vencida puede volver a cola **sin** entrar sola a una ruta; un sync posterior **no** la duplica mal.
- Anular no dispara el motor de prórrogas.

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
- No marcar el iniciador `CUMPLIDO` en un cierre sin visita (bloquea el CRUD de prórroga y miente operativamente).
- No borrar el expediente al anular el cierre.
- No reinsertar automáticamente en la ruta, grupo o pool de los que salió.
- No usar el DELETE de prórroga como “deshacer cierre”.
- No commitear ni desplegar este relevamiento como si fuera un fix.
