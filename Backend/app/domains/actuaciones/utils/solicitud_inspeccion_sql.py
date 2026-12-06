"""Criterio SQL de una solicitud de inspección vigente.

Una prórroga, aunque sea de 0 días, no es una solicitud.
"""

from __future__ import annotations

from sqlalchemy import and_, exists

from app.models import Expediente

TIPO_SOLICITUD_INSPECCION = "SOLICITUD_INSPECCION"
MSG_PRORROGAS_SUSPENDIDAS = (
    "Las prórrogas están suspendidas mientras la solicitud de inspección esté vigente. "
    "Siguen visibles, pero no se pueden editar ni eliminar."
)
MSG_UNA_SOLICITUD_VIGENTE = (
    "Ya hay una solicitud de inspección vigente para esta notificación. "
    "Anulala para registrar otra. El expediente anterior se conserva."
)


def criterio_solicitud_inspeccion_vigente(notificacion_id_col):
    """
    Existe un expediente ``SOLICITUD_INSPECCION`` activo para esa notificación.

    Parámetros:
        notificacion_id_col: columna SQL del id de notificación.

    Retorno:
        cláusula ``exists`` reutilizable en filtros de bandeja y de revocación.
    """
    return exists().where(
        and_(
            Expediente.notificacion_id == notificacion_id_col,
            Expediente.tipo_expediente == TIPO_SOLICITUD_INSPECCION,
            Expediente.deleted_at.is_(None),
        )
    )


def notificacion_ids_con_solicitud_vigente(notificacion_ids: list[int]) -> set[int]:
    """
    Ids de notificación que tienen una solicitud de inspección activa.

    Parámetros:
        notificacion_ids: candidatos de la bandeja.

    Retorno:
        Subconjunto con al menos un expediente ``SOLICITUD_INSPECCION`` sin ``deleted_at``.

    Errores:
        Ninguno.
    """
    from app.database import db

    ids = sorted({int(item) for item in notificacion_ids if item is not None})
    if not ids:
        return set()
    filas = (
        db.session.query(Expediente.notificacion_id)
        .filter(
            Expediente.notificacion_id.in_(ids),
            Expediente.tipo_expediente == TIPO_SOLICITUD_INSPECCION,
            Expediente.deleted_at.is_(None),
        )
        .distinct()
        .all()
    )
    return {int(fila[0]) for fila in filas if fila[0] is not None}


def hay_solicitud_inspeccion_vigente(notificacion_id: int) -> bool:
    """
    True si la notificación tiene una solicitud de inspección activa.

    Parámetros:
        notificacion_id: notificación.

    Retorno:
        True cuando hay al menos un expediente ``SOLICITUD_INSPECCION`` sin ``deleted_at``.

    Errores:
        Ninguno.
    """
    from app.database import db

    fila = (
        db.session.query(Expediente.id)
        .filter(
            Expediente.notificacion_id == int(notificacion_id),
            Expediente.tipo_expediente == TIPO_SOLICITUD_INSPECCION,
            Expediente.deleted_at.is_(None),
        )
        .first()
    )
    return fila is not None
