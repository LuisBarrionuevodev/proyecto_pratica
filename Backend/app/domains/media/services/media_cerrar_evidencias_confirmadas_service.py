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


def _gen_actual(item: RutaItem) -> int:
    return int(getattr(item, "evidencias_cierre_gen", 0) or 0)


def _payload(
    item: RutaItem,
    *,
    closed: bool,
    already_closed: bool,
    pending: int,
    accepted_incomplete: bool,
    stale: bool = False,
) -> dict:
    return {
        "closed": closed,
        "already_closed": already_closed,
        "explicit_finalize": item.fotos_pendientes_cerradas_at is not None,
        "pending_count": pending,
        "accepted_incomplete": accepted_incomplete,
        "stale": stale,
        "evidencias_cierre_gen": _gen_actual(item),
    }


def cerrar_evidencias_pendientes_confirmadas(
    ruta_item_id: int,
    *,
    aceptar_carga_incompleta: bool = False,
    evidencias_cierre_gen: int | None = None,
) -> dict:
    """
    Apaga la marca compartida del pendiente de fotos.

    Cierre automático (``aceptar_carga_incompleta=False``):
        Solo cierra si no hay PENDING de Completar trabajo en el candado.
        Si hay PENDING y la marca estaba apagada sin Finalizar por ahora, la vuelve a abrir.
        No exige generación.

    Cierre explícito (``aceptar_carga_incompleta=True``):
        Exige ``evidencias_cierre_gen`` igual a la del ítem bajo el mismo candado.
        Si la gen no coincide, no apaga ni reabre. Si coincide, cierra aunque queden PENDING.
        No borra intents ni fotos READY. No escribe ``fotos_pendientes_cerradas_at``.

    Parámetros:
        ruta_item_id: ítem FINALIZADO.
        aceptar_carga_incompleta: el inspector aceptó cerrar con una carga anterior a medias.
        evidencias_cierre_gen: generación congelada por el cliente (obligatoria si aceptar).

    Retorno:
        Dict con ``closed``, ``already_closed``, ``explicit_finalize``, ``pending_count``,
        ``accepted_incomplete``, ``stale`` y ``evidencias_cierre_gen``.

    Errores:
        RutaItemAccessError: 401/403/404.
        CerrarEvidenciasConfirmadasError: 422 si el ítem no está FINALIZADO o falta la gen.
    """
    aceptar = bool(aceptar_carga_incompleta)
    if aceptar and evidencias_cierre_gen is None:
        raise CerrarEvidenciasConfirmadasError(
            "Falta evidencias_cierre_gen para cerrar con una carga incompleta.",
            status_code=422,
        )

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

    if aceptar and int(evidencias_cierre_gen) != _gen_actual(item):
        db.session.rollback()
        item = db.session.get(RutaItem, int(ruta_item_id))
        assert item is not None
        return _payload(
            item,
            closed=False,
            already_closed=False,
            pending=pending,
            accepted_incomplete=False,
            stale=True,
        )

    if pending > 0 and not aceptar:
        if not explicit and not item.evidencias_pendientes_abiertas:
            item.evidencias_pendientes_abiertas = True
        db.session.commit()
        return _payload(
            item,
            closed=False,
            already_closed=False,
            pending=pending,
            accepted_incomplete=False,
        )

    already = not bool(item.evidencias_pendientes_abiertas)
    if not explicit:
        item.evidencias_pendientes_abiertas = False
    db.session.commit()
    return _payload(
        item,
        closed=True,
        already_closed=already or explicit,
        pending=pending,
        accepted_incomplete=aceptar and pending > 0,
    )
