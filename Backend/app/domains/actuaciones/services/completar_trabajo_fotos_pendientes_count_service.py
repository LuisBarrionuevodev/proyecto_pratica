"""Conteo de trabajos con fotos pendientes para aviso Inspector (MEDIA.2D)."""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import func

from app.database import db
from app.domains.actuaciones.services.completar_trabajo_pendiente_filters import (
    ruta_item_pendiente_completar_trabajo_clause,
)
from app.domains.actuaciones.services.completar_trabajo_pendientes_query import (
    apply_completar_trabajo_inspector_scope,
)
from app.models import Actuaciones, RutaItem, RutaTrabajo


def _fecha_calendario_iso(value: object) -> str | None:
    """
    Serializa ``RutaTrabajo.fecha`` (DATE) a YYYY-MM-DD sin convertir zona horaria.

    Parámetros:
        value: date, datetime o texto ISO.

    Retorno:
        Cadena de 10 caracteres o None.
    """
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    text = str(value).strip()
    if len(text) >= 10 and text[4] == "-" and text[7] == "-":
        return text[:10]
    return None


def _query_fotos_pendientes_finalizado(inspector_id_effective: int):
    """
    Ítems FINALIZADOS con fotos pendientes, mismo alcance que el aviso Inspector.

    Sin eager loads. El listado por día se agrega en SQL (una fila por fecha).
    """
    q = (
        db.session.query(RutaItem)
        .join(Actuaciones, RutaItem.actuacion_id == Actuaciones.id)
        .join(RutaTrabajo, RutaItem.ruta_trabajo_id == RutaTrabajo.id)
        .filter(
            RutaItem.deleted_at.is_(None),
            RutaItem.actuacion_id.isnot(None),
            RutaTrabajo.estado_ruta == "PUBLICADA",
            ruta_item_pendiente_completar_trabajo_clause(),
            RutaItem.estado_ruta_item == "FINALIZADO",
        )
    )
    return apply_completar_trabajo_inspector_scope(q, inspector_id_effective)


def resumen_completar_trabajo_fotos_pendientes_inspector(
    *,
    inspector_id_effective: int,
) -> dict:
    """
    Cuenta trabajos FINALIZADOS con fotos pendientes y lista días de ruta distintos.

    Una consulta agrupada por ``RutaTrabajo.fecha``: el ``count`` es la suma de esas
    filas y ``fechas`` sale del mismo recorte. No carga un row por ítem.
    No incluye EN_PROCESO. No recorta al calendario de 120 días.

    Parámetros:
        inspector_id_effective: scope Inspector autenticado.

    Retorno:
        ``{"count": int, "fechas": list[str]}`` con fechas YYYY-MM-DD ordenadas.
    """
    por_dia = (
        _query_fotos_pendientes_finalizado(int(inspector_id_effective))
        .with_entities(RutaTrabajo.fecha, func.count(RutaItem.id))
        .group_by(RutaTrabajo.fecha)
        .order_by(RutaTrabajo.fecha.asc())
        .all()
    )
    fechas: list[str] = []
    total = 0
    for fecha, n in por_dia:
        total += int(n or 0)
        iso = _fecha_calendario_iso(fecha)
        if iso:
            fechas.append(iso)
    return {"count": total, "fechas": fechas}


def count_completar_trabajo_fotos_pendientes_inspector(
    *,
    inspector_id_effective: int,
) -> int:
    """
    Cuenta ítems FINALIZADos con fotos pendientes (flag o archivos PENDING), no finalizados por ahora.

    Parámetros:
        inspector_id_effective: scope Inspector autenticado.

    Retorno:
        Cantidad de trabajos distintos con fotos pendientes de subir.
    """
    return int(
        resumen_completar_trabajo_fotos_pendientes_inspector(
            inspector_id_effective=inspector_id_effective,
        )["count"]
    )
