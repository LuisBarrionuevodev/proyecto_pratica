"""Cierre administrativo de una notificación, distinto de una reinspección.

El expediente es opcional. Un cierre vigente saca la notificación de las
bandejas operativas y el sync no vuelve a crear un iniciador.
"""

from __future__ import annotations

from sqlalchemy import and_, exists

from app.models import NotificacionCierreAdministrativo

MOTIVO_DOCUMENTACION = "DOCUMENTACION_PRESENTADA"
MOTIVO_TITULARIDAD = "CAMBIO_TITULARIDAD"
MOTIVO_LOCAL_CERRADO = "LOCAL_CERRADO_PERMANENTE"
MOTIVO_OTRO = "OTRO"
MOTIVOS_CIERRE = frozenset(
    {
        MOTIVO_DOCUMENTACION,
        MOTIVO_TITULARIDAD,
        MOTIVO_LOCAL_CERRADO,
        MOTIVO_OTRO,
    }
)
ETIQUETA_MOTIVO = {
    MOTIVO_DOCUMENTACION: "Presenta la documentación",
    MOTIVO_TITULARIDAD: "Cambio de titularidad",
    MOTIVO_LOCAL_CERRADO: "Local cerrado permanente",
    MOTIVO_OTRO: "Otro",
}
TIPO_EXPEDIENTE_CIERRE = "CIERRE_ADMINISTRATIVO"
MOTIVO_INICIADOR_CERRADO = "CIERRE_ADMINISTRATIVO"


MSG_CIERRE_VIGENTE = (
    "Ya hay un cierre administrativo vigente para esta notificación."
)
MSG_PRORROGA_CON_CIERRE = (
    "No se puede agregar una prórroga mientras el cierre administrativo esté vigente."
)
MSG_SOLICITUD_CON_CIERRE = (
    "No se puede solicitar una inspección mientras el cierre administrativo esté vigente. "
    "Anulá el cierre para volver a gestionarla."
)
MSG_GESTION_CON_CIERRE = (
    "Para modificar esta gestión, primero anulá el cierre del trámite"
)


def criterio_cierre_administrativo_vigente(notificacion_id_col):
    """
    Existe un cierre administrativo sin anular para esa notificación.

    Parámetros:
        notificacion_id_col: columna SQL del id de notificación.

    Retorno:
        cláusula ``exists`` para bandejas y para el sync.
    """
    return exists().where(
        and_(
            NotificacionCierreAdministrativo.notificacion_id == notificacion_id_col,
            NotificacionCierreAdministrativo.anulado_at.is_(None),
        )
    )


def notificacion_ids_con_cierre_vigente(notificacion_ids: list[int]) -> set[int]:
    """
    Ids con un cierre administrativo sin anular.

    Parámetros:
        notificacion_ids: candidatos de la bandeja.

    Retorno:
        Subconjunto que no debe aparecer en En plazo ni en Por vencer.

    Errores:
        Ninguno.
    """
    from app.database import db

    ids = sorted({int(item) for item in notificacion_ids if item is not None})
    if not ids:
        return set()
    filas = (
        db.session.query(NotificacionCierreAdministrativo.notificacion_id)
        .filter(
            NotificacionCierreAdministrativo.notificacion_id.in_(ids),
            NotificacionCierreAdministrativo.anulado_at.is_(None),
        )
        .distinct()
        .all()
    )
    return {int(fila[0]) for fila in filas if fila[0] is not None}


def hay_cierre_administrativo_vigente(notificacion_id: int) -> bool:
    """
    True si la notificación tiene un cierre administrativo sin anular.

    Parámetros:
        notificacion_id: notificación.

    Retorno:
        True cuando existe una fila con ``anulado_at`` nulo.

    Errores:
        Ninguno.
    """
    from app.database import db

    fila = (
        db.session.query(NotificacionCierreAdministrativo.id)
        .filter(
            NotificacionCierreAdministrativo.notificacion_id == int(notificacion_id),
            NotificacionCierreAdministrativo.anulado_at.is_(None),
        )
        .first()
    )
    return fila is not None
