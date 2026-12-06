"""Solicitud anticipada de inspección: bandeja, plazo, anulación y permisos."""

from __future__ import annotations

from datetime import date, timedelta
from threading import Thread
from uuid import uuid4

import pytest
from flask_jwt_extended import create_access_token
from sqlalchemy import text

from app.database import db
from app.domains.actuaciones.services.expediente_completion_service import (
    complete_expediente_from_actuacion,
)
from app.domains.actuaciones.services.notificacion_iniciador_service import (
    _eligible_inspecciones_vencidas,
    _revoke_obsolete_reinspeccion_notificacion_iniciadores,
    list_reinspeccion_notificacion_operativas,
    materializacion_notificacion_vencida_on_read_enabled,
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
from tests.helpers.service_actor import jwt_request_context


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


def _exigir_destino_local() -> None:
    """Falla antes de escribir si la sesión no es la base local de prueba."""
    host = (db.engine.url.host or "").lower()
    nombre = (db.engine.url.database or "").lower()
    assert host in {"127.0.0.1", "localhost"}
    assert nombre == "digitaliza_test"
    assert db.session.execute(text("SELECT DATABASE()")).scalar() == "digitaliza_test"
    assert materializacion_notificacion_vencida_on_read_enabled() is False


def _foto_solicitud(notificacion_id: int) -> dict[str, int]:
    """Lee iniciadores y solicitudes en una conexión nueva, fuera de la sesión del alta."""
    db.session.commit()
    db.session.remove()
    iniciadores = text(
        """
        SELECT
          COALESCE(SUM(estado_iniciador = 'PENDIENTE'), 0) AS pendientes,
          COALESCE(SUM(estado_iniciador = 'ANULADO'), 0) AS anulados,
          COALESCE(SUM(
            estado_iniciador NOT IN ('ANULADO', 'CERRADO', 'CERRADO_NO_EXISTE_LOCAL')
          ), 0) AS operativos
        FROM iniciador_ruta
        WHERE notificacion_id = :nid
          AND tipo_iniciador = 'REINSPECCION_NOTIFICACION'
          AND deleted_at IS NULL
        """
    )
    solicitudes = text(
        """
        SELECT
          COALESCE(SUM(deleted_at IS NULL), 0) AS vigentes,
          COALESCE(SUM(deleted_at IS NOT NULL), 0) AS anuladas
        FROM expediente
        WHERE notificacion_id = :nid
          AND tipo_expediente = 'SOLICITUD_INSPECCION'
        """
    )
    with db.engine.connect() as conn:
        ini = conn.execute(iniciadores, {"nid": int(notificacion_id)}).one()
        exp = conn.execute(solicitudes, {"nid": int(notificacion_id)}).one()
    return {
        "pendientes": int(ini.pendientes),
        "anulados": int(ini.anulados),
        "operativos": int(ini.operativos),
        "vigentes": int(exp.vigentes),
        "anuladas": int(exp.anuladas),
    }


def _en_api_pendientes(app, actor_user_id: int, act_id: int, calle: str) -> bool:
    """Consulta la bandeja por HTTP, en un request nuevo, sin sincronizar vencimientos."""
    db.session.remove()
    token = create_access_token(identity=str(actor_user_id))
    resp = app.test_client().get(
        "/actuaciones/pendientes-notificacion",
        query_string={"calle_q": calle},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200, resp.get_json()
    return any(int(row["id"]) == int(act_id) for row in resp.get_json())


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


def test_realta_solicitud_queda_en_pendiente_reinspeccion_sin_sync(
    app_ctx, actor_user_id: int
) -> None:
    """
    Anular y registrar otra solicitud deja un iniciador pendiente visible al instante.

    Cubre el mismo número y año, y un número distinto. La lectura es por SQL en
    otra conexión y por el GET de la bandeja, sin sincronizar vencimientos.
    """
    _exigir_destino_local()
    calle = f"Zzsol2{uuid4().hex[:8]}"
    futuro = date.today() + timedelta(days=30)
    noti_ids: list[int] = []
    try:
        act, noti = _notificacion(calle, vence=futuro)
        act_id = int(act.id)
        noti_id = int(noti.id)
        noti_ids.append(noti_id)
        primera = registrar_solicitud_inspeccion(act, _num(), date.today(), "2026")
        numero = primera["expediente"].numero_expediente
        anio = primera["expediente"].anio
        primera_id = int(primera["expediente"].id)

        foto = _foto_solicitud(noti_id)
        assert foto == {
            "pendientes": 1,
            "anulados": 0,
            "operativos": 1,
            "vigentes": 1,
            "anuladas": 0,
        }
        assert _en_bandeja(act_id, calle)
        assert _en_api_pendientes(app_ctx, actor_user_id, act_id, calle)

        act = db.session.get(Actuaciones, act_id)
        anular_solicitud_inspeccion(act_id, primera_id)
        foto = _foto_solicitud(noti_id)
        assert foto["pendientes"] == 0
        assert foto["operativos"] == 0
        assert foto["anulados"] == 1
        assert foto["vigentes"] == 0
        assert foto["anuladas"] == 1
        assert not _en_bandeja(act_id, calle)
        assert not _en_api_pendientes(app_ctx, actor_user_id, act_id, calle)

        act = db.session.get(Actuaciones, act_id)
        misma = registrar_solicitud_inspeccion(act, numero, date.today(), anio)
        assert int(misma["expediente"].id) != primera_id
        assert misma["expediente"].deleted_at is None
        assert misma["expediente"].numero_expediente == numero
        misma_id = int(misma["expediente"].id)
        foto = _foto_solicitud(noti_id)
        assert foto["pendientes"] == 1
        assert foto["operativos"] == 1
        assert foto["anulados"] == 1
        assert foto["vigentes"] == 1
        assert foto["anuladas"] == 1
        assert _en_bandeja(act_id, calle)
        assert _en_api_pendientes(app_ctx, actor_user_id, act_id, calle)
        with db.engine.connect() as conn:
            previa = conn.execute(
                text("SELECT deleted_at IS NOT NULL FROM expediente WHERE id = :id"),
                {"id": primera_id},
            ).scalar()
        assert int(previa) == 1

        act = db.session.get(Actuaciones, act_id)
        anular_solicitud_inspeccion(act_id, misma_id)
        distinta = registrar_solicitud_inspeccion(act, _num(), date.today(), "2026")
        assert distinta["expediente"].numero_expediente != numero
        foto = _foto_solicitud(noti_id)
        assert foto["pendientes"] == 1
        assert foto["operativos"] == 1
        assert foto["vigentes"] == 1
        assert foto["anuladas"] == 2
        assert _en_bandeja(act_id, calle)
        assert _en_api_pendientes(app_ctx, actor_user_id, act_id, calle)
    finally:
        _limpiar(noti_ids, [])


def test_solicitud_comprometida_no_se_edita_ni_se_anula(
    app_ctx, actor_user_id: int
) -> None:
    """
    Pool y ruta abierta bloquean edición y anulación sin tocar la planificación.

    Un trabajo ya completado no está comprometido: se puede corregir la solicitud
    y el ítem, la ruta y el iniciador cumplido quedan igual.
    """
    _exigir_destino_local()
    calle = f"Zzsol3{uuid4().hex[:8]}"
    futuro = date.today() + timedelta(days=25)
    noti_ids: list[int] = []
    ruta_ids: list[int] = []
    user = db.session.get(User, actor_user_id)
    assert user is not None
    rol_original = user.role

    def rechaza(act_id: int, expediente_id: int) -> None:
        with pytest.raises(RuntimeError, match="no se puede editar ni anular"):
            actualizar_solicitud_inspeccion(
                act_id,
                expediente_id,
                numero_expediente="777777",
                fecha_expediente=date.today(),
            )
        db.session.rollback()
        with pytest.raises(RuntimeError, match="no se puede editar ni anular"):
            anular_solicitud_inspeccion(act_id, expediente_id)
        db.session.rollback()

    try:
        act, noti = _notificacion(calle, vence=futuro)
        noti_ids.append(int(noti.id))
        alta = registrar_solicitud_inspeccion(act, _num(), date.today(), "2026")
        expediente_id = int(alta["expediente"].id)
        numero = alta["expediente"].numero_expediente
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
        rechaza(act.id, expediente_id)
        db.session.refresh(pool)
        db.session.refresh(iniciador)
        assert pool.estado == "EN_POOL"
        assert pool.deleted_at is None
        assert iniciador.estado_iniciador == "PENDIENTE"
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
        iniciador.estado_iniciador = "PLANIFICADO"
        db.session.add(item)
        db.session.commit()
        rechaza(act.id, expediente_id)

        ruta.estado_ruta = "PUBLICADA"
        item.estado_ruta_item = "EN_PROCESO"
        iniciador.estado_iniciador = "EN_EJECUCION"
        db.session.commit()
        rechaza(act.id, expediente_id)
        listado = list_notificacion_prorroga_expedientes_for_actuacion(act.id)
        solicitud = next(
            row for row in listado["items"] if row["tipo_expediente"] == "SOLICITUD_INSPECCION"
        )
        assert solicitud["puede_editar"] is False
        assert solicitud["puede_eliminar"] is False
        assert "no se puede editar ni anular" in solicitud["motivo_bloqueo"]
        token = create_access_token(identity=str(actor_user_id))
        resp = app_ctx.test_client().patch(
            f"/actuaciones/{act.id}/notificacion/solicitudes-inspeccion/{expediente_id}",
            json={
                "numero_expediente": "888888",
                "fecha_expediente": date.today().isoformat(),
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 409
        assert "no se puede editar ni anular" in resp.get_json()["detail"]
        db.session.rollback()

        errores: list[str] = []
        otros: list[str] = []

        act_id = int(act.id)

        def _editar_en_paralelo() -> None:
            try:
                with jwt_request_context(app_ctx, actor_user_id):
                    try:
                        actualizar_solicitud_inspeccion(
                            act_id,
                            expediente_id,
                            numero_expediente="999999",
                            fecha_expediente=date.today(),
                        )
                        otros.append("edito")
                    except RuntimeError as exc:
                        errores.append(str(exc))
                    except Exception as exc:
                        otros.append(f"{type(exc).__name__}: {exc}")
                    finally:
                        db.session.rollback()
                        db.session.remove()
            except Exception as exc:
                otros.append(f"{type(exc).__name__}: {exc}")

        primero = Thread(target=_editar_en_paralelo)
        segundo = Thread(target=_editar_en_paralelo)
        primero.start()
        segundo.start()
        primero.join()
        segundo.join()
        assert otros == []
        assert len(errores) == 2
        assert all("no se puede editar ni anular" in mensaje for mensaje in errores)

        ruta.estado_ruta = "EN_CURSO"
        db.session.commit()
        rechaza(act.id, expediente_id)
        db.session.refresh(item)
        db.session.refresh(iniciador)
        db.session.refresh(ruta)
        assert ruta.estado_ruta == "EN_CURSO"
        assert item.estado_ruta_item == "EN_PROCESO"
        assert item.deleted_at is None
        assert iniciador.estado_iniciador == "EN_EJECUCION"
        db.session.refresh(alta["expediente"])
        assert alta["expediente"].numero_expediente == numero

        user.role = "relevador"
        db.session.commit()
        with pytest.raises(PermissionError):
            actualizar_solicitud_inspeccion(
                act.id,
                expediente_id,
                numero_expediente="666666",
                fecha_expediente=date.today(),
            )
        db.session.rollback()
        user.role = rol_original
        db.session.commit()

        ruta.estado_ruta = "CERRADA"
        item.estado_ruta_item = "FINALIZADO"
        item.estado_ejecucion = "REALIZADO"
        iniciador.estado_iniciador = "CUMPLIDO"
        db.session.commit()
        editado = actualizar_solicitud_inspeccion(
            act.id,
            expediente_id,
            numero_expediente="123456",
            fecha_expediente=date.today(),
        )
        assert editado["expediente"].numero_expediente == acta_6("123456")
        db.session.refresh(item)
        db.session.refresh(iniciador)
        db.session.refresh(ruta)
        assert item.estado_ruta_item == "FINALIZADO"
        assert item.estado_ejecucion == "REALIZADO"
        assert iniciador.estado_iniciador == "CUMPLIDO"
        assert ruta.estado_ruta == "CERRADA"
        anular_solicitud_inspeccion(act.id, expediente_id)
        db.session.refresh(item)
        db.session.refresh(iniciador)
        assert item.estado_ruta_item == "FINALIZADO"
        assert iniciador.estado_iniciador == "CUMPLIDO"
    finally:
        db.session.rollback()
        user = db.session.get(User, actor_user_id)
        if user is not None:
            user.role = rol_original
            db.session.commit()
        _limpiar(noti_ids, ruta_ids)
