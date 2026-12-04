"""Composición de motivos en bandejas, historial, paginación y exportación."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.database import db
from app.domains.actuaciones.schemas.pendientes_filters import ActuacionesPendientesFilters
from app.domains.actuaciones.schemas.pendientes_notificacion_filters import (
    PendientesNotificacionFilters,
)
from app.domains.actuaciones.services.notificacion_iniciador_service import (
    list_reinspeccion_notificacion_operativas,
)
from app.domains.actuaciones.services.notificacion_timing_service import (
    inicializar_timing_notificacion,
)
from app.domains.actuaciones.services.pendientes_service import (
    get_historial_notificacion_expediente_paginado,
    get_pendientes_expediente,
)
from app.models import Actuaciones, Domicilio, IniciadorRuta, Motivo, Notificacion, OrdenTrabajo
from app.models.notificacion_motivo import notificacion_motivo


def _unique_num() -> str:
    return uuid4().hex[:6].upper()


def _motivo(nombre: str) -> Motivo:
    row = (
        Motivo.query.filter(db.func.lower(db.func.trim(Motivo.nombre)) == nombre.casefold())
        .order_by(Motivo.id.asc())
        .first()
    )
    if row is not None:
        return row
    row = Motivo(nombre=nombre)
    db.session.add(row)
    db.session.flush()
    return row


def _notificacion_en_calle(calle: str, *, vence: date) -> tuple[Actuaciones, Notificacion]:
    ot = OrdenTrabajo(numero_acta=_unique_num(), anio=2026, mes=3)
    db.session.add(ot)
    db.session.flush()
    dom = Domicilio(calle=calle, numero="1")
    db.session.add(dom)
    db.session.flush()
    noti = Notificacion(numero_acta=_unique_num(), anio=2026, mes=3)
    db.session.add(noti)
    db.session.flush()
    inicializar_timing_notificacion(noti, fecha_notificacion=date(2026, 3, 1))
    noti.fecha_vencimiento = vence
    act = Actuaciones(
        fecha=date(2026, 3, 1),
        mes=3,
        anio=2026,
        tipo="INSPECCION",
        orden_trabajo_id=ot.id,
        notificacion_id=noti.id,
        domicilio_id=dom.id,
    )
    db.session.add(act)
    db.session.flush()
    return act, noti


def _ids(acts: list[Actuaciones]) -> set[int]:
    return {int(act.id) for act in acts}


def test_composicion_invalida_rechazada() -> None:
    """Un valor fuera de Todos / Solo refacciones / Sin refacciones no entra al servicio."""
    with pytest.raises(ValidationError):
        ActuacionesPendientesFilters.model_validate(
            {
                "desde": "2026-01-01",
                "hasta": "2026-12-31",
                "source_type": "notificacion",
                "motivo_composicion": "mixta",
            }
        )
    with pytest.raises(ValidationError):
        PendientesNotificacionFilters.model_validate({"motivo_composicion": "mixta"})


def test_bandejas_historial_paginacion_y_exportacion(app_ctx, actor_user_id: int) -> None:
    """
    Solo refacciones, sin refacciones y la mezcla siguen la misma regla en plazo,
    historial paginado, exportación y cola de reinspección.
    """
    calle = f"Zzcomp{uuid4().hex[:10]}"
    vence = date.today() + timedelta(days=40)
    try:
        ref = _motivo("Refacciones")
        otro = _motivo("Carnet de Sanidad")
        solo_a, noti_solo_a = _notificacion_en_calle(calle, vence=vence)
        solo_b, noti_solo_b = _notificacion_en_calle(calle, vence=vence)
        carnet, noti_carnet = _notificacion_en_calle(calle, vence=vence)
        mixta, noti_mixta = _notificacion_en_calle(calle, vence=vence)
        borrada, noti_borrada = _notificacion_en_calle(calle, vence=vence)
        noti_solo_a.motivos.append(ref)
        noti_solo_b.motivos.append(ref)
        noti_carnet.motivos.append(otro)
        noti_mixta.motivos.append(ref)
        noti_mixta.motivos.append(otro)
        db.session.execute(
            notificacion_motivo.insert().values(
                notificacion_id=borrada.notificacion_id,
                motivo=ref.id,
                deleted_at=datetime(2026, 1, 1),
            )
        )
        db.session.flush()

        def bandeja(composicion: str | None, *, plazo: str | None = "en_plazo") -> set[int]:
            payload: dict = {
                "desde": "2026-01-01",
                "hasta": "2026-12-31",
                "source_type": "notificacion",
                "calle_q": calle,
            }
            if plazo:
                payload["plazo_slice"] = plazo
            if composicion:
                payload["motivo_composicion"] = composicion
            return _ids(get_pendientes_expediente(ActuacionesPendientesFilters.model_validate(payload)))

        todos = {solo_a.id, solo_b.id, carnet.id, mixta.id, borrada.id}
        solo = {solo_a.id, solo_b.id}
        sin = {carnet.id, borrada.id}
        assert bandeja("todos") == todos
        assert bandeja(None) == todos
        assert bandeja("solo_refacciones") == solo
        assert bandeja("sin_refacciones") == sin
        assert mixta.id not in bandeja("solo_refacciones")
        assert mixta.id not in bandeja("sin_refacciones")
        incluye_ref = ActuacionesPendientesFilters.model_validate(
            {
                "desde": "2026-01-01",
                "hasta": "2026-12-31",
                "source_type": "notificacion",
                "calle_q": calle,
                "plazo_slice": "en_plazo",
                "motivo_id": ref.id,
            }
        )
        assert _ids(get_pendientes_expediente(incluye_ref)) == {solo_a.id, solo_b.id, mixta.id, borrada.id}

        combinado_solo = bandeja("solo_refacciones")
        assert combinado_solo == solo
        filters_and = ActuacionesPendientesFilters.model_validate(
            {
                "desde": "2026-01-01",
                "hasta": "2026-12-31",
                "source_type": "notificacion",
                "calle_q": calle,
                "plazo_slice": "en_plazo",
                "motivo_id": otro.id,
                "motivo_composicion": "solo_refacciones",
            }
        )
        assert get_pendientes_expediente(filters_and) == []
        filters_sin = ActuacionesPendientesFilters.model_validate(
            {
                "desde": "2026-01-01",
                "hasta": "2026-12-31",
                "source_type": "notificacion",
                "calle_q": calle,
                "motivo_id": otro.id,
                "motivo_composicion": "sin_refacciones",
            }
        )
        assert _ids(get_pendientes_expediente(filters_sin)) == {carnet.id}

        export_solo = ActuacionesPendientesFilters.model_validate(
            {
                "desde": "2026-01-01",
                "hasta": "2026-12-31",
                "source_type": "notificacion",
                "calle_q": calle,
                "motivo_composicion": "solo_refacciones",
            }
        )
        assert _ids(get_pendientes_expediente(export_solo)) == solo

        page_1, total = get_historial_notificacion_expediente_paginado(
            ActuacionesPendientesFilters.model_validate(
                {
                    "source_type": "notificacion",
                    "calle_q": calle,
                    "motivo_composicion": "solo_refacciones",
                    "page": 1,
                    "page_size": 1,
                    "omitir_rango_fecha": True,
                }
            )
        )
        page_2, total_2 = get_historial_notificacion_expediente_paginado(
            ActuacionesPendientesFilters.model_validate(
                {
                    "source_type": "notificacion",
                    "calle_q": calle,
                    "motivo_composicion": "solo_refacciones",
                    "page": 2,
                    "page_size": 1,
                    "omitir_rango_fecha": True,
                }
            )
        )
        assert total == 2
        assert total_2 == 2
        assert len(page_1) == 1
        assert len(page_2) == 1
        assert _ids(page_1 + page_2) == solo

        for act, noti in (
            (solo_a, noti_solo_a),
            (solo_b, noti_solo_b),
            (carnet, noti_carnet),
            (mixta, noti_mixta),
            (borrada, noti_borrada),
        ):
            noti.fecha_vencimiento = date.today()
            db.session.add(
                IniciadorRuta(
                    tipo_iniciador="REINSPECCION_NOTIFICACION",
                    estado_iniciador="PENDIENTE",
                    fecha_origen=date(2026, 3, 1),
                    anio=2026,
                    mes=3,
                    domicilio_id=act.domicilio_id,
                    notificacion_id=noti.id,
                    actuacion_id=act.id,
                    created_by_user_id=actor_user_id,
                )
            )
        db.session.flush()

        def cola(composicion: str | None) -> set[int]:
            return _ids(
                list_reinspeccion_notificacion_operativas(
                    calle_q=calle,
                    motivo_composicion=composicion,
                )
            )

        assert cola(None) == todos
        assert cola("solo_refacciones") == solo
        assert cola("sin_refacciones") == sin
        assert _ids(
            list_reinspeccion_notificacion_operativas(calle_q=calle, motivo_id=ref.id)
        ) == {solo_a.id, solo_b.id, mixta.id, borrada.id}
    finally:
        db.session.rollback()
