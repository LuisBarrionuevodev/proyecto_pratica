"""Filtro de composición de motivos de notificación (NOTIFICACIONES-FLUJO.1)."""

from __future__ import annotations

from typing import Iterable

from sqlalchemy import and_, exists, false, true
from sqlalchemy.sql.elements import ColumnElement

from app.database import db
from app.domains.catalogos.canonical.motivos import MOTIVOS_NOTIFICACION_CANONICOS
from app.models import Motivo
from app.models.notificacion_motivo import notificacion_motivo

MOTIVO_COMPOSICION_TODOS = "todos"
MOTIVO_COMPOSICION_SOLO_REFACCIONES = "solo_refacciones"
MOTIVO_COMPOSICION_SIN_REFACCIONES = "sin_refacciones"
MOTIVO_COMPOSICIONES = frozenset(
    {
        MOTIVO_COMPOSICION_TODOS,
        MOTIVO_COMPOSICION_SOLO_REFACCIONES,
        MOTIVO_COMPOSICION_SIN_REFACCIONES,
    }
)

_NOMBRE_REFACCIONES = next(
    nombre for nombre in MOTIVOS_NOTIFICACION_CANONICOS if nombre.casefold() == "refacciones"
)


def normalize_motivo_composicion(value: str | None) -> str:
    """
    Normaliza el query param ``motivo_composicion``.

    Parámetros:
        value: valor crudo o None.

    Retorno:
        ``todos``, ``solo_refacciones`` o ``sin_refacciones``.

    Errores:
        ValueError: valor fuera del conjunto permitido.
    """
    if value is None or str(value).strip() == "":
        return MOTIVO_COMPOSICION_TODOS
    normalized = str(value).strip().lower()
    if normalized not in MOTIVO_COMPOSICIONES:
        raise ValueError("motivo_composicion inválido.")
    return normalized


def ids_motivo_refacciones() -> list[int]:
    """
    Ids de catálogo cuyo nombre es el canónico ``Refacciones``.

    No usa un id fijo: el mismo nombre puede tener distinto id por entorno.

    Retorno:
        Ids de ``motivo``. Lista vacía si el catálogo no tiene esa fila.
    """
    rows = (
        db.session.query(Motivo.id)
        .filter(db.func.lower(db.func.trim(Motivo.nombre)) == _NOMBRE_REFACCIONES.casefold())
        .all()
    )
    return [int(row[0]) for row in rows]


def _ids_motivos_activos(notificacion_ids: Iterable[int]) -> dict[int, set[int]]:
    """Motivos vigentes (``deleted_at`` nulo) agrupados por notificación."""
    ids = sorted({int(nid) for nid in notificacion_ids if nid})
    if not ids:
        return {}
    rows = (
        db.session.query(
            notificacion_motivo.c.notificacion_id,
            notificacion_motivo.c.motivo,
        )
        .filter(notificacion_motivo.c.notificacion_id.in_(ids))
        .filter(notificacion_motivo.c.deleted_at.is_(None))
        .all()
    )
    grouped: dict[int, set[int]] = {}
    for notificacion_id, motivo_id in rows:
        grouped.setdefault(int(notificacion_id), set()).add(int(motivo_id))
    return grouped


def _coincide(motivo_ids: set[int], ref_ids: set[int], composicion: str) -> bool:
    if composicion == MOTIVO_COMPOSICION_SOLO_REFACCIONES:
        return bool(motivo_ids) and motivo_ids <= ref_ids
    if composicion == MOTIVO_COMPOSICION_SIN_REFACCIONES:
        return motivo_ids.isdisjoint(ref_ids)
    return True


def filter_actuaciones_por_motivo_composicion(acts: list, composicion: str | None) -> list:
    """
    Recorta actuaciones de notificación ya cargadas según la composición.

    ``todos`` no altera la lista. ``solo_refacciones`` exige que todos los motivos
    vigentes sean Refacciones. ``sin_refacciones`` excluye las que lo incluyen.
    Una notificación con Refacciones y otro motivo no entra en esas dos opciones.

    Parámetros:
        acts: actuaciones con ``notificacion_id``.
        composicion: valor ya validado o None.

    Retorno:
        Subconjunto en el orden original.
    """
    modo = normalize_motivo_composicion(composicion)
    if modo == MOTIVO_COMPOSICION_TODOS or not acts:
        return list(acts)
    ref_ids = set(ids_motivo_refacciones())
    grouped = _ids_motivos_activos(
        int(act.notificacion_id) for act in acts if getattr(act, "notificacion_id", None)
    )
    out = []
    for act in acts:
        nid = getattr(act, "notificacion_id", None)
        motivo_ids = grouped.get(int(nid), set()) if nid is not None else set()
        if _coincide(motivo_ids, ref_ids, modo):
            out.append(act)
    return out


def criterio_sql_motivo_composicion(
    notificacion_id_column: ColumnElement,
    composicion: str | None,
) -> ColumnElement | None:
    """
    Criterio SQLAlchemy para la misma regla, aplicable a un id de notificación.

    Parámetros:
        notificacion_id_column: columna ``notificacion.id`` o ``actuaciones.notificacion_id``.
        composicion: valor ya validado o None.

    Retorno:
        Expresión de filtro, o None si la composición es ``todos``.
    """
    modo = normalize_motivo_composicion(composicion)
    if modo == MOTIVO_COMPOSICION_TODOS:
        return None
    ref_ids = ids_motivo_refacciones()
    enlace = notificacion_motivo.c.notificacion_id == notificacion_id_column
    vigente = notificacion_motivo.c.deleted_at.is_(None)
    if modo == MOTIVO_COMPOSICION_SOLO_REFACCIONES:
        if not ref_ids:
            return false()
        tiene_ref = exists().where(
            and_(enlace, notificacion_motivo.c.motivo.in_(ref_ids), vigente)
        )
        tiene_otro = exists().where(
            and_(enlace, notificacion_motivo.c.motivo.notin_(ref_ids), vigente)
        )
        return and_(tiene_ref, ~tiene_otro)
    if not ref_ids:
        return true()
    tiene_ref = exists().where(
        and_(enlace, notificacion_motivo.c.motivo.in_(ref_ids), vigente)
    )
    return ~tiene_ref
