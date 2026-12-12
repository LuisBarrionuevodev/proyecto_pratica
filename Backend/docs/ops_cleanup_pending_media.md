# Limpieza de fotos PENDING abandonadas

Job operativo (fuera del request de usuario) que marca como `DELETED` los archivos `PENDING` viejos y, si puede, borra el objeto en el bucket.

**No** forma parte del `startCommand` de Gunicorn. Debe ser un cron/job aparte.

## Qué limpia

Candidatos: filas `archivo` con `status = PENDING`, `deleted_at` nulo y `created_at` anterior a **24 horas** (`--older-than-hours`, default 24).

No filtra por `upload_origin`: vale para Completar trabajo, Editar y Cargar más fotos.

No toca `READY`. Una carga con `created_at` de **menos de 24 h** no entra.

Una carga **todavía activa** (sin `complete`, PUT en curso o usuario con el diálogo abierto) **sí puede limpiarse** si el intent tiene más de 24 h: no hay heartbeat, lock ni uso de `uploaded_at` (ese campo queda nulo hasta el complete). El único reloj es `archivo.created_at` al crear el intent. Tras el job, `POST .../complete` responde **404** (`deleted_at` no nulo en `get_archivo_link_for_access`; no llega a `MEDIA_STATE_INVALID`). El SHA del vínculo se libera, así que un reintento de intent puede recrear el archivo.

En tests, `cleanup_pending_media(..., archivo_ids=[...])` limita el lote al caso; el cron de producción **no** pasa `archivo_ids` (barre todos los PENDING vencidos).

Si el cron **no corre**, esos PENDING siguen ocupando **cupo** (PENDING+READY) y la clave SHA del vínculo hasta que se limpien o se complete.

## Orden de operaciones

Por cada candidato:

1. Intento de `delete_object` en storage (best-effort).
2. Aunque el delete falle: `status = DELETED`, `deleted_at` ahora, se libera `content_sha256` del vínculo (permite re-subir el mismo archivo).
3. Un `commit` al final del lote.

Si el proceso muere a mitad, la próxima corrida vuelve a tomar los que sigan `PENDING`. La corrida repetida no vuelve a procesar los ya `DELETED` (`processed = 0`).

No hay candado distribuido. El schedule diario no debería solaparse; dos corridas a la vez podrían ver el mismo lote (efecto mayormente idempotente; no está cubierto por un lock).

## Requisitos

- Python del proyecto, `FLASK_APP=run.py`.
- Misma base y mismo storage que el backend de ese ambiente.
- Variables **por nombre** (nunca imprimir valores):
  - Base: `DATABASE_URL` (Railway) o `SQLALCHEMY_DATABASE_URI`
  - Storage: `MEDIA_STORAGE_PROVIDER`, `MEDIA_S3_BUCKET`, `MEDIA_S3_ENDPOINT`, `MEDIA_S3_REGION`, `MEDIA_S3_ACCESS_KEY_ID`, `MEDIA_S3_SECRET_ACCESS_KEY`
- Confirmar **nombre de base** y **bucket** antes de ejecutar. No usar `railway variable list` (imprime secretos). No usar `printenv` / `railway run env`.

Comando de identificación segura (solo host y nombre de base):

```bash
# Con la URI ya inyectada en el entorno del job, sin volcar la URI:
python -c "from urllib.parse import urlparse,unquote; import os; p=urlparse(os.environ.get('DATABASE_URL') or os.environ.get('SQLALCHEMY_DATABASE_URI') or ''); print('server', p.hostname); print('database', unquote((p.path or '/').lstrip('/').split('?')[0]))"
```

## Comandos

Desde `Backend/` con el entorno **correcto** activo:

```bash
FLASK_APP=run.py flask cleanup-pending-media
FLASK_APP=run.py flask cleanup-pending-media --older-than-hours 24
python -m app.domains.media.pipelines.cleanup_pending_media
```

Éxito CLI Flask (stdout):

```json
{"deleted_pending": 3, "storage_delete_errors": 0, "skipped_already_deleted": 0}
```

También se registra el evento `media_cleanup_pending_batch` (`processed`, `storage_delete_errors`) **sin** URLs firmadas.

`storage_delete_errors > 0` con `deleted_pending > 0`: la metadata ya se liberó; puede quedar basura en el bucket. Revisar logs `media_storage_error`.

Fallo duro (excepción): el CLI Flask aborta (exit ≠ 0) y el pipeline módulo Python sale con código 1.

## Railway (producción Digitaliza)

Servicio cron aparte, no el API `poetic-education`.

| Ítem | Valor observado |
|------|-----------------|
| Servicio | `Cleanup Pending Media` |
| Entorno | `production` (proyecto Digitaliza Pilot) |
| Schedule | `30 5 * * *` (05:30 UTC diario; **no** `0 5 * * *`) |
| Start command | `FLASK_APP=run.py /opt/venv/bin/python -m flask cleanup-pending-media` |
| Restart | `NEVER` (un disparo; si falla, espera al día siguiente) |

El comentario en `railway.toml` del API es solo documentación; el schedule real está en el servicio cron.

### Cómo ver si corrió bien (sin disparar el job)

1. `railway status` — el cron debe figurar Online.
2. `railway cron list --service "Cleanup Pending Media" --limit 10 --json` — una corrida **programada** tiene `createdAt` ~05:30 UTC. `EXITED` + `completedAt` = el contenedor terminó; **no** prueba sola el JSON de negocio.
3. Logs de **ese** `deploymentId`: debe aparecer `deleted_pending=… storage_delete_errors=0` (o el JSON equivalente). Eso sí es éxito de la limpieza.
4. No usar `railway cron run` salvo autorización explícita.

No hay alerta (PagerDuty/Sentry) en el código. Seguimiento: estado del cron en Railway + esos logs. Un fallo de arranque no reintenta hasta el próximo schedule.

## Cron en un servidor propio (Linux)

Mismas variables que el backend de **ese** servidor. Ejemplo `/etc/cron.d/digitaliza-cleanup-pending-media`:

```cron
# 05:30 UTC, igual que Railway actual
30 5 * * * digitaliza cd /opt/digitaliza/Backend && FLASK_APP=run.py /opt/digitaliza/Backend/.venv/bin/python -m flask cleanup-pending-media >> /var/log/digitaliza/cleanup-pending-media.log 2>&1
```

Windows Task Scheduler: `Backend/scripts/run_cleanup_pending_media.ps1` (diario, misma hora).

## Precauciones

- El job usa la URI del **proceso**. Un `.env` local apuntando a producción borra PENDING de producción.
- Confirmar `database` ≠ `digitaliza_test` / sandbox antes de una corrida manual.
- Confirmar bucket ≠ el de pruebas.
- No mezclar el start command de Gunicorn con este job (timeouts, workers).
- No bajar `older-than-hours` en producción sin acuerdo: se pueden borrar intents de cargas lentas.

## Prueba segura (aislada)

1. Destino: `TEST_DATABASE_URL` → base con `test` en el nombre (p. ej. `digitaliza_test`), host `127.0.0.1`. Storage mock de tests.
2. Identificar destino (script de host/database, no volcar URI).
3. `pytest tests/test_media_storage_2.py tests/test_media_storage_v1_1_0.py::test_cleanup_pending_vencidos tests/test_media_storage_2e_3_deleted_reupload.py::test_cleanup_pending_libera_sha_y_permite_nueva_carga tests/test_media_storage_2a_idempotency.py::test_ready_not_deleted_by_cleanup` — no toca Railway. Los tests pasan `archivo_ids` para no borrar PENDING ajenos en `digitaliza_test`.
4. No ejecutar `flask cleanup-pending-media` contra `DATABASE_URL` de migracion/prod.

## Qué revisar si falla

- El cron no aparece / no hay `createdAt` del día → schedule o servicio pausado.
- Contenedor `EXITED` en 1–2 s sin línea `deleted_pending` → crash al importar/conectar (URI, Flask, storage).
- `storage_delete_errors > 0` → credenciales/bucket; la DB igual marcó DELETED.
- `deleted_pending` alto e inesperado → cutoff o ambiente equivocado; detener el job y revisar.
