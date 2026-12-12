"""Limpieza de cargas PENDING abandonadas (>24 h)."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timedelta

from app.database import db
from app.domains.media.schemas.cleanup_schemas import CleanupPendingMediaResult
from app.domains.media.services.media_storage_service import MediaStorageService
from app.domains.media.utils.media_observability import (
    log_cleanup_pending_batch,
    log_storage_error,
)
from app.models import Archivo, RutaItemArchivo
from app.domains.media.utils.ruta_item_archivo_idempotency import (
    release_content_sha256_idempotency_key,
)


def cleanup_pending_media(
    *,
    older_than_hours: int = 24,
    archivo_ids: Sequence[int] | None = None,
) -> CleanupPendingMediaResult:
    """
    Borra objetos huérfanos y marca registros como DELETED.

    Parámetros:
        older_than_hours: antigüedad mínima en horas (default 24).
        archivo_ids: si se indica, solo esos ids (siguen aplicando PENDING, deleted_at
            y el cutoff). El cron de producción no pasa este argumento.

    Retorno:
        CleanupPendingMediaResult (procesados, errores de storage, omitidos).

    Errores:
        Ninguno; continúa el lote ante fallos puntuales de delete en bucket.
    """
    cutoff = datetime.utcnow() - timedelta(hours=int(older_than_hours))
    query = Archivo.query.filter(
        Archivo.status == "PENDING",
        Archivo.deleted_at.is_(None),
        Archivo.created_at < cutoff,
    )
    if archivo_ids is not None:
        ids = [int(x) for x in archivo_ids]
        if not ids:
            result = CleanupPendingMediaResult(processed=0, storage_delete_errors=0)
            log_cleanup_pending_batch(processed=0, storage_delete_errors=0)
            return result
        query = query.filter(Archivo.id.in_(ids))
    rows = query.order_by(Archivo.id.asc()).all()
    if not rows:
        result = CleanupPendingMediaResult(processed=0, storage_delete_errors=0)
        log_cleanup_pending_batch(processed=0, storage_delete_errors=0)
        return result

    storage = MediaStorageService()
    processed = 0
    storage_delete_errors = 0
    skipped_already_deleted = 0
    now = datetime.utcnow()
    for arch in rows:
        if arch.status != "PENDING" or arch.deleted_at is not None:
            skipped_already_deleted += 1
            continue
        try:
            storage.delete_object(arch.object_key)
        except Exception as exc:
            storage_delete_errors += 1
            log_storage_error(
                operation="delete_object",
                cause=type(exc).__name__,
                archivo_id=int(arch.id),
            )
        arch.status = "DELETED"
        arch.deleted_at = now
        for vinculo in (
            RutaItemArchivo.query.filter(RutaItemArchivo.archivo_id == int(arch.id)).all()
        ):
            release_content_sha256_idempotency_key(vinculo)
        processed += 1
    db.session.commit()
    result = CleanupPendingMediaResult(
        processed=processed,
        storage_delete_errors=storage_delete_errors,
        skipped_already_deleted=skipped_already_deleted,
    )
    log_cleanup_pending_batch(
        processed=result.processed,
        storage_delete_errors=result.storage_delete_errors,
    )
    return result
