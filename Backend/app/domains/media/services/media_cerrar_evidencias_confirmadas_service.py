"""Cierre automático del pendiente compartido cuando la selección quedó confirmada."""

from __future__ import annotations

from app.database import db
from app.domains.actuaciones.services.completar_trabajo_pendiente_filters import (
    _pending_completar_trabajo_filter,
)
from app.domains.actuaciones.services.completar_trabajo_ruta_item_access import (
    assert_current_user_can_access_ruta_item,
)
from app.models import Archivo, RutaItem, RutaItemArchivo


class CerrarEvidenciasConfirmadasError(Exception):
    """El trabajo no está en condiciones de cerrar evidencias por confirmación."""

    def __init__(self, message: str, *, status_code: int = 422) -> None:
        super().__init__(message)
        self.status_code = status_code


def _contar_pending_completar_lectura_actual(ruta_item_id: int) -> int:
    """
    Cuenta PENDING de Completar trabajo con lectura actual (FOR UPDATE), no con el conteo del cliente.

    El ítem de ruta ya debe estar bloqueado en esta transacción.
    """
    rows = (
        RutaItemArchivo.query.join(Archivo, Archivo.id == RutaItemArchivo.archivo_id)
        .filter(_pending_completar_trabajo_filter(ruta_item_id))
        .with_for_update()
        .all()
    )
    return len(rows)


def cerrar_evidencias_pendientes_confirmadas(ruta_item_id: int) -> dict:
    """
    Apaga la marca compartida si no hay PENDING de Completar trabajo en el momento del candado.

    No escribe ``fotos_pendientes_cerradas_at``. Si esa fecha existe, no la borra ni reabre la marca.
    Si hay PENDING y la marca estaba apagada sin finalización explícita, la vuelve a abrir.

    Parámetros:
        ruta_item_id: ítem FINALIZADO.

    Retorno:
        Dict con ``closed``, ``already_closed``, ``explicit_finalize`` y ``pending_count``.

    Errores:
        RutaItemAccessError: 401/403/404.
        CerrarEvidenciasConfirmadasError: 422 si el ítem no está FINALIZADO.
    """
    assert_current_user_can_access_ruta_item(
        int(ruta_item_id),
        allow_actuacion_assignment=True,
    )
    item = (
        db.session.query(RutaItem)
        .filter(RutaItem.id == int(ruta_item_id))
        .with_for_update()
        .populate_existing()
        .one()
    )
    if item.estado_ruta_item != "FINALIZADO":
        raise CerrarEvidenciasConfirmadasError(
            "Solo se confirman evidencias de un trabajo ya guardado (FINALIZADO).",
            status_code=422,
        )

    pending = _contar_pending_completar_lectura_actual(int(item.id))
    explicit = item.fotos_pendientes_cerradas_at is not None

    if pending > 0:
        if not explicit and not item.evidencias_pendientes_abiertas:
            item.evidencias_pendientes_abiertas = True
        db.session.commit()
        return {
            "closed": False,
            "already_closed": False,
            "explicit_finalize": explicit,
            "pending_count": pending,
        }

    already = not bool(item.evidencias_pendientes_abiertas)
    if not explicit:
        item.evidencias_pendientes_abiertas = False
    db.session.commit()
    return {
        "closed": True,
        "already_closed": already or explicit,
        "explicit_finalize": explicit,
        "pending_count": 0,
    }
