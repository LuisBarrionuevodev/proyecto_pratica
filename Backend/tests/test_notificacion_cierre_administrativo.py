"""Cierre administrativo: no es una reinspección y el expediente es opcional."""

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
from app.domains.actuaciones.services.notificacion_cierre_administrativo_service import (
    actualizar_cierre_administrativo,
    anular_cierre_administrativo,
    desvincular_expediente_cierre,
    registrar_cierre_administrativo,
)
from app.domains.actuaciones.services.notificacion_iniciador_service import (
    _eligible_inspecciones_vencidas,
    list_reinspeccion_notificacion_operativas,
    materializacion_notificacion_vencida_on_read_enabled,
    materializar_iniciador_reinspeccion_notificacion,
)
from app.domains.actuaciones.services.notificacion_plazo_expediente_edit_service import (
    delete_notificacion_prorroga_expediente,
    update_notificacion_prorroga_expediente,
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
from app.domains.actuaciones.services.pendientes_service import (
    build_seguimiento_notificacion_por_actuacion_id,
)
from app.domains.actuaciones.utils.notificacion_plazo_slice import (
    filter_actuaciones_notificacion_por_plazo_slice,
)
from app.models import (
    Actuaciones,
    Domicilio,
    Expediente,
    IniciadorRuta,
    Notificacion,
    NotificacionCierreAdministrativo,
    OrdenTrabajo,
    RutaItem,
    RutaPoolDia,
    RutaTrabajo,
    User,
)
from tests.helpers.service_actor import jwt_request_context

MOTIVOS = (
    "DOCUMENTACION_PRESENTADA",
    "CAMBIO_TITULARIDAD",
    "LOCAL_CERRADO_PERMANENTE",
    "OTRO",
)


def _num() -> str:
    return f"{uuid4().int % 900000 + 100000:06d}"


def _exigir_destino_local() -> None:
    host = (db.engine.url.host or "").lower()
    nombre = (db.engine.url.database or "").lower()
    assert host in {"127.0.0.1", "localhost"}
    assert nombre == "digitaliza_test"
    assert db.session.execute(text("SELECT DATABASE()")).scalar() == "digitaliza_test"
    assert materializacion_notificacion_vencida_on_read_enabled() is False


def _notificacion(calle: str, *, vence: date) -> tuple[Actuaciones, Notificacion]:
    ot = OrdenTrabajo(numero_acta=_num(), anio=2026, mes=3)
    db.session.add(ot)
    db.session.flush()
    dom = Domicilio(calle=calle, numero="10")
    db.session.add(dom)
    db.session.flush()
    noti = Notificacion(numero_acta=_num(), anio=2026, mes=3)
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
        NotificacionCierreAdministrativo.query.filter(
            NotificacionCierreAdministrativo.notificacion_id.in_(notificacion_ids)
        ).delete(synchronize_session=False)
        if iniciador_ids:
            IniciadorRuta.query.filter(IniciadorRuta.id.in_(iniciador_ids)).delete(
                synchronize_session=False
            )
        Expediente.query.filter(Expediente.notificacion_id.in_(notificacion_ids)).delete(
            synchronize_session=False
        )
        ids_sql = ",".join(str(int(item)) for item in notificacion_ids)
        db.session.execute(text(f"DELETE FROM notificacion_motivo WHERE notificacion_id IN ({ids_sql})"))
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


def _operativos(notificacion_id: int) -> list[IniciadorRuta]:
    return (
        IniciadorRuta.query.filter(
            IniciadorRuta.notificacion_id == int(notificacion_id),
            IniciadorRuta.deleted_at.is_(None),
            IniciadorRuta.estado_iniciador.notin_(
                ("ANULADO", "CERRADO", "CERRADO_NO_EXISTE_LOCAL")
            ),
        )
        .order_by(IniciadorRuta.id.asc())
        .all()
    )


def _cerrar(act: Actuaciones, motivo: str, *, con_expediente: bool) -> dict:
    numero = _num() if con_expediente else None
    fecha = date(2026, 6, 2) if con_expediente else None
    return registrar_cierre_administrativo(
        int(act.id),
        motivo=motivo,
        numero_expediente=numero,
        fecha_expediente=fecha,
    )


def test_cierre_por_motivo_con_y_sin_expediente_no_crea_visita(app_ctx, actor_user_id: int) -> None:
    """Cada motivo cierra la notificación entera, con expediente o sin él, y sin visita."""
    _exigir_destino_local()
    noti_ids: list[int] = []
    futuro = date.today() + timedelta(days=20)
    try:
        for motivo in MOTIVOS:
            for con_expediente in (False, True):
                calle = f"Zzcie{uuid4().hex[:8]}"
                act, noti = _notificacion(calle, vence=futuro)
                noti_ids.append(int(noti.id))
                vencimiento = noti.fecha_vencimiento
                prorroga = noti.prorroga_dias
                actos_antes = Actuaciones.query.filter_by(notificacion_id=noti.id).count()
                ot_antes = OrdenTrabajo.query.count()
                resultado = _cerrar(act, motivo, con_expediente=con_expediente)
                cierre = resultado["cierre"]
                assert cierre["motivo"] == motivo
                assert cierre["vigente"] is True
                assert cierre["created_by_user_id"] == actor_user_id
                if con_expediente:
                    assert cierre["expediente_id"] is not None
                else:
                    assert cierre["expediente_id"] is None
                if motivo == "DOCUMENTACION_PRESENTADA":
                    assert cierre["documentacion_presentada"] is True
                else:
                    assert cierre["documentacion_presentada"] is False
                db.session.refresh(noti)
                assert noti.fecha_vencimiento == vencimiento
                assert noti.prorroga_dias == prorroga
                assert Actuaciones.query.filter_by(notificacion_id=noti.id).count() == actos_antes
                assert OrdenTrabajo.query.count() == ot_antes
                assert _operativos(noti.id) == []
                assert int(act.id) not in {
                    int(row.id)
                    for row in filter_actuaciones_notificacion_por_plazo_slice([act], "en_plazo")
                }
                seg = build_seguimiento_notificacion_por_actuacion_id([act])[int(act.id)]
                assert seg["actuacion_id"] is None
                assert seg["orden_trabajo_numero"] is None
                assert seg["inspectores_texto"] is None
                if motivo == "DOCUMENTACION_PRESENTADA":
                    assert seg["estado"] == "CIERRE_ADMINISTRATIVO_DOCUMENTACION"
                    assert seg["motivo_cierre_etiqueta"] == "Presenta la documentación"
                    assert seg["faltas_subsanadas"] is None
                    if con_expediente:
                        assert seg["expediente_cierre"]
                    else:
                        assert seg["expediente_cierre"] is None
                else:
                    assert seg["estado"] == "CIERRE_ADMINISTRATIVO"
                    assert seg["motivo_cierre"] == motivo
                    assert seg["motivo_cierre_etiqueta"]
                    if con_expediente:
                        assert seg["expediente_cierre"]
                    else:
                        assert seg["expediente_cierre"] is None
                with pytest.raises(RuntimeError, match="cierre administrativo vigente"):
                    registrar_cierre_administrativo(
                        int(act.id),
                        motivo="OTRO",
                        numero_expediente=None,
                        fecha_expediente=None,
                    )
                db.session.rollback()
    finally:
        _limpiar(noti_ids, [])


def test_cierre_con_motivos_originales_y_sale_de_bandejas(app_ctx) -> None:
    """Cierra aunque haya Refacciones u otros motivos, y el sync no la reactiva."""
    _exigir_destino_local()
    calle = f"Zzcie{uuid4().hex[:8]}"
    noti_ids: list[int] = []
    ayer = date.today() - timedelta(days=1)
    try:
        act, noti = _notificacion(calle, vence=ayer)
        noti_ids.append(int(noti.id))
        motivos = db.session.execute(
            text("SELECT id FROM motivo ORDER BY id ASC LIMIT 2")
        ).all()
        for fila in motivos:
            db.session.execute(
                text(
                    "INSERT INTO notificacion_motivo (notificacion_id, motivo) "
                    "VALUES (:n, :m)"
                ),
                {"n": int(noti.id), "m": int(fila[0])},
            )
        db.session.commit()
        materializar_iniciador_reinspeccion_notificacion(
            notificacion_id=int(noti.id),
            actuacion_id=int(act.id),
            domicilio_origen_id=int(act.domicilio_id),
            fecha_origen=ayer,
            actor_user_id=int(db.session.query(User.id).order_by(User.id.asc()).first()[0]),
            observaciones="test",
        )
        db.session.commit()
        assert any(int(row.id) == int(act.id) for row in list_reinspeccion_notificacion_operativas(calle_q=calle))
        registrar_cierre_administrativo(
            int(act.id),
            motivo="CAMBIO_TITULARIDAD",
            numero_expediente=None,
            fecha_expediente=None,
        )
        assert not any(
            int(row.id) == int(act.id)
            for row in list_reinspeccion_notificacion_operativas(calle_q=calle)
        )
        elegibles = {int(row.notificacion_id) for row in _eligible_inspecciones_vencidas()}
        assert int(noti.id) not in elegibles
        omitido, modo = materializar_iniciador_reinspeccion_notificacion(
            notificacion_id=int(noti.id),
            actuacion_id=int(act.id),
            domicilio_origen_id=int(act.domicilio_id),
            fecha_origen=ayer,
            actor_user_id=1,
            observaciones="no debe crear",
        )
        assert omitido is None
        assert modo == "omitido"
        assert len(_operativos(noti.id)) == 0
        cerrados = IniciadorRuta.query.filter_by(notificacion_id=noti.id).all()
        assert cerrados
        assert all(row.estado_iniciador == "CERRADO" for row in cerrados)
        assert all(row.cerrado_motivo == "CIERRE_ADMINISTRATIVO" for row in cerrados)
        assert all(row.estado_iniciador != "CUMPLIDO" for row in cerrados)
    finally:
        _limpiar(noti_ids, [])


def test_editar_no_reabre_y_anular_reubica(app_ctx) -> None:
    """Editar corrige datos. Anular vuelve a la bandeja que corresponde, sin ruta."""
    _exigir_destino_local()
    noti_ids: list[int] = []
    try:
        act_plazo, noti_plazo = _notificacion(f"Zzcie{uuid4().hex[:8]}", vence=date.today() + timedelta(days=12))
        noti_ids.append(int(noti_plazo.id))
        alta = _cerrar(act_plazo, "OTRO", con_expediente=True)
        vencimiento = noti_plazo.fecha_vencimiento
        editado = actualizar_cierre_administrativo(
            int(act_plazo.id),
            motivo="CAMBIO_TITULARIDAD",
            numero_expediente=_num(),
            fecha_expediente=date(2026, 7, 1),
        )
        assert editado["cierre"]["vigente"] is True
        assert editado["cierre"]["motivo"] == "CAMBIO_TITULARIDAD"
        assert editado["cierre"]["anulado_at"] is None
        db.session.refresh(noti_plazo)
        assert noti_plazo.fecha_vencimiento == vencimiento
        anular_cierre_administrativo(int(act_plazo.id))
        assert _operativos(noti_plazo.id) == []
        assert any(
            int(row.id) == int(act_plazo.id)
            for row in filter_actuaciones_notificacion_por_plazo_slice([act_plazo], "en_plazo")
        )

        act_pv, noti_pv = _notificacion(
            f"Zzcie{uuid4().hex[:8]}", vence=date.today() + timedelta(days=2)
        )
        noti_ids.append(int(noti_pv.id))
        assert any(
            int(row.id) == int(act_pv.id)
            for row in filter_actuaciones_notificacion_por_plazo_slice([act_pv], "por_vencer")
        )
        _cerrar(act_pv, "OTRO", con_expediente=False)
        assert not any(
            int(row.id) == int(act_pv.id)
            for row in filter_actuaciones_notificacion_por_plazo_slice([act_pv], "por_vencer")
        )

        act_vencida, noti_vencida = _notificacion(
            f"Zzcie{uuid4().hex[:8]}", vence=date.today() - timedelta(days=2)
        )
        noti_ids.append(int(noti_vencida.id))
        _cerrar(act_vencida, "LOCAL_CERRADO_PERMANENTE", con_expediente=False)
        anular_cierre_administrativo(int(act_vencida.id))
        operativos = _operativos(noti_vencida.id)
        assert len(operativos) == 1
        assert operativos[0].estado_iniciador == "PENDIENTE"
        assert RutaPoolDia.query.filter_by(iniciador_ruta_id=operativos[0].id).count() == 0
        assert RutaItem.query.filter_by(iniciador_ruta_id=operativos[0].id).count() == 0
        assert any(
            int(row.id) == int(act_vencida.id)
            for row in list_reinspeccion_notificacion_operativas(calle_q=act_vencida.domicilio.calle)
        )

        act_sol, noti_sol = _notificacion(
            f"Zzcie{uuid4().hex[:8]}", vence=date.today() + timedelta(days=18)
        )
        noti_ids.append(int(noti_sol.id))
        registrar_solicitud_inspeccion(act_sol, _num(), date.today(), "2026")
        _cerrar(act_sol, "OTRO", con_expediente=False)
        anular_cierre_administrativo(int(act_sol.id))
        operativos_sol = _operativos(noti_sol.id)
        assert len(operativos_sol) == 1
        assert operativos_sol[0].estado_iniciador == "PENDIENTE"
        assert RutaItem.query.filter_by(iniciador_ruta_id=operativos_sol[0].id).count() == 0
    finally:
        _limpiar(noti_ids, [])


def test_cierre_vigente_bloquea_prorroga_solicitud_pool_y_ruta(app_ctx, actor_user_id: int) -> None:
    """No agrega prórroga ni solicitud, y no cierra si está en pool o en ruta."""
    _exigir_destino_local()
    noti_ids: list[int] = []
    ruta_ids: list[int] = []
    try:
        act, noti = _notificacion(f"Zzcie{uuid4().hex[:8]}", vence=date.today() + timedelta(days=15))
        noti_ids.append(int(noti.id))
        _cerrar(act, "OTRO", con_expediente=False)
        with pytest.raises(ValueError, match="prórroga"):
            complete_expediente_from_actuacion(
                int(act.id),
                {
                    "expediente_numero": _num(),
                    "fecha_expediente": date.today().isoformat(),
                    "source_type": "NOTIFICACION",
                    "prorroga_dias": 5,
                },
            )
        db.session.rollback()
        with pytest.raises(RuntimeError, match="cierre administrativo"):
            registrar_solicitud_inspeccion(act, _num(), date.today(), "2026")
        db.session.rollback()

        act_pool, noti_pool = _notificacion(
            f"Zzcie{uuid4().hex[:8]}", vence=date.today() - timedelta(days=1)
        )
        noti_ids.append(int(noti_pool.id))
        creado, _modo = materializar_iniciador_reinspeccion_notificacion(
            notificacion_id=int(noti_pool.id),
            actuacion_id=int(act_pool.id),
            domicilio_origen_id=int(act_pool.domicilio_id),
            fecha_origen=noti_pool.fecha_vencimiento,
            actor_user_id=actor_user_id,
            observaciones="pool",
        )
        pool = RutaPoolDia(
            fecha=date.today(),
            usuario_id=actor_user_id,
            origen_tipo="INICIADOR",
            iniciador_ruta_id=creado.id,
            domicilio_id=act_pool.domicilio_id,
            estado="EN_POOL",
        )
        db.session.add(pool)
        db.session.commit()
        with pytest.raises(RuntimeError, match="pool"):
            registrar_cierre_administrativo(
                int(act_pool.id), motivo="OTRO", numero_expediente=None, fecha_expediente=None
            )
        db.session.rollback()
        db.session.refresh(pool)
        db.session.refresh(creado)
        assert pool.deleted_at is None
        assert pool.estado == "EN_POOL"
        assert creado.estado_iniciador == "PENDIENTE"

        ruta = RutaTrabajo(
            fecha=date.today(),
            turno="TARDE",
            estado_ruta="PUBLICADA",
            numero=int(uuid4().hex[:4], 16) % 32000 + 1,
            created_by_user_id=actor_user_id,
        )
        db.session.add(ruta)
        db.session.flush()
        ruta_ids.append(int(ruta.id))
        item = RutaItem(
            ruta_trabajo_id=ruta.id,
            iniciador_ruta_id=creado.id,
            estado_ruta_item="EN_PROCESO",
            created_by_user_id=actor_user_id,
        )
        creado.estado_iniciador = "EN_EJECUCION"
        pool.deleted_at = date.today()
        db.session.add(item)
        db.session.commit()
        with pytest.raises(RuntimeError, match="ruta"):
            registrar_cierre_administrativo(
                int(act_pool.id), motivo="OTRO", numero_expediente=None, fecha_expediente=None
            )
        db.session.rollback()
        db.session.refresh(item)
        db.session.refresh(creado)
        db.session.refresh(ruta)
        assert item.deleted_at is None
        assert item.estado_ruta_item == "EN_PROCESO"
        assert creado.estado_iniciador == "EN_EJECUCION"
        assert ruta.estado_ruta == "PUBLICADA"
    finally:
        _limpiar(noti_ids, ruta_ids)


def test_expediente_equivocado_se_libera_y_no_mueve_otros_tramites(app_ctx) -> None:
    """Corregir A libera el número para B. No reetiqueta un envío de comprobación."""
    _exigir_destino_local()
    noti_ids: list[int] = []
    ajenos: list[int] = []
    try:
        act_a, noti_a = _notificacion(f"Zzcie{uuid4().hex[:8]}", vence=date.today() + timedelta(days=10))
        act_b, noti_b = _notificacion(f"Zzcie{uuid4().hex[:8]}", vence=date.today() + timedelta(days=10))
        noti_ids.extend([int(noti_a.id), int(noti_b.id)])
        numero = _num()
        registrar_cierre_administrativo(
            int(act_a.id),
            motivo="DOCUMENTACION_PRESENTADA",
            numero_expediente=numero,
            fecha_expediente=date(2026, 8, 1),
        )
        with pytest.raises(RuntimeError, match="ya existe"):
            registrar_cierre_administrativo(
                int(act_b.id),
                motivo="OTRO",
                numero_expediente=numero,
                fecha_expediente=date(2026, 8, 1),
            )
        db.session.rollback()
        desvincular_expediente_cierre(int(act_a.id))
        seguimiento = build_seguimiento_notificacion_por_actuacion_id([act_a])[int(act_a.id)]
        assert seguimiento["estado"] == "CIERRE_ADMINISTRATIVO_DOCUMENTACION"
        assert seguimiento["motivo_cierre"] == "DOCUMENTACION_PRESENTADA"
        assert seguimiento["expediente_cierre"] is None
        alta_b = registrar_cierre_administrativo(
            int(act_b.id),
            motivo="OTRO",
            numero_expediente=numero,
            fecha_expediente=date(2026, 8, 1),
        )
        assert alta_b["cierre"]["expediente_id"] is not None
        viejo = (
            Expediente.query.filter_by(notificacion_id=noti_a.id)
            .filter(Expediente.deleted_at.isnot(None))
            .one()
        )
        assert viejo.notificacion_id == noti_a.id
        assert int(viejo.id) != int(alta_b["cierre"]["expediente_id"])

        act_c, noti_c = _notificacion(
            f"Zzcie{uuid4().hex[:8]}", vence=date.today() + timedelta(days=10)
        )
        noti_ids.append(int(noti_c.id))
        ajeno = Expediente(
            numero_expediente=_num(),
            fecha_expediente=date(2026, 1, 15),
            anio="2026",
            tipo_expediente="ENVIO_ACTA",
            comprobacion_id=None,
            notificacion_id=None,
            oficio_id=None,
        )
        db.session.add(ajeno)
        db.session.commit()
        ajenos.append(int(ajeno.id))
        with pytest.raises(RuntimeError, match="ya existe"):
            registrar_cierre_administrativo(
                int(act_c.id),
                motivo="OTRO",
                numero_expediente=ajeno.numero_expediente,
                fecha_expediente=date(2026, 1, 15),
            )
        db.session.rollback()
        ajeno = db.session.get(Expediente, ajenos[0])
        ajeno.deleted_at = date.today()
        db.session.commit()
        recuperado = registrar_cierre_administrativo(
            int(act_c.id),
            motivo="OTRO",
            numero_expediente=ajeno.numero_expediente,
            fecha_expediente=date(2026, 1, 15),
        )
        db.session.refresh(ajeno)
        assert ajeno.tipo_expediente == "ENVIO_ACTA"
        assert ajeno.comprobacion_id is None
        assert ajeno.deleted_at is not None
        assert int(recuperado["cierre"]["expediente_id"]) != int(ajeno.id)
    finally:
        db.session.rollback()
        if ajenos:
            Expediente.query.filter(Expediente.id.in_(ajenos)).delete(synchronize_session=False)
            db.session.commit()
        _limpiar(noti_ids, [])


def _prorroga(act: Actuaciones, numero: str) -> dict:
    return complete_expediente_from_actuacion(
        int(act.id),
        {
            "expediente_numero": numero,
            "fecha_expediente": "2026-06-02",
            "source_type": "NOTIFICACION",
            "prorroga_dias": 3,
        },
    )


def _envio_activo(numero: str) -> Expediente:
    ex = Expediente(
        numero_expediente=numero,
        fecha_expediente=date(2026, 6, 2),
        anio="2026",
        tipo_expediente="ENVIO_ACTA",
        comprobacion_id=None,
        notificacion_id=None,
        oficio_id=None,
    )
    db.session.add(ex)
    db.session.commit()
    return ex


def test_reutilizar_numero_anio_tras_eliminar_los_tres_tipos(app_ctx, actor_user_id: int) -> None:
    """Tras eliminar o anular, el número vuelve a usarse. Un vínculo activo sigue bloqueando."""
    _exigir_destino_local()
    noti_ids: list[int] = []
    ajenos: list[int] = []
    try:
        act_a, noti_a = _notificacion(f"Zzcie{uuid4().hex[:8]}", vence=date.today() + timedelta(days=12))
        act_b, noti_b = _notificacion(f"Zzcie{uuid4().hex[:8]}", vence=date.today() + timedelta(days=12))
        noti_ids.extend([int(noti_a.id), int(noti_b.id)])

        numero_prorroga = _num()
        primera = _prorroga(act_a, numero_prorroga)
        id_prorroga = int(primera["expediente"].id)
        delete_notificacion_prorroga_expediente(int(act_a.id), id_prorroga)
        reactivada = _prorroga(act_a, numero_prorroga)
        assert int(reactivada["expediente"].id) == id_prorroga
        assert reactivada["expediente"].deleted_at is None
        delete_notificacion_prorroga_expediente(int(act_a.id), id_prorroga)
        en_otra = _prorroga(act_b, numero_prorroga)
        assert int(en_otra["expediente"].id) != id_prorroga
        assert db.session.get(Expediente, id_prorroga).deleted_at is not None
        with pytest.raises(RuntimeError, match="ya existe"):
            _prorroga(act_a, numero_prorroga)
        db.session.rollback()
        assert db.session.get(Expediente, int(en_otra["expediente"].id)).deleted_at is None
        delete_notificacion_prorroga_expediente(int(act_b.id), int(en_otra["expediente"].id))

        numero_solicitud = _num()
        sol = registrar_solicitud_inspeccion(act_a, numero_solicitud, date(2026, 6, 2), "2026")["expediente"]
        anular_solicitud_inspeccion(int(act_a.id), int(sol.id))
        sol_nueva = registrar_solicitud_inspeccion(act_a, numero_solicitud, date(2026, 6, 2), "2026")["expediente"]
        assert int(sol_nueva.id) != int(sol.id)
        assert db.session.get(Expediente, int(sol.id)).deleted_at is not None
        anular_solicitud_inspeccion(int(act_a.id), int(sol_nueva.id))
        sol_b = registrar_solicitud_inspeccion(act_b, numero_solicitud, date(2026, 6, 2), "2026")["expediente"]
        with pytest.raises(RuntimeError, match="ya existe"):
            registrar_solicitud_inspeccion(act_a, numero_solicitud, date(2026, 6, 2), "2026")
        db.session.rollback()
        assert db.session.get(Expediente, int(sol_b.id)).deleted_at is None
        assert db.session.get(Expediente, int(sol_b.id)).tipo_expediente == "SOLICITUD_INSPECCION"
        anular_solicitud_inspeccion(int(act_b.id), int(sol_b.id))
        for noti in (noti_a, noti_b):
            fila = db.session.get(Notificacion, int(noti.id))
            assert fila is not None
            fila.fecha_vencimiento = date.today() + timedelta(days=12)
        db.session.commit()

        numero_cierre = _num()
        alta = registrar_cierre_administrativo(
            int(act_a.id),
            motivo="DOCUMENTACION_PRESENTADA",
            numero_expediente=numero_cierre,
            fecha_expediente=date(2026, 6, 2),
        )
        anulado = anular_cierre_administrativo(int(act_a.id))
        assert anulado["cierre"]["vigente"] is False
        assert anulado["cierre"]["anulado_by_user_id"] == actor_user_id
        assert anulado["cierre"]["created_by_user_id"] == actor_user_id
        assert anulado["cierre"]["numero_expediente"] == numero_cierre
        assert int(anulado["cierre"]["expediente_id"]) == int(alta["cierre"]["expediente_id"])
        antecedente = db.session.get(Expediente, int(alta["cierre"]["expediente_id"]))
        assert antecedente is not None
        assert antecedente.deleted_at is not None
        assert antecedente.tipo_expediente == "CIERRE_ADMINISTRATIVO"
        assert antecedente.numero_expediente == numero_cierre
        cierre_previo = db.session.get(NotificacionCierreAdministrativo, int(alta["cierre"]["id"]))
        assert cierre_previo is not None
        assert cierre_previo.anulado_at is not None
        assert int(cierre_previo.expediente_id) == int(antecedente.id)
        assert any(
            int(row.id) == int(act_a.id)
            for row in filter_actuaciones_notificacion_por_plazo_slice([act_a], "en_plazo")
        )
        otra_vez = registrar_cierre_administrativo(
            int(act_a.id),
            motivo="OTRO",
            numero_expediente=numero_cierre,
            fecha_expediente=date(2026, 6, 2),
        )
        assert int(otra_vez["cierre"]["expediente_id"]) != int(antecedente.id)
        anular_cierre_administrativo(int(act_a.id))
        en_b = registrar_cierre_administrativo(
            int(act_b.id),
            motivo="OTRO",
            numero_expediente=numero_cierre,
            fecha_expediente=date(2026, 6, 2),
        )
        with pytest.raises(RuntimeError, match="ya existe"):
            registrar_cierre_administrativo(
                int(act_a.id),
                motivo="OTRO",
                numero_expediente=numero_cierre,
                fecha_expediente=date(2026, 6, 2),
            )
        db.session.rollback()
        assert db.session.get(Expediente, int(en_b["cierre"]["expediente_id"])).deleted_at is None
        anular_cierre_administrativo(int(act_b.id))

        numero_libre = _num()
        numero_mal = _num()
        corregido = registrar_cierre_administrativo(
            int(act_a.id),
            motivo="CAMBIO_TITULARIDAD",
            numero_expediente=numero_mal,
            fecha_expediente=date(2026, 6, 2),
        )
        actualizado = actualizar_cierre_administrativo(
            int(act_a.id),
            motivo="CAMBIO_TITULARIDAD",
            numero_expediente=numero_libre,
            fecha_expediente=date(2026, 6, 2),
        )
        assert int(actualizado["cierre"]["expediente_id"]) == int(corregido["cierre"]["expediente_id"])
        assert actualizado["cierre"]["numero_expediente"] == numero_libre
        reusado = registrar_cierre_administrativo(
            int(act_b.id),
            motivo="OTRO",
            numero_expediente=numero_mal,
            fecha_expediente=date(2026, 6, 2),
        )
        assert reusado["cierre"]["numero_expediente"] == numero_mal

        ocupado = _envio_activo(_num())
        ajenos.append(int(ocupado.id))
        with pytest.raises(RuntimeError, match="ya existe"):
            actualizar_cierre_administrativo(
                int(act_a.id),
                motivo="CAMBIO_TITULARIDAD",
                numero_expediente=ocupado.numero_expediente,
                fecha_expediente=date(2026, 6, 2),
            )
        db.session.rollback()
        firma = db.session.get(Expediente, int(ocupado.id))
        assert firma is not None
        assert firma.deleted_at is None
        assert firma.tipo_expediente == "ENVIO_ACTA"
        assert firma.comprobacion_id is None
        assert firma.oficio_id is None
        sigue = db.session.get(Expediente, int(corregido["cierre"]["expediente_id"]))
        assert sigue is not None and sigue.numero_expediente == numero_libre and sigue.deleted_at is None
    finally:
        db.session.rollback()
        if ajenos:
            Expediente.query.filter(Expediente.id.in_(ajenos)).delete(synchronize_session=False)
            db.session.commit()
        _limpiar(noti_ids, [])


def test_concurrencia_no_deja_dos_expedientes_activos_con_el_mismo_numero(app, app_ctx, actor_user_id: int) -> None:
    """Dos altas simultáneas del mismo número y año dejan una sola fila activa."""
    _exigir_destino_local()
    noti_ids: list[int] = []
    try:
        act_a, noti_a = _notificacion(f"Zzcie{uuid4().hex[:8]}", vence=date.today() + timedelta(days=12))
        act_b, noti_b = _notificacion(f"Zzcie{uuid4().hex[:8]}", vence=date.today() + timedelta(days=12))
        noti_ids.extend([int(noti_a.id), int(noti_b.id)])
        ids = (int(act_a.id), int(act_b.id))
        numero = _num()
        db.session.commit()
        errores: list[str] = []
        exitos: list[str] = []

        def _alta(act_id: int) -> None:
            try:
                with jwt_request_context(app, actor_user_id):
                    try:
                        registrar_cierre_administrativo(
                            act_id,
                            motivo="OTRO",
                            numero_expediente=numero,
                            fecha_expediente=date(2026, 6, 2),
                        )
                        exitos.append("ok")
                    except RuntimeError as exc:
                        errores.append(str(exc))
                    finally:
                        db.session.rollback()
                        db.session.remove()
            except Exception as exc:
                errores.append(f"{type(exc).__name__}: {exc}")

        primero = Thread(target=_alta, args=(ids[0],))
        segundo = Thread(target=_alta, args=(ids[1],))
        primero.start()
        segundo.start()
        primero.join()
        segundo.join()
        assert len(exitos) == 1
        assert len(errores) == 1
        assert "ya existe" in errores[0]
        activos = Expediente.query.filter(
            Expediente.numero_expediente == numero,
            Expediente.anio == "2026",
            Expediente.deleted_at.is_(None),
        ).count()
        assert activos == 1
    finally:
        db.session.rollback()
        _limpiar(noti_ids, [])


def test_permisos_y_concurrencia(app, app_ctx, actor_user_id: int) -> None:
    """Usuario y admin pueden. Inspector no. Dos cierres a la vez dejan uno solo."""
    _exigir_destino_local()
    noti_ids: list[int] = []
    user = db.session.get(User, actor_user_id)
    assert user is not None
    rol_original = user.role
    try:
        act, noti = _notificacion(f"Zzcie{uuid4().hex[:8]}", vence=date.today() + timedelta(days=9))
        noti_ids.append(int(noti.id))
        user.role = "relevador"
        db.session.commit()
        with pytest.raises(PermissionError):
            registrar_cierre_administrativo(
                int(act.id), motivo="OTRO", numero_expediente=None, fecha_expediente=None
            )
        db.session.rollback()
        token = create_access_token(identity=str(actor_user_id))
        resp = app.test_client().post(
            f"/actuaciones/{act.id}/notificacion/cierre-administrativo",
            json={"motivo": "OTRO"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 403
        user.role = "admin"
        db.session.commit()
        registrar_cierre_administrativo(
            int(act.id), motivo="OTRO", numero_expediente=None, fecha_expediente=None
        )
        anular_cierre_administrativo(int(act.id))
        user.role = rol_original
        db.session.commit()

        act2, noti2 = _notificacion(f"Zzcie{uuid4().hex[:8]}", vence=date.today() + timedelta(days=9))
        noti_ids.append(int(noti2.id))
        act2_id = int(act2.id)
        db.session.commit()
        db.session.rollback()
        errores: list[str] = []
        exitos: list[str] = []

        def _cerrar_en_paralelo() -> None:
            try:
                with jwt_request_context(app, actor_user_id):
                    try:
                        registrar_cierre_administrativo(
                            act2_id,
                            motivo="OTRO",
                            numero_expediente=None,
                            fecha_expediente=None,
                        )
                        exitos.append("ok")
                    except RuntimeError as exc:
                        errores.append(str(exc))
                    finally:
                        db.session.rollback()
                        db.session.remove()
            except Exception as exc:
                errores.append(f"{type(exc).__name__}: {exc}")

        primero = Thread(target=_cerrar_en_paralelo)
        segundo = Thread(target=_cerrar_en_paralelo)
        primero.start()
        segundo.start()
        primero.join()
        segundo.join()
        assert len(exitos) == 1
        assert len(errores) == 1
        assert "vigente" in errores[0]
        vigentes = NotificacionCierreAdministrativo.query.filter_by(
            notificacion_id=noti2.id, anulado_at=None
        ).count()
        assert vigentes == 1
    finally:
        db.session.rollback()
        user = db.session.get(User, actor_user_id)
        if user is not None and user.role != rol_original:
            user.role = rol_original
            db.session.commit()
        _limpiar(noti_ids, [])


def test_http_documentacion_sin_expediente_con_solicitud_vigente(
    app, actor_user_id: int
) -> None:
    """Admin y usuario cierran por documentación sin expediente aunque haya una solicitud vigente."""
    noti_ids: list[int] = []
    admin_id: int | None = None
    try:
        with app.app_context():
            _exigir_destino_local()
            usuario = db.session.get(User, actor_user_id)
            assert usuario is not None and usuario.role == "usuario"
        with jwt_request_context(app, actor_user_id):
            act_usuario, noti_usuario = _notificacion(
                f"Zzcie{uuid4().hex[:8]}", vence=date.today() + timedelta(days=12)
            )
            noti_ids.append(int(noti_usuario.id))
            registrar_solicitud_inspeccion(act_usuario, _num(), date.today(), "2026")
            act_admin, noti_admin = _notificacion(
                f"Zzcie{uuid4().hex[:8]}", vence=date.today() + timedelta(days=12)
            )
            noti_ids.append(int(noti_admin.id))
            registrar_solicitud_inspeccion(act_admin, _num(), date.today(), "2026")
            ids = {
                "usuario": int(act_usuario.id),
                "admin": int(act_admin.id),
                "noti_usuario": int(noti_usuario.id),
                "noti_admin": int(noti_admin.id),
            }
        with app.app_context():
            suffix = uuid4().hex[:12]
            admin = User(
                username=f"pytest_admin_{suffix}",
                email=f"pytest_admin_{suffix}@t.local",
                password_hash="x",
                role="admin",
                is_active=True,
            )
            db.session.add(admin)
            db.session.commit()
            admin_id = int(admin.id)
            token_usuario = create_access_token(identity=str(actor_user_id))
            token_admin = create_access_token(identity=str(admin_id))
            client = app.test_client()
            sin_token = client.post(
                f"/actuaciones/{ids['usuario']}/notificacion/cierre-administrativo",
                json={"motivo": "DOCUMENTACION_PRESENTADA"},
            )
            assert sin_token.status_code == 401
            assert (
                NotificacionCierreAdministrativo.query.filter_by(
                    notificacion_id=ids["noti_usuario"]
                ).count()
                == 0
            )

            def _post(act_id: int, token: str, esperado: int) -> None:
                resp = client.post(
                    f"/actuaciones/{act_id}/notificacion/cierre-administrativo",
                    json={
                        "motivo": "DOCUMENTACION_PRESENTADA",
                        "numero_expediente": None,
                        "fecha_expediente": None,
                    },
                    headers={"Authorization": f"Bearer {token}"},
                )
                assert resp.status_code == 201, resp.get_json()
                cierre = resp.get_json()["cierre"]
                assert cierre["motivo"] == "DOCUMENTACION_PRESENTADA"
                assert cierre["documentacion_presentada"] is True
                assert cierre["expediente_id"] is None
                assert cierre["created_by_user_id"] == esperado

            _post(ids["usuario"], token_usuario, actor_user_id)
            _post(ids["admin"], token_admin, admin_id)
            for nid in (ids["noti_usuario"], ids["noti_admin"]):
                vigentes = Expediente.query.filter(
                    Expediente.notificacion_id == nid,
                    Expediente.tipo_expediente == "SOLICITUD_INSPECCION",
                    Expediente.deleted_at.is_(None),
                ).count()
                assert vigentes == 1
                iniciadores = IniciadorRuta.query.filter(
                    IniciadorRuta.notificacion_id == nid,
                    IniciadorRuta.deleted_at.is_(None),
                ).all()
                assert len(iniciadores) == 1
                assert iniciadores[0].estado_iniciador == "CERRADO"
                assert iniciadores[0].cerrado_motivo == "CIERRE_ADMINISTRATIVO"
                assert (
                    Actuaciones.query.filter(
                        Actuaciones.notificacion_id == nid,
                        Actuaciones.tipo == "REINSPECCION",
                    ).count()
                    == 0
                )
    finally:
        with app.app_context():
            _limpiar(noti_ids, [])
            if admin_id is not None:
                User.query.filter(User.id == admin_id).delete(synchronize_session=False)
                db.session.commit()


def test_cierre_vigente_bloquea_gestiones_anteriores_y_al_anular_vuelven(
    app_ctx,
) -> None:
    """Prórrogas y solicitudes siguen visibles, pero no se editan ni se anulan hasta anular el cierre."""
    _exigir_destino_local()
    noti_ids: list[int] = []
    try:
        act, noti = _notificacion(f"Zzcie{uuid4().hex[:8]}", vence=date.today() + timedelta(days=20))
        noti_ids.append(int(noti.id))
        numero_prorroga = _num()
        complete_expediente_from_actuacion(
            int(act.id),
            {
                "expediente_numero": numero_prorroga,
                "fecha_expediente": date.today().isoformat(),
                "source_type": "NOTIFICACION",
                "prorroga_dias": 4,
            },
        )
        prorroga = Expediente.query.filter_by(
            notificacion_id=noti.id, tipo_expediente="PRORROGA_NOTIFICACION"
        ).one()
        solicitud = registrar_solicitud_inspeccion(act, _num(), date.today(), "2026")["expediente"]
        db.session.refresh(noti)
        vencimiento = noti.fecha_vencimiento
        dias = noti.prorroga_dias
        _cerrar(act, "DOCUMENTACION_PRESENTADA", con_expediente=False)
        db.session.refresh(noti)
        assert noti.fecha_vencimiento == vencimiento
        assert noti.prorroga_dias == dias

        listado = list_notificacion_prorroga_expedientes_for_actuacion(int(act.id))
        assert listado["plazo_notificacion"]["cierre_administrativo_vigente"] is True
        tipos = {item["tipo_expediente"] for item in listado["items"]}
        assert tipos == {"PRORROGA_NOTIFICACION", "SOLICITUD_INSPECCION"}
        assert all(item["puede_editar"] is False and item["puede_eliminar"] is False for item in listado["items"])
        assert all(
            item["motivo_bloqueo"] == "Para modificar esta gestión, primero anulá el cierre del trámite"
            for item in listado["items"]
        )
        assert listado["edicion"]["puede_editar_expediente_prorroga"] is False

        with pytest.raises(ValueError, match="primero anulá el cierre"):
            update_notificacion_prorroga_expediente(
                int(act.id),
                int(prorroga.id),
                numero_expediente=numero_prorroga,
                fecha_expediente=date.today(),
                plazo_otorgado=4,
            )
        db.session.rollback()
        with pytest.raises(ValueError, match="primero anulá el cierre"):
            delete_notificacion_prorroga_expediente(int(act.id), int(prorroga.id))
        db.session.rollback()
        with pytest.raises(ValueError, match="primero anulá el cierre"):
            actualizar_solicitud_inspeccion(
                int(act.id),
                int(solicitud.id),
                numero_expediente=_num(),
                fecha_expediente=date.today(),
            )
        db.session.rollback()
        with pytest.raises(ValueError, match="primero anulá el cierre"):
            anular_solicitud_inspeccion(int(act.id), int(solicitud.id))
        db.session.rollback()

        prorroga = db.session.get(Expediente, int(prorroga.id))
        solicitud = db.session.get(Expediente, int(solicitud.id))
        assert prorroga is not None and prorroga.deleted_at is None
        assert solicitud is not None and solicitud.deleted_at is None
        assert prorroga.prorroga_dias_otorgados == 4

        anular_cierre_administrativo(int(act.id))
        noti = db.session.get(Notificacion, int(noti.id))
        solicitud = db.session.get(Expediente, int(solicitud.id))
        assert noti is not None and noti.fecha_vencimiento == vencimiento
        assert noti.prorroga_dias == dias
        assert solicitud is not None and solicitud.deleted_at is None
        iniciador_ids = [
            int(row.id)
            for row in IniciadorRuta.query.filter_by(notificacion_id=noti.id).all()
        ]
        assert RutaItem.query.filter(RutaItem.iniciador_ruta_id.in_(iniciador_ids or [0])).count() == 0

        despues = list_notificacion_prorroga_expedientes_for_actuacion(int(act.id))
        assert despues["plazo_notificacion"]["cierre_administrativo_vigente"] is False
        por_tipo = {item["tipo_expediente"]: item for item in despues["items"]}
        assert por_tipo["PRORROGA_NOTIFICACION"]["puede_editar"] is False
        assert "solicitud de inspección" in (por_tipo["PRORROGA_NOTIFICACION"]["motivo_bloqueo"] or "")
        assert por_tipo["SOLICITUD_INSPECCION"]["puede_editar"] is True
        assert por_tipo["SOLICITUD_INSPECCION"]["puede_eliminar"] is True

        anular_solicitud_inspeccion(int(act.id), int(solicitud.id))
        recuperada = list_notificacion_prorroga_expedientes_for_actuacion(int(act.id))
        prorroga_item = next(
            item for item in recuperada["items"] if item["tipo_expediente"] == "PRORROGA_NOTIFICACION"
        )
        assert prorroga_item["puede_editar"] is True
        assert prorroga_item["puede_eliminar"] is True
        assert not any(item["tipo_expediente"] == "SOLICITUD_INSPECCION" for item in recuperada["items"])
    finally:
        db.session.rollback()
        _limpiar(noti_ids, [])


def test_visita_realizada_y_local_inexistente_no_se_pisan(app_ctx, actor_user_id: int) -> None:
    """Una reinspección hecha o un local inexistente de campo no se convierten en cierre."""
    _exigir_destino_local()
    noti_ids: list[int] = []
    try:
        act, noti = _notificacion(f"Zzcie{uuid4().hex[:8]}", vence=date.today() - timedelta(days=3))
        noti_ids.append(int(noti.id))
        ini = IniciadorRuta(
            tipo_iniciador="REINSPECCION_NOTIFICACION",
            estado_iniciador="CUMPLIDO",
            fecha_origen=date.today(),
            anio=2026,
            mes=12,
            domicilio_id=act.domicilio_id,
            notificacion_id=noti.id,
            actuacion_id=act.id,
            created_by_user_id=actor_user_id,
        )
        db.session.add(ini)
        db.session.commit()
        with pytest.raises(RuntimeError, match="reinspección realizada"):
            registrar_cierre_administrativo(
                int(act.id), motivo="OTRO", numero_expediente=None, fecha_expediente=None
            )
        db.session.rollback()
        db.session.refresh(ini)
        assert ini.estado_iniciador == "CUMPLIDO"

        ini.estado_iniciador = "CERRADO_NO_EXISTE_LOCAL"
        ini.cerrado_motivo = "NO_EXISTE_LOCAL"
        db.session.commit()
        with pytest.raises(RuntimeError, match="local no existe"):
            registrar_cierre_administrativo(
                int(act.id), motivo="LOCAL_CERRADO_PERMANENTE", numero_expediente=None, fecha_expediente=None
            )
        db.session.rollback()
        db.session.refresh(ini)
        assert ini.estado_iniciador == "CERRADO_NO_EXISTE_LOCAL"
    finally:
        _limpiar(noti_ids, [])


def test_http_historial_bloquea_gestiones_anteriores_y_editar_cierre_no_reabre(
    app, actor_user_id: int
) -> None:
    """El historial lista las gestiones, la API las rechaza con cierre vigente y al anular vuelven las reglas."""
    noti_ids: list[int] = []
    try:
        with app.app_context():
            _exigir_destino_local()
        with jwt_request_context(app, actor_user_id):
            act, noti = _notificacion(
                f"Zzcie{uuid4().hex[:8]}", vence=date.today() + timedelta(days=20)
            )
            noti_ids.append(int(noti.id))
            numero_prorroga = _num()
            complete_expediente_from_actuacion(
                int(act.id),
                {
                    "expediente_numero": numero_prorroga,
                    "fecha_expediente": date.today().isoformat(),
                    "source_type": "NOTIFICACION",
                    "prorroga_dias": 4,
                },
            )
            prorroga = Expediente.query.filter_by(
                notificacion_id=noti.id, tipo_expediente="PRORROGA_NOTIFICACION"
            ).one()
            solicitud = registrar_solicitud_inspeccion(
                act, _num(), date.today(), "2026"
            )["expediente"]
            cierre = registrar_cierre_administrativo(
                int(act.id),
                motivo="DOCUMENTACION_PRESENTADA",
                numero_expediente=_num(),
                fecha_expediente=date(2026, 6, 2),
            )["cierre"]
            ids = {
                "act": int(act.id),
                "prorroga": int(prorroga.id),
                "solicitud": int(solicitud.id),
                "cierre": int(cierre["id"]),
                "numero_cierre": cierre["numero_expediente"],
                "numero_prorroga": numero_prorroga,
            }

        with app.app_context():
            token = create_access_token(identity=str(actor_user_id))
            headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
            client = app.test_client()
            listado = client.get(
                f"/actuaciones/{ids['act']}/notificacion/expedientes-prorroga",
                headers=headers,
            )
            assert listado.status_code == 200, listado.get_json()
            cuerpo = listado.get_json()
            assert cuerpo["plazo_notificacion"]["cierre_administrativo_vigente"] is True
            assert cuerpo["edicion"]["cierre_administrativo_vigente"] is True
            assert cuerpo["edicion"]["puede_editar_expediente_prorroga"] is False
            assert {item["tipo_expediente"] for item in cuerpo["items"]} == {
                "PRORROGA_NOTIFICACION",
                "SOLICITUD_INSPECCION",
            }
            assert all(item["puede_editar"] is False and item["puede_eliminar"] is False for item in cuerpo["items"])
            assert all(
                item["motivo_bloqueo"] == "Para modificar esta gestión, primero anulá el cierre del trámite"
                for item in cuerpo["items"]
            )

            patch_prorroga = client.patch(
                f"/actuaciones/{ids['act']}/notificacion/expedientes-prorroga/{ids['prorroga']}",
                json={
                    "numero_expediente": ids["numero_prorroga"],
                    "fecha_expediente": date.today().isoformat(),
                    "plazo_otorgado": 4,
                },
                headers=headers,
            )
            assert patch_prorroga.status_code == 400
            assert "primero anulá el cierre" in (patch_prorroga.get_json() or {}).get("detail", "")

            delete_prorroga = client.delete(
                f"/actuaciones/{ids['act']}/notificacion/expedientes-prorroga/{ids['prorroga']}",
                headers=headers,
            )
            assert delete_prorroga.status_code == 400
            assert "primero anulá el cierre" in (delete_prorroga.get_json() or {}).get("detail", "")

            patch_solicitud = client.patch(
                f"/actuaciones/{ids['act']}/notificacion/solicitudes-inspeccion/{ids['solicitud']}",
                json={
                    "numero_expediente": _num(),
                    "fecha_expediente": date.today().isoformat(),
                },
                headers=headers,
            )
            assert patch_solicitud.status_code == 400
            assert "primero anulá el cierre" in (patch_solicitud.get_json() or {}).get("detail", "")

            anular_solicitud = client.delete(
                f"/actuaciones/{ids['act']}/notificacion/solicitudes-inspeccion/{ids['solicitud']}",
                headers=headers,
            )
            assert anular_solicitud.status_code == 400
            assert "primero anulá el cierre" in (anular_solicitud.get_json() or {}).get("detail", "")

            consulta = client.get(
                f"/actuaciones/{ids['act']}/notificacion/cierre-administrativo",
                headers=headers,
            )
            assert consulta.status_code == 200
            cierre_consulta = consulta.get_json()["cierre"]
            assert cierre_consulta["vigente"] is True
            assert cierre_consulta["numero_expediente"] == ids["numero_cierre"]
            assert cierre_consulta["puede_editar"] is True

            edicion = client.patch(
                f"/actuaciones/{ids['act']}/notificacion/cierre-administrativo",
                json={
                    "motivo": "CAMBIO_TITULARIDAD",
                    "numero_expediente": ids["numero_cierre"],
                    "fecha_expediente": "2026-06-02",
                },
                headers=headers,
            )
            assert edicion.status_code == 200, edicion.get_json()
            cierre_editado = edicion.get_json()["cierre"]
            assert cierre_editado["vigente"] is True
            assert cierre_editado["motivo"] == "CAMBIO_TITULARIDAD"
            assert cierre_editado["anulado_at"] is None
            iniciadores = IniciadorRuta.query.filter_by(notificacion_id=noti_ids[0]).all()
            assert all(ini.estado_iniciador == "CERRADO" for ini in iniciadores)

            anular = client.post(
                f"/actuaciones/{ids['act']}/notificacion/cierre-administrativo/anular",
                headers=headers,
            )
            assert anular.status_code == 200, anular.get_json()
            assert anular.get_json()["cierre"]["vigente"] is False

            despues = client.get(
                f"/actuaciones/{ids['act']}/notificacion/expedientes-prorroga",
                headers=headers,
            )
            assert despues.status_code == 200
            recuperado = despues.get_json()
            assert recuperado["plazo_notificacion"]["cierre_administrativo_vigente"] is False
            por_tipo = {item["tipo_expediente"]: item for item in recuperado["items"]}
            assert por_tipo["PRORROGA_NOTIFICACION"]["puede_editar"] is False
            assert "solicitud de inspección" in (por_tipo["PRORROGA_NOTIFICACION"]["motivo_bloqueo"] or "")
            assert por_tipo["SOLICITUD_INSPECCION"]["puede_editar"] is True
            assert por_tipo["SOLICITUD_INSPECCION"]["puede_eliminar"] is True
    finally:
        with app.app_context():
            _limpiar(noti_ids, [])
