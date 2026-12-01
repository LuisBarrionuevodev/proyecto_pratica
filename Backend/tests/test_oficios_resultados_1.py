"""V1.1-OFICIOS-RESULTADOS.1 — resultados principales de ratificación."""

from __future__ import annotations

from datetime import date
from uuid import uuid4

from app.database import db
from app.domains.actuaciones.schemas.completar_trabajo_cierre_completo_in import (
    CompletarTrabajoCierreCompletoIn,
)
from app.domains.actuaciones.schemas.corregir_cierre_oficio_in import CorregirCierreOficioIn
from app.domains.actuaciones.services.completar_trabajo_cierre_service import (
    cerrar_completar_trabajo_por_ruta_item,
)
from app.domains.actuaciones.services.corregir_cierre_oficio_service import corregir_cierre_oficio
from app.domains.indicadores.services.indicadores_ejecutivo_service import (
    build_indicadores_ejecutivo,
)
from app.domains.rutas_trabajo.services.iniciadores_pendientes_service import (
    planificable_iniciadores_base_query,
)
from app.models import Actuaciones, IniciadorRuta, RutaItem
from tests.test_completar_trabajo_stab4 import (
    _ensure_catalog_contraproducencia,
    _ensure_tipo_actuacion,
    _mk_reinspeccion_oficio_item,
)


def test_schema_acepta_resultados_nuevos(app) -> None:
    with app.app_context():
        a = CompletarTrabajoCierreCompletoIn(
            resultado_cumplimiento_oficio="NO_TRAMITES_RETIRO"
        )
        b = CompletarTrabajoCierreCompletoIn(
            resultado_cumplimiento_oficio="NO_LEVANTAMIENTO_CLAUSURA"
        )
        c = CompletarTrabajoCierreCompletoIn(
            resultado_cumplimiento_oficio="NO_MERCADERIA_AUSENTE"
        )
    assert a.resultado_cumplimiento_oficio == "NO_TRAMITES_RETIRO"
    assert b.resultado_cumplimiento_oficio == "NO_LEVANTAMIENTO_CLAUSURA"
    assert c.resultado_cumplimiento_oficio == "NO_MERCADERIA_AUSENTE"


def test_tramites_realizado_y_reencola(app_ctx) -> None:
    _ensure_tipo_actuacion("RATIFICACION DE DECOMISO")
    suf = uuid4().hex[:8]
    item, act, ini, u = _mk_reinspeccion_oficio_item(suf)
    payload = CompletarTrabajoCierreCompletoIn.model_validate(
        {
            "tipo_actuacion": "RATIFICACION DE DECOMISO",
            "resultado_cumplimiento_oficio": "NO_TRAMITES_RETIRO",
        }
    )
    cerrar_completar_trabajo_por_ruta_item(
        ruta_item_id=item.id,
        payload=payload,
        ejecutado_por_user_id=u.id,
    )
    db.session.expunge_all()
    ini_db = IniciadorRuta.query.get(ini.id)
    act_db = Actuaciones.query.get(act.id)
    item_db = RutaItem.query.get(item.id)
    assert item_db is not None and item_db.estado_ejecucion == "REALIZADO"
    assert item_db.motivo_no_realizado is None
    assert act_db is not None and act_db.resultado_cumplimiento_oficio == "NO_TRAMITES_RETIRO"
    assert ini_db is not None and ini_db.estado_iniciador == "PENDIENTE"
    assert ini_db.tipo_iniciador == "RATIFICACION_DECOMISO_OFICIO"
    assert int(ini_db.prioridad or 0) >= 5


def test_levantamiento_cierra_sin_reencolar(app_ctx) -> None:
    _ensure_tipo_actuacion("RATIFICACION DE CLAUSURA")
    suf = uuid4().hex[:8]
    item, act, ini, u = _mk_reinspeccion_oficio_item(suf)
    payload = CompletarTrabajoCierreCompletoIn.model_validate(
        {
            "tipo_actuacion": "RATIFICACION DE CLAUSURA",
            "resultado_cumplimiento_oficio": "NO_LEVANTAMIENTO_CLAUSURA",
        }
    )
    cerrar_completar_trabajo_por_ruta_item(
        ruta_item_id=item.id,
        payload=payload,
        ejecutado_por_user_id=u.id,
    )
    db.session.expunge_all()
    ini_db = IniciadorRuta.query.get(ini.id)
    item_db = RutaItem.query.get(item.id)
    assert item_db is not None and item_db.estado_ejecucion == "REALIZADO"
    assert ini_db is not None and ini_db.estado_iniciador == "CUMPLIDO"


def test_mercaderia_ausente_cierra_sin_reencolar(app_ctx) -> None:
    _ensure_tipo_actuacion("RATIFICACION DE DECOMISO")
    suf = uuid4().hex[:8]
    item, _act, ini, u = _mk_reinspeccion_oficio_item(suf)
    payload = CompletarTrabajoCierreCompletoIn.model_validate(
        {
            "tipo_actuacion": "RATIFICACION DE DECOMISO",
            "resultado_cumplimiento_oficio": "NO_MERCADERIA_AUSENTE",
        }
    )
    cerrar_completar_trabajo_por_ruta_item(
        ruta_item_id=item.id,
        payload=payload,
        ejecutado_por_user_id=u.id,
    )
    db.session.expunge_all()
    ini_db = IniciadorRuta.query.get(ini.id)
    item_db = RutaItem.query.get(item.id)
    assert item_db is not None and item_db.estado_ejecucion == "REALIZADO"
    assert ini_db is not None and ini_db.estado_iniciador == "CUMPLIDO"


def test_local_cerrado_sigue_no_realizado_y_reencola(app_ctx) -> None:
    _ensure_tipo_actuacion("RATIFICACION DE CLAUSURA")
    _ensure_catalog_contraproducencia(app_ctx, "LOCAL CERRADO")
    suf = uuid4().hex[:8]
    item, act, ini, u = _mk_reinspeccion_oficio_item(suf)
    payload = CompletarTrabajoCierreCompletoIn.model_validate(
        {
            "tipo_actuacion": "RATIFICACION DE CLAUSURA",
            "contraproducencia": "LOCAL CERRADO",
        }
    )
    cerrar_completar_trabajo_por_ruta_item(
        ruta_item_id=item.id,
        payload=payload,
        ejecutado_por_user_id=u.id,
    )
    db.session.expunge_all()
    ini_db = IniciadorRuta.query.get(ini.id)
    act_db = Actuaciones.query.get(act.id)
    item_db = RutaItem.query.get(item.id)
    assert item_db is not None and item_db.estado_ejecucion == "NO_REALIZADO"
    assert act_db is not None and act_db.contraproducencia == "LOCAL CERRADO"
    assert ini_db is not None and ini_db.estado_iniciador == "PENDIENTE"


def test_tramites_rechazado_en_clausura(app_ctx) -> None:
    _ensure_tipo_actuacion("RATIFICACION DE CLAUSURA")
    suf = uuid4().hex[:8]
    item, _act, _ini, u = _mk_reinspeccion_oficio_item(suf)
    payload = CompletarTrabajoCierreCompletoIn.model_validate(
        {
            "tipo_actuacion": "RATIFICACION DE CLAUSURA",
            "resultado_cumplimiento_oficio": "NO_TRAMITES_RETIRO",
        }
    )
    try:
        cerrar_completar_trabajo_por_ruta_item(
            ruta_item_id=item.id,
            payload=payload,
            ejecutado_por_user_id=u.id,
        )
        raise AssertionError("debía rechazar trámites en clausura")
    except ValueError as exc:
        assert "decomiso" in str(exc).lower()


def test_tramites_queda_en_pendientes_planificables(app_ctx) -> None:
    _ensure_tipo_actuacion("RATIFICACION DE DECOMISO")
    suf = uuid4().hex[:8]
    item, _act, ini, u = _mk_reinspeccion_oficio_item(suf)
    payload = CompletarTrabajoCierreCompletoIn.model_validate(
        {
            "tipo_actuacion": "RATIFICACION DE DECOMISO",
            "resultado_cumplimiento_oficio": "NO_TRAMITES_RETIRO",
        }
    )
    cerrar_completar_trabajo_por_ruta_item(
        ruta_item_id=item.id,
        payload=payload,
        ejecutado_por_user_id=u.id,
    )
    db.session.expunge_all()
    planif_ids = {row.id for row in planificable_iniciadores_base_query().all()}
    assert ini.id in planif_ids


def test_corregir_cumple_a_tramites_reencola(app_ctx) -> None:
    _ensure_tipo_actuacion("RATIFICACION DE DECOMISO")
    suf = uuid4().hex[:8]
    item, act, ini, u = _mk_reinspeccion_oficio_item(suf)
    cerrar_completar_trabajo_por_ruta_item(
        ruta_item_id=item.id,
        payload=CompletarTrabajoCierreCompletoIn.model_validate(
            {
                "tipo_actuacion": "RATIFICACION DE DECOMISO",
                "resultado_cumplimiento_oficio": "CUMPLE",
            }
        ),
        ejecutado_por_user_id=u.id,
    )
    db.session.expunge_all()
    act_id = act.id
    ini_id = ini.id
    corregir_cierre_oficio(
        act_id,
        CorregirCierreOficioIn.model_validate(
            {
                "tipo_actuacion": "RATIFICACION DE DECOMISO",
                "resultado_cumplimiento_oficio": "NO_TRAMITES_RETIRO",
            }
        ),
    )
    db.session.expunge_all()
    ini_db = IniciadorRuta.query.get(ini_id)
    act_db = Actuaciones.query.get(act_id)
    item_db = RutaItem.query.get(item.id)
    assert act_db is not None and act_db.resultado_cumplimiento_oficio == "NO_TRAMITES_RETIRO"
    assert item_db is not None and item_db.estado_ejecucion == "REALIZADO"
    assert ini_db is not None and ini_db.estado_iniciador == "PENDIENTE"
    planif_ids = {row.id for row in planificable_iniciadores_base_query().all()}
    assert ini_id in planif_ids


def test_tramites_realizado_no_suma_ratificacion_kpi(app_ctx) -> None:
    _ensure_tipo_actuacion("RATIFICACION DE DECOMISO")
    suf = uuid4().hex[:8]
    item, _act, _ini, u = _mk_reinspeccion_oficio_item(suf)
    fecha = date(2026, 6, 10)
    antes = build_indicadores_ejecutivo(fecha, fecha)
    cerrar_completar_trabajo_por_ruta_item(
        ruta_item_id=item.id,
        payload=CompletarTrabajoCierreCompletoIn.model_validate(
            {
                "tipo_actuacion": "RATIFICACION DE DECOMISO",
                "resultado_cumplimiento_oficio": "NO_TRAMITES_RETIRO",
            }
        ),
        ejecutado_por_user_id=u.id,
    )
    db.session.flush()
    out = build_indicadores_ejecutivo(fecha, fecha)
    assert out.kpis.actuaciones_realizadas == antes.kpis.actuaciones_realizadas + 1
    assert out.kpis.ratificaciones_decomiso_realizadas == antes.kpis.ratificaciones_decomiso_realizadas
    assert out.kpis.reinspecciones_oficio_realizadas == antes.kpis.reinspecciones_oficio_realizadas + 1
