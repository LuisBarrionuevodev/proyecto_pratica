# V1.1-AUTH-SESION.0 — Relevamiento de duración de sesión y envío de relevamientos

**Tipo:** diagnóstico y propuesta (sin cambios de código productivo, migraciones, configuración, datos, push ni deploy).
**Fecha:** 2026-11-30.
**Alcance:** autenticación JWT, interceptor `401`, tabla Cargar relevamientos (`Mandar todo`), borradores locales y pantallas hermanas.
**Escritura realizada:** solo este documento.
**Ambiente usado:** lectura de código y tests del repositorio. No se enviaron relevamientos reales. No se leyeron secretos ni tokens. No se consultó Railway ni Vercel.

**Criterio de aceptación (respuesta breve):**

1. La sesión es un **access JWT fijo** creado en el login. En código dura **480 minutos (8 h)** desde ese instante, salvo que Railway defina `JWT_ACCESS_TOKEN_MINUTES`. **No se renueva** por actividad ni hay refresh token.
2. Tener la tabla abierta sin tocar nada **no alarga** el token. El reloj corre en el claim `exp` del JWT.
3. Al enviar, el primer `POST /grid/start`, `validate-batch` o `commit-batch` con token vencido responde **401**. El interceptor borra el token y hace `window.location.assign("/login")`: recarga completa.
4. Las filas **aún no persistidas** viven en **memoria React** y, si el debounce o `pagehide` alcanzaron a escribir, en **`sessionStorage` de esa pestaña**. Un `401` en el guard JWT ocurre **antes** de persistir el lote: ese envío no deja filas a medias en base. Tras reingresar con el **mismo usuario**, el rol `relevamiento` vuelve a `/cargarRelevamiento` y puede rehidratar el borrador.
5. Riesgo de **pérdida:** cerrar pestaña/navegador, otro usuario, o no volver a la tabla. Riesgo de **duplicado:** respuesta de `commit-batch` perdida + reintento del borrador; la unicidad de relevamiento mitiga algunos casos, no todos.
6. No basta con alargar el TTL. La propuesta es **avisar, preservar el borrador de forma explícita y reautenticar sin tirar la tabla**; refresh token solo con diseño de cookies, no en `localStorage`.
7. El TTL **real de producción** no se puede afirmar desde el repo.

---

## Vocabulario

| Lo que ve el usuario | Lo que hay en código |
|----------------------|----------------------|
| Sesión / “me sacó al login” | Access JWT en `localStorage.access_token` + interceptor Axios de `401` |
| Tiempo de sesión | `JWT_ACCESS_TOKEN_EXPIRES` = `timedelta(minutes=JWT_ACCESS_TOKEN_MINUTES o 480)` |
| Renovación | **No existe.** No hay `create_refresh_token`, ni `/refresh`, ni heartbeat |
| Tabla de relevamientos | `TablaCargarRelevamientosGlideStyled` → botón **Mandar todo (validar y guardar)** |
| Borrador local | `sessionStorage` clave `digitaliza:relevamientos:draft:v3:{username}` |
| Lote de carga (`batch`) | Estado **en memoria del worker** Flask (`InMemoryBatchStore`, TTL 6 h). Independiente del JWT |
| Filas ya guardadas | Tienen `ID` de backend; **no** entran al borrador ni a un reenvío (`_needsCommit` falso) |

---

## 1. Duración real de la sesión

### 1.1 Tipo de autenticación y dónde se crea el token

- Backend: Flask-JWT-Extended. `init_jwt` en `Backend/app/domains/usuarios/security/jwt.py`, llamado desde `Backend/app/main.py`.
- Login: `login_user` en `Backend/app/domains/usuarios/services/auth_service.py` llama solo a `create_access_token(identity=str(user.id), additional_claims={"role": user.role})`.
- Frontend: `LoginBox` guarda `data.access_token` en **`localStorage`** (no cookie `HttpOnly`, no `sessionStorage` para el token).
- Cada request JSON de `apiClient` pone `Authorization: Bearer <token>`.
- No hay `JWT_TOKEN_LOCATION` custom: el default de la librería es header Bearer.

No hay refresh token en el repositorio (búsqueda de `create_refresh_token`, `JWT_REFRESH`, `refresh_token`: cero coincidencias de producto).

### 1.2 Duración efectiva

| Fuente | Valor |
|--------|--------|
| Default **del código Digitaliza** si la env está vacía o inválida | **480 minutos (8 h)** |
| Piso si la env es un entero `1..4` | 5 minutos (`_MIN_ACCESS_MINUTES`) |
| Default **de Flask-JWT-Extended** si `init_jwt` no corriera | 15 minutos (documentado en comentario; el arranque sí llama `init_jwt`) |
| Variable de entorno | `JWT_ACCESS_TOKEN_MINUTES` (minutos enteros) |
| Plantilla | `Backend/.env.example` comenta `# JWT_ACCESS_TOKEN_MINUTES=480` — **no fija producción** |

El TTL se aplica al **emitir** el token (`exp` = ahora + N minutos). Es **fijo desde el login**, no sliding.

El lote de grilla (`InMemoryBatchStore`) tiene otro reloj: **6 horas** desde `created_at`. Si el lote desaparece, `ensure_for_request` **recrea estado vacío** en ese worker. Eso no provoca `401` ni login.

### 1.3 ¿Se extiende por actividad?

**No.** No hay:

- refresh silencioso
- sliding session
- `visibilitychange` / heartbeat / keep-alive de auth
- listener `storage` entre pestañas para renovar

Editar celdas o dejar la pantalla abierta **no mueve** `exp`. La primera llamada protegida después del vencimiento falla.

### 1.4 Pantalla abierta sin interactuar

Irrelevante para el JWT: el servidor no sabe si la pestaña está abierta. El cliente **tampoco** lee `exp` (no hay `jwt-decode` ni chequeo local). El usuario no recibe aviso previo.

Catálogos se piden **al montar** la tabla (`GET /grid/catalogs/relevadores` y rubros). Si el token ya estaba vencido al abrir, el `401` ocurriría **antes** de cargar, no al mandar. El síntoma “estuve un rato en la tabla y al mandar me sacó” encaja con: token válido al entrar → espera → primer `POST` de envío con token vencido.

### 1.5 Reiniciar el navegador y otras pestañas

| Acción | Token (`localStorage`) | Borrador de filas (`sessionStorage`) |
|--------|------------------------|--------------------------------------|
| Recargar la misma pestaña (F5) | Sigue hasta `exp` | **Sigue** (misma pestaña) |
| `401` → `location.assign("/login")` en la misma pestaña | Se **borra** | **Debería seguir** (misma pestaña) |
| Cerrar la pestaña o el navegador | Sigue hasta `exp` | **Se pierde** |
| Nueva pestaña / ventana | Mismo token | **Vacío** (otro `sessionStorage`) |
| Logout en TopBar u otro `401` | Se borra para todo el origen | El borrador de esa pestaña no se borra por el interceptor; queda huérfano hasta que el mismo usuario vuelva a esa pestaña |

No hay sincronización entre pestañas más allá de compartir `localStorage`. Un `401` en A deja B con UI “logueada” hasta la próxima request.

### 1.6 Qué depende de entorno (sin valores reales)

| Variable | Dónde | Efecto en sesión |
|----------|--------|------------------|
| `JWT_ACCESS_TOKEN_MINUTES` | Railway (backend) | TTL del access token. **No comprobado en prod.** |
| `JWT_SECRET_KEY` | Railway | Firmar/verificar. Rotarlo **invalida todos** los tokens vigentes (otro `401` masivo, no necesariamente “expired”). |
| `VITE_API_BASE_URL` | build de Vercel | A qué API pega el front. No define duración. |
| `CORS_ORIGINS` | Railway | Orígenes permitidos. Un fallo CORS **no** es `401` y **no** dispara el interceptor. |
| `RATE_LIMIT_*` | Railway / default código | `429`, no login. Default `commit-batch`: 30/min. |

Vercel no emite JWT. La duración se decide en el **backend**.

Gunicorn en `Backend/railway.toml`: 2 workers, timeout **120 s**. Un commit lento puede cortarse por proxy/worker (5xx), no por JWT.

---

## 2. Flujo de relevamientos (tabla → Mandar todo)

### 2.1 Dónde viven las filas antes de enviar

```
edición de celda
  → estado React (`data` / `dataRef`)     [memoria; se pierde si se destruye el árbol]
  → debounce 300 ms
  → sessionStorage draft v3 por username  [misma pestaña; sobrevive assign/F5]
  → pagehide / unmount: flush inmediato
```

Reglas del borrador (`relevamientoDraftSessionStorage.ts`):

- Solo filas **sin** `ID` y con algún campo con sentido.
- No se usa `localStorage` para filas (test explícito).
- Versión de clave `v3`: un cambio de versión **descarta** el payload viejo.

No hay persistencia de borrador en backend.

### 2.2 Solicitudes al mandar

Botón: **Mandar todo (validar y guardar)** → `handleCommitBatch`.

| # | Paso | Request | ¿Escribe DB? |
|---|------|---------|--------------|
| 0 | (previo) clic en celda / montaje | `POST /grid/start` si aún no hay `batchId` | No (memoria worker) |
| 1 | `ensureBatchStarted` | `POST /grid/start` si falta lote | No |
| 2 | Overlay “validando” | — | No |
| 3 | `validateBatchRows` | `POST /grid/validate-batch` | No |
| 4 | Si hay filas `ok` | `POST /grid/commit-batch` (un solo POST con todas las `ok`) | **Sí**, fila a fila dentro del handler |
| 5 | Éxito | pinta `ID`, `_needsCommit=false`, `syncRelevamientoDraftsAfterGridChange` | — |

`commit-batch` está en el guard JWT de fase 1 **antes** del handler. Si el token ya venció, Flask **no entra** al bucle de filas.

`validateBatchRows` en un `catch` **devuelve `null`**. Un `401` en validar programa el login **y** deja que el flujo pinte un instante “No hay filas para validar.” hasta que la recarga lo borre.

Esta tabla **no** usa el fallback `commit-row` de `gridApi` (ese fallback solo corre ante `404`). No hay envío fila a fila desde Cargar relevamientos.

### 2.3 Token vencido antes o durante el envío

**Antes (caso típico del síntoma):** el primer `POST` protegido (`start` o `validate-batch`) → `401` → redirect. **Cero filas de ese clic se persisten.**

**Durante `commit-batch`:** el JWT se verifica al **inicio** del request. Si pasó el guard, el handler recorre todas las filas de ese POST aunque el reloj cruce `exp` a mitad de proceso. No hay “corte por expiración” a mitad de lote **dentro de un mismo request**.

**Validate OK + commit 401:** no debería ocurrir por TTL en el mismo segundo; sí si el token vence **entre** las dos llamadas. Entonces: nada persistido de ese commit; validate no escribe.

### 2.4 Envío parcial (token válido)

`commit-batch` continúa si una fila lanza `ValueError` / `DocumentoIdentidadError`: esa fila `ok=false`, las demás pueden persistir. El cliente asigna `ID` solo a las `ok`. Las fallidas quedan `_needsCommit` y en el borrador.

Eso es **parcial de negocio**, no de sesión. Un `401` no produce este patrón.

### 2.5 Qué pasa con lo no enviado

- Sigue en React hasta que el interceptor recarga.
- Si `pagehide` corre con `sessionUsernameRef` aún poblado (lo habitual: `location.assign` es síncrono respecto al re-render de React), el flush escribe el borrador.
- Tras login, rol **`relevamiento`** navega a `/cargarRelevamiento` (`postLoginPathForRole`) y el `useEffect` de hidratación restaura filas.
- Roles `admin` / `usuario` van a `/inicio`: el borrador queda en `sessionStorage` **hasta que vuelvan a la tabla en la misma pestaña**.
- Si el usuario cierra el login o abre otra pestaña, el trabajo **no** está.

### 2.6 ¿Un reintento duplica filas?

| Situación | ¿Duplica? |
|-----------|-----------|
| Reenviar filas que ya tienen `ID` | No: se filtran (`_needsCommit` / ya persistidas). |
| `401` **antes** de commit | No: no hubo insert. Reenviar el borrador es el primer alta. |
| Commit **200** y el cliente no aplica `ID` (corte de red, recarga a mitad) | **Sí, posible:** el borrador sigue sin `ID` y un segundo Mandar todo vuelve a `create_fn`. |
| Segundo alta idéntica (domicilio + rubro + nombre, mismo mes, no esquina) | El servicio de unicidad suele **bloquear** (`assert_sin_relevamiento_activo_duplicado`) → fila error, no duplicado silencioso. |
| Esquina, o rubro/nombre distinto, o mes distinto | La unicidad **no** cubre; el reintento puede crear otro registro. |

No hay idempotencia por `batch_id`/`row_id` en persistencia (mismo hallazgo que MEDIA-ESTABILIDAD.0 para actuaciones).

### 2.7 Qué ve el usuario antes del login

1. Overlay oscuro “validando/guardando” **si** el `401` ocurre en validate/commit (no si falla el `start` inicial, que no prende overlay).
2. Posible flash de error global (validate `catch` → `null`).
3. Recarga completa a `/login`.
4. Alert informativo **si** `parseJwt401Reason` entiende el cuerpo.

Para **grid** (start / validate / commit / catalogs GET), `phase1_jwt_guard` atrapa `JWTExtendedException` y responde:

```json
{ "detail": "Autenticación requerida o token inválido." }
```

El parser del login lee **`msg`**, no `detail`. Resultado: razón **`unknown`** y texto:

> Tu sesión finalizó. Volvé a iniciar sesión para continuar.

**No** dice “expiró”, aunque la causa sea `Token has expired`. Rutas con solo `@jwt_required()` (p. ej. `GET /api/profile/me`) sí suelen traer `{ "msg": "..." }` de la librería y entonces el banner puede ser el de expiración.

---

## 3. Manejo de errores de autenticación

### 3.1 Interceptor (`Frontend/src/api/apiClient.ts`)

Ante **`401`** (salvo login y password-reset):

1. Interpreta razón (`msg`).
2. `localStorage.removeItem("access_token")`.
3. Limpia caches de bootstrap (perfil/catálogos en memoria).
4. `notifyAuthSessionRefresh()` → `AppSessionProvider` pasa a `unauthenticated`.
5. `setSessionEndFeedback` en `sessionStorage`.
6. **`window.location.assign("/login")`** — navegación completa, no `navigate()` de React.

**No** redirigen: `403`, `429`, 5xx, timeout de red (Axios **no** tiene `timeout` configurado), CORS, 422 de validación.

`403` de rol (`No tiene permisos para esta acción`) se queda en la pantalla. `DenunciaForm` trata `403` en su propio catch.

Doble camino al login: el `assign` y, si React llega a pintar, `RoleRouteGuard` hace `<Navigate to="/login" />` cuando `unauthenticated` / `error`. El `assign` gana en el síntoma de envío.

### 3.2 La recarga destruye el estado de la tabla

Sí: React se desmonta. Lo que no esté en `sessionStorage` se pierde. El overlay y errores globales desaparecen.

### 3.3 Cómo distinguir causas (hoy vs. deseable)

| Causa | Status | Cuerpo típico | ¿Login? | ¿Se puede distinguir hoy? |
|-------|--------|---------------|---------|---------------------------|
| JWT expirado en **grid** | 401 | `detail` genérico del guard | Sí | **No** (cae en `unknown`) |
| JWT expirado en `@jwt_required` puro | 401 | `msg` con “expired” | Sí | Sí → banner de expiración |
| Firma inválida / secret rotado (grid) | 401 | mismo `detail` | Sí | No |
| Header ausente | 401 | igual | Sí | No en grid |
| Sin permiso de rol | 403 | `detail` de permisos | No | Sí |
| Rate limit | 429 | `Demasiadas solicitudes…` | No | Sí |
| Red / CORS / 5xx | sin 401 | — | No | El usuario se queda en la tabla, a veces sin mensaje claro |
| Perfil `/api/profile/me` falla al bootstrap | 401 o error de red | — | 401 sí; red → status `error` → Navigate login | Fácil de confundir con “sesión vencida” |

### 3.4 Otras pantallas

El interceptor es **global**. El mismo `401` → recarga a login afecta:

| Superficie | Estado no enviado | Tras 401 |
|------------|-------------------|----------|
| Cargar relevamientos | `sessionStorage` (esta pestaña) | Recuperable si se vuelve a la tabla |
| Denuncias (mismo contenedor) | revisar formulario en memoria; no comparte el draft v3 | Pérdida probable al recargar |
| Cargar actuación / Completar / Editar + fotos | formulario y cola de fotos **solo memoria** (MEDIA-ESTABILIDAD.0) | **Pérdida** de no guardado; si el PUT ya hizo 200, datos sí, fotos no |
| Planificación de rutas | `sessionStorage` del último id de ruta | El id puede sobrevivir; el resto no |

Fotos pendientes siguen en pausa según prioridad de Digitaliza; acá solo se registra que **no** tienen el colchón de `sessionStorage` de relevamientos.

---

## 4. Respuestas a las siete preguntas del ticket

### 1. ¿Cuánto dura la sesión y desde cuándo se cuenta?

En código: **8 horas (480 min)** desde el **login que emitió el token**, no desde la última tecla. Producción: el mismo default **salvo** que Railway tenga `JWT_ACCESS_TOKEN_MINUTES`. Eso **no está en el repo**.

### 2. ¿Se renueva?

**No.** Ni automático, ni por actividad, ni al abrir pestañas. Reiniciar el servidor **sin** rotar `JWT_SECRET_KEY` tampoco invalida tokens (son stateless).

### 3. ¿Qué causa la vuelta al login?

Causa mecánica **confirmada en código:** cualquier `401` de API autenticada → interceptor → recarga `/login`.

Causa de negocio **más probable** para “esperé en la tabla y al mandar me sacó”: el access token **ya había vencido** (o era inválido) y el envío fue la primera request protegida después. Hipótesis alternativas que el código también admite: rotación de `JWT_SECRET_KEY` en un deploy, otro logout/`401` que vació `localStorage`, o un `401` de catálogo/perfil al recargar.

**No** es `403`, `429`, ni el TTL del batch (6 h).

### 4. ¿Qué pasa con las filas y un envío parcial?

- `401` en start/validate/commit: **ese** envío no escribe relevamientos.
- Filas ya con `ID` de envíos anteriores: siguen en base; no van en el borrador.
- Filas sin `ID`: dependen del flush a `sessionStorage`. Tras re-login como el mismo usuario y volver a la tabla, deberían reaparecer.
- Parcial de negocio (unas filas `ok` y otras no) solo con token **válido**.

### 5. ¿Riesgos de pérdida o duplicación?

**Pérdida**

- Cerrar pestaña/navegador (borra `sessionStorage`).
- Reingresar con **otro** username (otra clave).
- No volver a Cargar relevamientos (admin/usuario a `/inicio`).
- Edición en la ventana de 300 ms del debounce **y** `username` ya anulado al unmount (carrera poco probable en `assign`, más plausible si gana el `Navigate` de React).
- El usuario cree que se perdió todo y no reabre la tabla.

**Duplicación**

- Commit persistió y la respuesta no llegó → borrador intacto → segundo Mandar todo.
- Unicidad mensual por establecimiento cubre el duplicado “igual”; no cubre esquina/variantes.

### 6. ¿Qué solución se recomienda y cómo probarla?

Ver §5. **No** alcanza con subir minutos en Railway.

### 7. ¿Qué no se pudo verificar sin configuración real?

- Valor efectivo de `JWT_ACCESS_TOKEN_MINUTES` en Railway.
- Si producción arrancó alguna vez **sin** esa env (seguiría 480 por código).
- Logs de `401` en `/grid/validate-batch` o `/grid/commit-batch` el día del reporte (mensaje librería vs `detail` del guard).
- Tiempo real de inactividad de quienes reportan (¿cerca de 8 h, o mucho menos?).
- Si rotó `JWT_SECRET_KEY` en un deploy cercano.
- Si el usuario cerró la pestaña, cambió de usuario, o sí reingresó y no reconoció el borrador restaurado.
- Comportamiento de PWA / “Actualizar web” del login sobre `sessionStorage` (no se ejecutó en navegador).

---

## 5. Propuesta de solución (sin implementar en este ticket)

Comparación alineada a Digitaliza (municipio, PCs compartidas, token hoy en `localStorage`).

| Alternativa | Seguridad | Encaje | Veredicto |
|-------------|-----------|--------|-----------|
| A. Solo subir `JWT_ACCESS_TOKEN_MINUTES` | Token robado (XSS/`localStorage`) vive más | Barato; no cubre corte a las 8 h ni pérdida de fotos en otras pantallas | **Insuficiente** como única medida. Útil como ajuste operativo **después** de medir el TTL real en Railway. |
| B. Aviso de vencimiento próximo | Lee `exp` del JWT en cliente (claim público; **no** loguear el token) | Barato; no salva el envío si ignoran el aviso | **Hacer.** Banner ~5–10 min antes. |
| C. Refresh token en `localStorage` | Malo (XSS = sesión larga) | Choca con el modelo actual | **No.** |
| D. Refresh en cookie `HttpOnly` + `Secure` + `SameSite`, access corto | Mejor que el estado actual; pide CORS con credenciales y CSRF consciente | Cambio de arquitectura | **Solo** en un ticket de auth dedicado, no como parche de la tabla. |
| E. Sliding session en cada request | Amplía vida si hay tráfico; la tabla idle no genera requests | No cubre el síntoma de espera larga | Complemento débil. |
| F. Preservar filas y re-login sin perder la tabla | No alarga el token; reduce daño | Ya hay draft v3; falta hacerlo a prueba de `401` | **Prioridad 1.** |
| G. Confirmar estado de envío parcial / idempotencia | Evita duplicados | Unicidad actual es parcial | **Prioridad 2** (clave de idempotencia o consulta “¿ya existe?” antes de reintentar). |

### Recomendación (orden)

1. **Tratar el `401` como “sesión caducada con trabajo local”, no como wipe.** Antes de `assign`: flush del borrador (username aún conocido). En login, mensaje claro. Tras login, volver a `/cargarRelevamiento` **también** para quien tenía esa URL (no solo rol `relevamiento`). Hidratar y avisar: “Se recuperaron N filas no enviadas.”
2. **Aviso de vencimiento** con `exp` (sin imprimir el token). CTA: guardar borrador / ir a reingresar.
3. **No recargar a ciegas** si hay filas sucias: modal “Volvé a iniciar sesión; tus filas quedan en esta pestaña.” Un iframe o ventana de login es más complejo; con `sessionStorage` + misma pestaña alcanza si el flush es fiable.
4. **Al reintentar Mandar todo:** no reenviar filas con `ID`; si el commit anterior pudo haber llegado, mostrar errores de unicidad como “ya estaba cargado”, no como fallo oscuro.
5. **TTL de producción:** leer en Railway el valor (sin copiar secretos al repo) y documentarlo en ops. Ajustarlo solo si el aviso + borrador no cubren la jornada. No bajar de lo actual en prod desde este ticket.
6. **Refresh token:** fuera de alcance hasta un diseño con cookies. El access en `localStorage` ya es el compromiso actual; no empeorarlo.
7. **Otras pantallas (fotos, completar):** mismo interceptor; no tienen draft equivalente. Quedan para cuando se retome MEDIA-PENDIENTES; no mezclar en el primer parche de relevamientos.

### Cómo probar (solo datos y base de prueba)

Restricción: **no** cambiar TTL de producción. **no** enviar relevamientos reales.

1. Local: `JWT_ACCESS_TOKEN_MINUTES=5` en el `.env` de desarrollo (nunca commitir el valor de prod).
2. Login con usuario de prueba rol `relevamiento`.
3. Cargar 2–3 filas ficticias en la tabla. Esperar a que pase el debounce (300 ms). Comprobar en DevTools → Application → Session Storage que existe la clave `digitaliza:relevamientos:draft:v3:<usuario>` (**no** copiar el JSON a tickets ni al chat si tiene datos personales; en prueba usar nombres inventados).
4. Esperar > 5 min **sin** requests (no recargar: recargar pegaría a catálogos y sacaría antes).
5. Mandar todo. Esperado hoy: overlay breve → login. Banner genérico o de expiración según cuerpo. Filas **no** en base.
6. Reingresar **el mismo usuario**. Esperado hoy: vuelve a Cargar relevamientos; las filas deberían reaparecer. Anotar si no.
7. Variante duplicado: con TTL largo, cortar red en DevTools justo al `commit-batch` (o matar el backend tras insert). Reenviar. Ver si unicidad bloquea o duplica.
8. Variante pestaña: mismo escenario, cerrar la pestaña antes de reingresar. Esperado: borrador perdido.
9. Control: `403`/`429` no deben ir a login (rate limit local si hace falta).
10. Repetir con rol `usuario`/`admin` que usa la tabla: post-login van a `/inicio`; hay que volver a mano a la ruta.

Éxito de un futuro parche: el paso 5 no pierde las filas; el usuario entiende que la sesión venció; un segundo envío no duplica las ya persistidas.

---

## 6. Hipótesis del síntoma reportado

| Id | Hipótesis | Encaje con código | Cómo falsear (prueba, no prod) |
|----|-----------|-------------------|--------------------------------|
| H-1 | Access JWT vencido (TTL ~8 h o el de Railway) y el envío es la primera request posterior | Alto | Logs 401 en `/grid/*`; prueba local con 5 min |
| H-2 | `JWT_SECRET_KEY` rotó en un deploy | Medio (todos los usuarios a la vez) | Correlación deploy ↔ reportes |
| H-3 | Token ausente (logout, otra pestaña, limpieza de storage) | Medio | Banner `missing` si el cuerpo trae `msg` |
| H-4 | El trabajo **sí** quedó en `sessionStorage` y se percibió como pérdida | Alto si reingresan y no miran la tabla | Reproducir pasos 5–6 |
| H-5 | Fallo de red interpretado como “me sacó” | Bajo para este síntoma: el interceptor **exige** `401` | Sin 401 no hay `assign` |

---

## 7. Relación con otros tickets

- **V1.1-MEDIA-ESTABILIDAD.0** ya registró el `401` → `assign("/login")` y el TTL 8 h para **fotos**. Este informe detalla el caso relevamientos (hay draft; las fotos no).
- **V1.1-MEDIA-PENDIENTES.*** sigue en pausa.
- **V1.1-OFICIOS-RESULTADOS.0** (implementación de ratificación) sigue pendiente, no bloquea este diagnóstico.
- Próxima prioridad de transferencia técnica: ticket `V1.1-TRASPASO-TECNICO.0` (plantilla de variables, **sin secretos**).

---

## 8. Restricciones cumplidas

- Solo diagnóstico y propuesta.
- Sin cambios de código, config, datos, TTL de producción, push ni deploy.
- Sin impresión de tokens, cookies, claves ni datos personales.
- Sin envíos sobre relevamientos reales.
