"""Solicitud anticipada de inspección: bandeja, plazo, anulación y permisos."""

from __future__ import annotations

from datetime import date, timedelta
from uuid import uuid4

import pytest
from flask_jwt_extended import create_access_token

from app.database import db
from app.domains.actuaciones.services.expediente_completion_service import (
    complete_expediente_from_actuacion,
)
from app.domains.actuaciones.services.notificacion_iniciador_service import (
    _eligible_inspecciones_vencidas,
    _revoke_obsolete_reinspeccion_notificacion_iniciadores,
    list_reinspeccion_notificacion_operativas,
)
from app.domains.actuaciones.services.notificacion_prorroga_expedientes_service import (
    list_notificacion_prorroga_expedientes_for_actuacion,
)
from app.domains.actuaciones.services.notificacion_solicitud_inspeccion_service import (
    actualizar_solicitud_inspeccion,
    anular_solicitud_inspeccion,
    registrar_solicitud_inspeccion,
)
from app.domains.actuaciones.services.notificacion_timing_service import (
    inicializar_timing_notificacion,
)
from app.models import (
    Actuaciones,
    Domicilio,
    Expediente,
    IniciadorRuta,
    Notificacion,
    OrdenTrabajo,
    RutaItem,
    RutaPoolDia,
    RutaTrabajo,
    User,
)
from app.utils.actas import acta_6


def _num() -> str:
    return uuid4().hex[:6].upper()


def _notificacion(
    calle: str,
    *,
    vence: date | None,
    fecha_notificacion: date | None = None,
) -> tuple[Actuaciones, Notificacion]:
    ot = OrdenTrabajo(numero_acta=_num(), anio=2026, mes=3)
    db.session.add(ot)
    db.session.flush()
    dom = Domicilio(calle=calle, numero="10")
    db.session.add(dom)
    db.session.flush()
    noti = Notificacion(numero_acta=_num(), anio=2026, mes=3)
    db.session.add(noti)
    db.session.flush()
    inicializar_timing_notificacion(
        noti, fecha_notificacion=fecha_notificacion or date(2026, 3, 1)
    )
    if vence is not None:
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


def _bloqueantes(notificacion_id: int) -> list[IniciadorRuta]:
    return (
        IniciadorRuta.query.filter(
            IniciadorRuta.notificacion_id == int(notificacion_id),
            IniciadorRuta.tipo_iniciador == "REINSPECCION_NOTIFICACION",
            IniciadorRuta.deleted_at.is_(None),
            IniciadorRuta.estado_iniciador.notin_(("ANULADO", "CERRADO", "CERRADO_NO_EXISTE_LOCAL")),
        )
        .order_by(IniciadorRuta.id.asc())
        .all()
    )


def _en_bandeja(act_id: int, calle: str) -> bool:
    rows = list_reinspeccion_notificacion_operativas(calle_q=calle)
    return any(int(row.id) == int(act_id) for row in rows)


def _limpiar(notificacion_ids: list[int], ruta_ids: list[int]) -> None:
    db.session.rollback()
    if notificacion_ids:
        iniciador_ids = [
            int(row.id)
            for row in IniciadorRuta.query.filter(
                IniciadorRuta.notificacion_id.in_(notificacion_ids)
            ).all()
        ]
        if iniciador_ids:
            RutaItem.query.filter(RutaItem.iniciador_ruta_id.in_(iniciador_ids)).delete(
                synchronize_session=False
            )
            RutaPoolDia.query.filter(RutaPoolDia.iniciador_ruta_id.in_(iniciador_ids)).delete(
                synchronize_session=False
            )
            IniciadorRuta.query.filter(IniciadorRuta.id.in_(iniciador_ids)).delete(
                synchronize_session=False
            )
        Expediente.query.filter(Expediente.notificacion_id.in_(notificacion_ids)).delete(
            synchronize_session=False
        )
        actos = Actuaciones.query.filter(
            Actuaciones.notificacion_id.in_(notificacion_ids)
        ).all()
        ot_ids = [int(row.orden_trabajo_id) for row in actos if row.orden_trabajo_id]
        dom_ids = [int(row.domicilio_id) for row in actos if row.domicilio_id]
        Actuaciones.query.filter(Actuaciones.notificacion_id.in_(notificacion_ids)).delete(
            synchronize_session=False
        )
        Notificacion.query.filter(Notificacion.id.in_(notificacion_ids)).delete(
            synchronize_session=False
        )
        if dom_ids:
            Domicilio.query.filter(Domicilio.id.in_(dom_ids)).delete(synchronize_session=False)
        if ot_ids:
            OrdenTrabajo.query.filter(OrdenTrabajo.id.in_(ot_ids)).delete(
                synchronize_session=False
            )
    if ruta_ids:
        RutaTrabajo.query.filter(RutaTrabajo.id.in_(ruta_ids)).delete(synchronize_session=False)
    db.session.commit()


def _ruta(actor_id: int, estado: str) -> RutaTrabajo:
    ruta = RutaTrabajo(
        fecha=date.today(),
        turno="TARDE",
        estado_ruta=estado,
        numero=int(uuid4().hex[:4], 16) % 32000 + 1,
        created_by_user_id=actor_id,
    )
    db.session.add(ruta)
    db.session.flush()
    return ruta


def test_solicitud_anticipada_bandeja_edicion_anulacion_y_permisos(
    app_ctx, actor_user_id: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    La solicitud habilita la reinspección antes del vencimiento, no mueve el plazo
    y no se confunde con una prórroga de 0 días.
    """
    calle = f"Zzsol{uuid4().hex[:10]}"
    futuro = date.today() + timedelta(days=40)
    noti_ids: list[int] = []
    ruta_ids: list[int] = []
    user = db.session.get(User, actor_user_id)
    assert user is not None
    try:
        act, noti = _notificacion(calle, vence=futuro)
        noti_ids.append(int(noti.id))
        vencimiento = noti.fecha_vencimiento
        prorroga = noti.prorroga_dias

        alta = registrar_solicitud_inspeccion(act, _num(), date.today(), "2026")
        assert alta["next_state_hint"] == "SOLICITUD_INSPECCION_REGISTRADA"
        db.session.refresh(noti)
        assert noti.fecha_vencimiento == vencimiento
        assert noti.prorroga_dias == prorroga
        assert alta["expediente"].tipo_expediente == "SOLICITUD_INSPECCION"
        assert alta["expediente"].prorroga_dias_otorgados is None
        iniciadores = _bloqueantes(noti.id)
        assert len(iniciadores) == 1
        assert iniciadores[0].estado_iniciador == "PENDIENTE"
        assert iniciadores[0].created_by_user_id == actor_user_id
        assert _en_bandeja(act.id, calle)
        assert int(act.id) not in {int(row.id) for row in _eligible_inspecciones_vencidas()}

        with pytest.raises(RuntimeError, match="solicitud de inspección vigente"):
            registrar_solicitud_inspeccion(act, _num(), date.today(), "2026")
        assert len(_bloqueantes(noti.id)) == 1
        with pytest.raises(RuntimeError, match="ya existe"):
            registrar_solicitud_inspeccion(
                act,
                alta["expediente"].numero_expediente,
                date.today(),
                alta["expediente"].anio,
            )
        assert len(_bloqueantes(noti.id)) == 1

        editado = actualizar_solicitud_inspeccion(
            act.id,
            alta["expediente"].id,
            numero_expediente="654321",
            fecha_expediente=date.today(),
        )
        db.session.refresh(noti)
        assert noti.fecha_vencimiento == vencimiento
        assert editado["expediente"].deleted_at is None
        assert editado["expediente"].numero_expediente == acta_6("654321")
        assert _bloqueantes(noti.id)[0].estado_iniciador == "PENDIENTE"
        listado = list_notificacion_prorroga_expedientes_for_actuacion(act.id)
        tipos = {item["tipo_expediente"] for item in listado["items"]}
        assert "SOLICITUD_INSPECCION" in tipos
        assert listado["plazos_otorgados"] == 0

        _revoke_obsolete_reinspeccion_notificacion_iniciadores(date.today())
        db.session.refresh(_bloqueantes(noti.id)[0])
        assert _bloqueantes(noti.id)[0].estado_iniciador == "PENDIENTE"
        db.session.rollback()

        iniciador = _bloqueantes(noti.id)[0]
        pool = RutaPoolDia(
            fecha=date.today(),
            usuario_id=actor_user_id,
            origen_tipo="INICIADOR",
            iniciador_ruta_id=iniciador.id,
            domicilio_id=act.domicilio_id,
            estado="EN_POOL",
        )
        db.session.add(pool)
        db.session.commit()
        with pytest.raises(RuntimeError, match="pool"):
            anular_solicitud_inspeccion(act.id, alta["expediente"].id)
        db.session.refresh(iniciador)
        db.session.refresh(pool)
        assert iniciador.estado_iniciador == "PENDIENTE"
        assert pool.estado == "EN_POOL"
        assert pool.deleted_at is None
        db.session.delete(pool)
        db.session.commit()

        ruta = _ruta(actor_user_id, "BORRADOR")
        ruta_ids.append(int(ruta.id))
        item = RutaItem(
            ruta_trabajo_id=ruta.id,
            iniciador_ruta_id=iniciador.id,
            estado_ruta_item="ASIGNADO",
            created_by_user_id=actor_user_id,
        )
        db.session.add(item)
        db.session.commit()
        for estado_ruta in ("BORRADOR", "PUBLICADA", "EN_CURSO", "CERRADA"):
            ruta.estado_ruta = estado_ruta
            db.session.commit()
            with pytest.raises(RuntimeError, match="ruta"):
                anular_solicitud_inspeccion(act.id, alta["expediente"].id)
            db.session.refresh(item)
            db.session.refresh(iniciador)
            assert item.deleted_at is None
            assert iniciador.estado_iniciador == "PENDIENTE"
        db.session.delete(item)
        db.session.commit()

        for estado_ini in ("PLANIFICADO", "EN_EJECUCION"):
            iniciador.estado_iniciador = estado_ini
            db.session.commit()
            with pytest.raises(RuntimeError, match="ruta"):
                anular_solicitud_inspeccion(act.id, alta["expediente"].id)
            db.session.refresh(iniciador)
            assert iniciador.estado_iniciador == estado_ini
        iniciador.estado_iniciador = "PENDIENTE"
        db.session.commit()

        primera = anular_solicitud_inspeccion(act.id, alta["expediente"].id)
        assert primera["habilitacion_anticipada_retirada"] is True
        db.session.refresh(noti)
        assert noti.fecha_vencimiento == vencimiento
        db.session.refresh(alta["expediente"])
        assert alta["expediente"].deleted_at is not None
        assert db.session.get(Expediente, alta["expediente"].id) is not None
        nueva = registrar_solicitud_inspeccion(act, _num(), date.today(), "2026")
        assert nueva["expediente"].id != alta["expediente"].id
        db.session.refresh(alta["expediente"])
        assert alta["expediente"].deleted_at is not None
        assert nueva["expediente"].deleted_at is None
        anular_solicitud_inspeccion(act.id, nueva["expediente"].id)
        db.session.refresh(nueva["expediente"])
        assert nueva["expediente"].deleted_at is not None
        assert _bloqueantes(noti.id) == []
        assert not _en_bandeja(act.id, calle)

        vencida_act, vencida = _notificacion(calle, vence=date.today())
        noti_ids.append(int(vencida.id))
        sol_vencida = registrar_solicitud_inspeccion(vencida_act, _num(), date.today(), "2026")
        with pytest.raises(RuntimeError, match="solicitud de inspección vigente"):
            registrar_solicitud_inspeccion(vencida_act, _num(), date.today(), "2026")
        assert len(_bloqueantes(vencida.id)) == 1
        anular_solicitud_inspeccion(vencida_act.id, sol_vencida["expediente"].id)
        assert len(_bloqueantes(vencida.id)) == 1
        assert _bloqueantes(vencida.id)[0].estado_iniciador == "PENDIENTE"
        assert _en_bandeja(vencida_act.id, calle)

        cero_act, cero = _notificacion(calle, vence=None, fecha_notificacion=date.today())
        noti_ids.append(int(cero.id))
        assert cero.fecha_vencimiento is not None and cero.fecha_vencimiento > date.today()
        vencimiento_cero = cero.fecha_vencimiento
        monkeypatch.setattr(
            "app.domains.actuaciones.services.expediente_completion_service."
            "revoke_reinspeccion_notificacion_iniciadores_obsoletos",
            lambda **_kwargs: 0,
        )
        prorroga_cero = complete_expediente_from_actuacion(
            cero_act.id,
            {
                "expediente_numero": _num(),
                "fecha_expediente": date.today().isoformat(),
                "source_type": "NOTIFICACION",
                "prorroga_dias": 0,
            },
        )
        db.session.refresh(cero)
        assert prorroga_cero["expediente"].tipo_expediente == "PRORROGA_NOTIFICACION"
        assert prorroga_cero["expediente"].prorroga_dias_otorgados == 0
        assert cero.fecha_vencimiento == vencimiento_cero
        assert _bloqueantes(cero.id) == []
        assert not _en_bandeja(cero_act.id, calle)

        permiso_act, permiso_noti = _notificacion(calle, vence=futuro)
        noti_ids.append(int(permiso_noti.id))
        permiso = registrar_solicitud_inspeccion(permiso_act, _num(), date.today(), "2026")
        user.role = "relevador"
        db.session.commit()
        with pytest.raises(PermissionError):
            registrar_solicitud_inspeccion(permiso_act, _num(), date.today(), "2026")
        user.role = "relevamiento"
        db.session.commit()
        with pytest.raises(PermissionError):
            anular_solicitud_inspeccion(permiso_act.id, permiso["expediente"].id)
        user.role = "admin"
        db.session.commit()
        admin_act, admin_noti = _notificacion(calle, vence=futuro)
        noti_ids.append(int(admin_noti.id))
        registrar_solicitud_inspeccion(admin_act, _num(), date.today(), "2026")
        assert _en_bandeja(admin_act.id, calle)

        user.role = "relevador"
        db.session.commit()
        token = create_access_token(identity=str(actor_user_id))
        resp = app_ctx.test_client().post(
            f"/actuaciones/{act.id}/expediente",
            json={
                "expediente_numero": _num(),
                "fecha_expediente": date.today().isoformat(),
                "source_type": "NOTIFICACION",
                "tipo_gestion": "SOLICITUD_INSPECCION",
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 403
        user.role = "usuario"
        db.session.commit()
    finally:
        if user is not None:
            user.role = "usuario"
            db.session.commit()
        _limpiar(noti_ids, ruta_ids)
