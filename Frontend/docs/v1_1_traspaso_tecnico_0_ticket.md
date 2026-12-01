# `V1.1-TRASPASO-TECNICO.0` — Relevamiento técnico integral para transferir Digitaliza

**Tipo:** relevamiento de traspaso (documentación). **No implementar** producto en este ticket.
**Prioridad:** segunda, **después** de `V1.1-AUTH-SESION.0` (sesión / relevamientos).
**Fecha del ticket:** 2026-11-30.
**Audiencia destino:** Innovación Tecnológica y quien deba instalar, probar, mantener y desplegar sin depender de conocimiento informal.

Este archivo es el **ticket**. El informe se escribe en un paso posterior:

```text
Frontend/docs/v1_1_traspaso_tecnico_0_relevamiento.md
```

---

## Objetivo

Dejar un mapa técnico suficiente para que **otras personas** puedan:

- saber **qué servicios y cuentas** hacen falta y **quién debe otorgar acceso**;
- entender **qué variables y credenciales existen**, para qué sirven y **dónde se configuran** (local, Vercel, Railway, bucket, correo);
- instalar y levantar frontend, backend, base y almacenamiento;
- correr migraciones y tests **sin tocar producción ni datos reales**;
- entender login, roles e integraciones;
- desplegar en local y describir el deploy **actual** en Vercel y Railway;
- conocer respaldos, monitoreo, permisos y procedimientos operativos que existan;
- marcar **qué no está documentado** o depende de una sola persona.

No es una lista de contraseñas.

---

## Prohibido (siempre)

- Incluir **valores reales** de secretos, tokens, cookies, claves, connection strings, URLs firmadas o datos personales en el informe, capturas, repo o conversación.
- Imprimir `.env` de producción, paneles de Railway/Vercel con secretos visibles, o dumps.
- Cambiar configuración de producción, hacer push o deploy “para documentar”.
- Ampliar este ticket con el parche de sesión: eso es seguimiento de AUTH-SESION.0.

Sí se puede: **plantilla** con nombres de variables y **ejemplos ficticios** (`postgresql://user:ejemplo@localhost:5432/digitaliza_dev`).

El acceso real se transfiere **por canal seguro** (gestor de secretos / responsable autorizado), no por Markdown.

---

## Qué documentar (alcance del informe futuro)

### 1. Cuentas y accesos (quién otorga, no la clave)

Inventario de **sistemas**, no de passwords:

- Git (repo, ramas, quién mergea).
- Vercel (frontend).
- Railway (API, Postgres, cron/jobs, storage si aplica).
- Bucket S3-compatible / Railway Storage (fotos).
- Correo (SMTP o Mailjet).
- Dominio / DNS si aplica.
- Herramientas de monitoreo o logs si existen; si no, decirlo.

Para cada uno: para qué sirve, entorno (dev/staging/prod), **rol mínimo** y **quién en el municipio o el equipo actual debe dar de alta**.

### 2. Variables y secretos (nombres y propósito)

Partir de `Backend/.env.example`, `Frontend` `VITE_*`, `railway.toml`, docs de release ya existentes (`Backend/docs/v1_1_release_2_produccion.md`, ops de media).

Tabla sugerida (valores de ejemplo **ficticios**):

| Variable | Servicio | Para qué | Dónde se setea | ¿Secreto? | Ejemplo ficticio |
|----------|----------|----------|----------------|-----------|------------------|
| `DATABASE_URL` | Railway / local | Conexión Postgres | Railway Variables / `.env` local | Sí | `postgresql://digitaliza:ejemplo@localhost:5432/digitaliza_dev` |
| `JWT_SECRET_KEY` | Backend | Firmar JWT | Railway / `.env` local | Sí | *(solo indicar longitud mínima; nunca el valor)* |
| `JWT_ACCESS_TOKEN_MINUTES` | Backend | TTL sesión | Railway / `.env` local | No | `480` |
| `VITE_API_BASE_URL` | Frontend build | API que consume Vercel | Vercel env | No (URL pública) | `https://ejemplo.up.railway.app/` |

Completar el resto (CORS, mail, media, rate limit, `ENVIRONMENT`, etc.) en el informe. Cruzar con AUTH-SESION.0: el TTL de prod **hay que leerlo en Railway** al hacer el traspaso, y anotar el número **sin** pegar otros secretos.

### 3. Instalación local

- Requisitos (Python, Node, Postgres, versiones que use el repo).
- Frontend: `cd frontend` → `npm install` → `npm run dev` (ajustar al path real `Frontend/`).
- Backend: venv, dependencias, `.env` desde example, `flask` / gunicorn local.
- Base: cómo crear DB de **prueba**, **nunca** apuntar el local a prod.
- Storage: modo local o mock vs S3 de prueba.
- Cómo verificar health (`GET /health`) y login de un usuario **de prueba**.

### 4. Migraciones y tests (seguro)

- Alembic: `flask db upgrade` / `flask db current` solo contra DB de desarrollo.
- Qué **no** hacer: `downgrade` en prod, editar esquema a mano, correr seeds de prod.
- Pytest: cómo, marcadores lentos, datos de fixture.
- Tests de frontend (Vitest) si aplican al arranque.
- Prohibido: tests que escriban relevamientos/actuaciones reales.

### 5. Login, roles, integraciones

- JWT access (ver AUTH-SESION.0): dónde se emite, TTL, que **no** hay refresh.
- Roles: `admin`, `usuario`, `relevador`, `relevamiento` y rutas permitidas.
- Integraciones: Epicollect, geocode, mail, media presign — estado (activo / residual / solo ops) y variables asociadas.
- Rate limits por defecto.

### 6. Deploy actual

- **Local:** receta de desarrollo.
- **Vercel:** qué se buildea, env `VITE_*`, preview vs producción, dominio.
- **Railway:** `Backend/railway.toml` (upgrade + gunicorn, workers, timeout, healthcheck), cron `cleanup-pending-media`, Postgres, variables.
- Orden de un release (front vs back, migraciones **antes** de servir tráfico).
- Rollback conocido, si existe; si no, marcarlo como hueco.

### 7. Operación

- Respaldos de Postgres (si hay política en Railway o manual; si no está documentada, **decirlo**).
- Logs y monitoreo (Railway logs, ausencia de Sentry ya vista en MEDIA-ESTABILIDAD.0).
- Permisos de operadores vs inspectores vs perfil relevamiento.
- Incidentes típicos ya relevados (401/sesión, media, unicidad) con enlace a docs `Frontend/docs/v1_1_*`.
- Soft delete / no borrar físicos (contexto de dominio).

### 8. Huecos de conocimiento

Lista explícita de “esto solo lo sabe X / no está en el repo / hay que confirmar en el panel”. Incluir TTL JWT de producción, CORS del bucket, cuentas de mail, quién es admin de Vercel/Railway, y cualquier procedimiento oral.

---

## Cómo trabajar el informe (cuando se ejecute)

1. Leer estructura `app/domains`, `Frontend/src`, Alembic, auth (`jwt.py`, `apiClient.ts`), `.env.example`, `railway.toml`, docs de release y AUTH-SESION.0.
2. **No** abrir paneles con secretos en capturas. Si hace falta confirmar un valor no secreto (TTL numérico, lista de env **nombres**), anotar “confirmado en Railway el AAAA-MM-DD” sin pegar el resto.
3. Usar solo datos y bases de prueba.
4. Entregar el Markdown en `Frontend/docs/v1_1_traspaso_tecnico_0_relevamiento.md` más, si sirve, un `.env.example` ya existente actualizado **sin** valores reales nuevos.
5. Canal paralelo (fuera de git) para rotación/entrega de secretos, con autorización.

---

## Criterio de hecho

Una persona que no trabajó el proyecto puede, con el informe + accesos otorgados por canal seguro:

1. levantar local contra DB de prueba;
2. correr migraciones y la batería de tests documentada;
3. explicar login/roles y el deploy Vercel + Railway;
4. saber qué no está cubierto.

No se considera hecho un volcado de `.env` de producción.
