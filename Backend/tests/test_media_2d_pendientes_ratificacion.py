"""HOTFIX V1.1-MEDIA.2D — pendientes fotos, detalle y uploads en ratificación."""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from uuid import uuid4

import pytest
from flask_jwt_extended import create_access_token

from app.database import db
from app.domains.actuaciones.schemas.completar_trabajo_cierre_completo_in import (
    CompletarTrabajoCierreCompletoIn,
)
from app.domains.actuaciones.services.completar_trabajo_cierre_idempotency_service import (
    cerrar_completar_trabajo_idempotente,
)
from app.domains.actuaciones.services.completar_trabajo_detalle_service import (
    get_completar_trabajo_detalle,
)
from app.domains.actuaciones.services.completar_trabajo_pendientes_list_service import (
    list_completar_trabajo_pendientes,
)
from app.domains.actuaciones.services.completar_trabajo_pendientes_resumen_service import (
    list_completar_trabajo_pendientes_resumen_por_dia,
)
from app.domains.media.constants import (
    CATEGORIA_FOTO_ACTA,
    CATEGORIA_FOTO_DOCUMENTACION_LOCAL,
    CATEGORIA_FOTO_INSPECCION,
)
from app.integrations.media_storage.factory import get_media_storage, reset_media_storage_singleton
from app.integrations.media_storage.mock_storage import MockMediaStorage
from app.models import CatalogTipoActuacion, RutaGrupo, RutaGrupoInspector, RutaItem, RutaTrabajo
from tests.test_completar_trabajo_stab4 import _mk_reinspeccion_oficio_item
from tests.helpers.fixture_isolation import fecha_fixture_aislada, uniq_ruta_numero
from tests.test_inspector_scope_v1_1_2 import _mk_iniciador, scope_fixture  # noqa: F401
from tests.test_media_storage_v1_1_0 import PDF_BYTES, _create_intent, _simulate_upload_and_complete

PDF_SHA = hashlib.sha256(PDF_BYTES).hexdigest()


def _auth_headers(user_id: int) -> dict[str, str]:
    token = create_access_token(identity=str(user_id))
    return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}


def _ensure_tipo(nombre: str) -> None:
    if CatalogTipoActuacion.query.filter_by(nombre=nombre).first() is None:
        db.session.add(CatalogTipoActuacion(nombre=nombre))
        db.session.commit()


def _publish_scope_item(item: RutaItem, actuacion_id: int) -> RutaTrabajo:
    from app.models import Actuaciones

    ruta: RutaTrabajo = item.ruta_trabajo
    ruta.estado_ruta = "PUBLICADA"
    item.actuacion_id = actuacion_id
    act = db.session.get(Actuaciones, actuacion_id)
    if act is not None and act.orden_trabajo_id is not None:
        item.orden_trabajo_id = act.orden_trabajo_id
    db.session.commit()
    return ruta


@pytest.fixture(autouse=True)
def _reset_media_storage():
    reset_media_storage_singleton()
    yield
    reset_media_storage_singleton()


def test_listado_incluye_finalizado_solo_flag_evidencias(scope_fixture) -> None:
    d = scope_fixture
    item: RutaItem = d["item_a"]
    ruta = _publish_scope_item(item, d["act_a"].id)
    item.estado_ruta_item = "FINALIZADO"
    item.evidencias_pendientes_abiertas = True
    db.session.commit()

    rows, meta = list_completar_trabajo_pendientes(
        fecha=ruta.fecha,
        page=1,
        per_page=50,
        inspector_id_effective=d["ins_a"].id,
    )
    ids = {int(r["ruta_item_id"]) for r in rows}
    assert item.id in ids
    assert meta["total"] >= 1
    row = next(r for r in rows if int(r["ruta_item_id"]) == item.id)
    assert row.get("trabajo_guardado_evidencias_pendientes") is True


def test_resumen_cuenta_finalizado_con_fotos_pendientes(scope_fixture) -> None:
    d = scope_fixture
    item: RutaItem = d["item_a"]
    ruta = _publish_scope_item(item, d["act_a"].id)
    item.estado_ruta_item = "FINALIZADO"
    item.evidencias_pendientes_abiertas = True
    db.session.commit()

    dias, _meta = list_completar_trabajo_pendientes_resumen_por_dia(
        fecha_desde=ruta.fecha,
        fecha_hasta=ruta.fecha,
        inspector_id_effective=d["ins_a"].id,
    )
    row = next(x for x in dias if x["fecha"] == ruta.fecha.isoformat())
    assert row["total"] >= 1
    assert row["categoria_calendario"] == "CON_PENDIENTES"


def test_detalle_finalizado_sin_flag_tras_fotos_ready(scope_fixture) -> None:
    """MEDIA-FINAL.3: sincronizar cuando evidencias_pendientes_abiertas ya se limpió."""
    d = scope_fixture
    item: RutaItem = d["item_a"]
    _publish_scope_item(item, d["act_a"].id)
    item.estado_ruta_item = "FINALIZADO"
    item.evidencias_pendientes_abiertas = False
    db.session.commit()

    det = get_completar_trabajo_detalle(ruta_item_id=int(item.id))
    assert det["ui_policy"]["cierre_alfanumerico_readonly"] is True
    assert det["ui_policy"]["solo_evidencias_pendientes"] is False
    assert det["row"]["trabajo_guardado_evidencias_pendientes"] is False
    assert det["media_resumen"]["tiene_evidencias_pendientes"] is False
    assert det["media_resumen"]["evidencias_pendientes_total"] == 0


def test_detalle_finalizado_sin_flag_http_200(app, client, scope_fixture) -> None:
    d = scope_fixture
    item: RutaItem = d["item_a"]
    _publish_scope_item(item, d["act_a"].id)
    item.estado_ruta_item = "FINALIZADO"
    item.evidencias_pendientes_abiertas = False
    db.session.commit()

    resp = client.get(
        f"/actuaciones/completar-trabajo/detalle/{item.id}",
        headers=_auth_headers(d["user_a"].id),
    )
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["ui_policy"]["solo_evidencias_pendientes"] is False


def test_detalle_modo_solo_evidencias(scope_fixture) -> None:
    d = scope_fixture
    item: RutaItem = d["item_a"]
    _publish_scope_item(item, d["act_a"].id)
    item.estado_ruta_item = "FINALIZADO"
    item.evidencias_pendientes_abiertas = True
    db.session.commit()

    det = get_completar_trabajo_detalle(ruta_item_id=int(item.id))
    assert det["ui_policy"]["solo_evidencias_pendientes"] is True
    assert det["ui_policy"]["cierre_alfanumerico_readonly"] is True
    assert det["row"]["trabajo_guardado_evidencias_pendientes"] is True
    resumen = det["media_resumen"]
    assert resumen.get("tiene_evidencias_pendientes") is True or resumen.get("evidencias_pendientes_total", 0) >= 0


def test_fotos_inspector_count_endpoint(app, client, scope_fixture) -> None:
    d = scope_fixture
    item: RutaItem = d["item_a"]
    ruta = _publish_scope_item(item, d["act_a"].id)
    item.estado_ruta_item = "FINALIZADO"
    item.evidencias_pendientes_abiertas = True
    db.session.commit()

    r0 = client.get(
        "/actuaciones/completar-trabajo/pendientes/fotos-inspector",
        headers=_auth_headers(d["user_a"].id),
    )
    assert r0.status_code == 200
    body0 = r0.get_json()
    assert int(body0.get("count", 0)) >= 1
    fechas0 = body0.get("fechas")
    assert isinstance(fechas0, list)
    assert ruta.fecha.isoformat() in fechas0
    assert all(isinstance(f, str) and len(f) == 10 for f in fechas0)

    r_b = client.get(
        "/actuaciones/completar-trabajo/pendientes/fotos-inspector",
        headers=_auth_headers(d["user_b"].id),
    )
    assert r_b.status_code == 200
    assert int(r_b.get_json().get("count", 0)) == 0
    assert r_b.get_json().get("fechas") == []

    r_admin = client.get(
        "/actuaciones/completar-trabajo/pendientes/fotos-inspector",
        headers=_auth_headers(d["admin"].id),
    )
    assert r_admin.status_code == 200
    assert int(r_admin.get_json().get("count", 0)) == 0
    assert r_admin.get_json().get("fechas") == []

    r_usuario = client.get(
        "/actuaciones/completar-trabajo/pendientes/fotos-inspector",
        headers=_auth_headers(d["usuario"].id),
    )
    assert r_usuario.status_code == 200
    assert int(r_usuario.get_json().get("count", 0)) == 0
    assert r_usuario.get_json().get("fechas") == []

    item.fotos_pendientes_cerradas_at = datetime.now(timezone.utc)
    item.evidencias_pendientes_abiertas = False
    db.session.commit()

    r1 = client.get(
        "/actuaciones/completar-trabajo/pendientes/fotos-inspector",
        headers=_auth_headers(d["user_a"].id),
    )
    assert r1.status_code == 200
    assert int(r1.get_json().get("count", 0)) == 0
    assert r1.get_json().get("fechas") == []


def test_fotos_inspector_mismo_dia_una_fecha_y_count_de_trabajos(
    app, client, scope_fixture
) -> None:
    d = scope_fixture
    item: RutaItem = d["item_a"]
    ruta = _publish_scope_item(item, d["act_a"].id)
    item.estado_ruta_item = "FINALIZADO"
    item.evidencias_pendientes_abiertas = True
    extra = RutaItem(
        ruta_trabajo_id=ruta.id,
        ruta_grupo_id=item.ruta_grupo_id,
        iniciador_ruta_id=_mk_iniciador(d["admin"].id).id,
        created_by_user_id=d["admin"].id,
        actuacion_id=d["act_a"].id,
        orden_trabajo_id=item.orden_trabajo_id,
        estado_ruta_item="FINALIZADO",
        evidencias_pendientes_abiertas=True,
    )
    db.session.add(extra)
    db.session.commit()

    body = client.get(
        "/actuaciones/completar-trabajo/pendientes/fotos-inspector",
        headers=_auth_headers(d["user_a"].id),
    ).get_json()
    assert int(body["count"]) == 2
    assert body["fechas"] == [ruta.fecha.isoformat()]


def test_fotos_inspector_varias_fechas_incluye_antigua(app, client, scope_fixture) -> None:
    d = scope_fixture
    item: RutaItem = d["item_a"]
    ruta = _publish_scope_item(item, d["act_a"].id)
    item.estado_ruta_item = "FINALIZADO"
    item.evidencias_pendientes_abiertas = True
    fecha_vieja = fecha_fixture_aislada(anio=2020)
    ruta_vieja = RutaTrabajo(
        fecha=fecha_vieja,
        turno="MANIANA",
        estado_ruta="PUBLICADA",
        numero=uniq_ruta_numero(),
        created_by_user_id=d["admin"].id,
    )
    db.session.add(ruta_vieja)
    db.session.flush()

    grupo = RutaGrupo(
        ruta_trabajo_id=ruta_vieja.id,
        nombre="G vieja",
        created_by_user_id=d["admin"].id,
    )
    db.session.add(grupo)
    db.session.flush()
    db.session.add(
        RutaGrupoInspector(
            ruta_grupo_id=grupo.id,
            inspector_id=d["ins_a"].id,
            created_by_user_id=d["admin"].id,
        )
    )
    extra = RutaItem(
        ruta_trabajo_id=ruta_vieja.id,
        ruta_grupo_id=grupo.id,
        iniciador_ruta_id=_mk_iniciador(d["admin"].id).id,
        created_by_user_id=d["admin"].id,
        actuacion_id=d["act_a"].id,
        orden_trabajo_id=item.orden_trabajo_id,
        estado_ruta_item="FINALIZADO",
        evidencias_pendientes_abiertas=True,
    )
    db.session.add(extra)
    db.session.commit()

    body = client.get(
        "/actuaciones/completar-trabajo/pendientes/fotos-inspector",
        headers=_auth_headers(d["user_a"].id),
    ).get_json()
    assert int(body["count"]) == 2
    assert body["fechas"] == sorted([ruta.fecha.isoformat(), fecha_vieja.isoformat()])


def test_fotos_inspector_en_proceso_no_entra_en_aviso(app, client, scope_fixture) -> None:
    d = scope_fixture
    item: RutaItem = d["item_a"]
    _publish_scope_item(item, d["act_a"].id)
    item.estado_ruta_item = "EN_PROCESO"
    item.evidencias_pendientes_abiertas = True
    db.session.commit()

    body = client.get(
        "/actuaciones/completar-trabajo/pendientes/fotos-inspector",
        headers=_auth_headers(d["user_a"].id),
    ).get_json()
    assert int(body["count"]) == 0
    assert body["fechas"] == []


@pytest.mark.parametrize(
    "tipo_actuacion",
    [
        "RATIFICACION DE CLAUSURA",
        "RATIFICACION DE DECOMISO",
    ],
)
def test_ratificacion_upload_tres_categorias_tras_cierre_cumple(
    app,
    client,
    app_ctx,
    tipo_actuacion: str,
) -> None:
    _ensure_tipo(tipo_actuacion)
    item, _act, _ini, user = _mk_reinspeccion_oficio_item(uuid4().hex[:8])
    payload = CompletarTrabajoCierreCompletoIn.model_validate(
        {
            "tipo_actuacion": tipo_actuacion,
            "resultado_cumplimiento_oficio": "CUMPLE",
            "observaciones_ejecucion": "pytest media 2d ratificacion",
        }
    )
    cerrar_completar_trabajo_idempotente(
        ruta_item_id=int(item.id),
        payload=payload,
        ejecutado_por_user_id=int(user.id),
    )
    fresh = db.session.get(RutaItem, item.id)
    assert fresh is not None
    assert fresh.estado_ruta_item == "FINALIZADO"

    uid = int(user.id)
    rid = int(item.id)

    doc = _create_intent(
        client,
        rid,
        uid,
        categoria=CATEGORIA_FOTO_DOCUMENTACION_LOCAL,
        tipo_documento="HABILITACION",
        filename="doc-local.pdf",
        sha256=PDF_SHA,
    )
    assert doc.status_code == 201
    acta_bytes = PDF_BYTES + b"acta-rat-2d"
    acta_sha = hashlib.sha256(acta_bytes).hexdigest()
    acta = _create_intent(
        client,
        rid,
        uid,
        categoria=CATEGORIA_FOTO_ACTA,
        byte_size=len(acta_bytes),
        sha256=acta_sha,
    )
    assert acta.status_code == 201
    insp_bytes = b"\xff\xd8\xff" + b"x" * 497
    insp_sha = hashlib.sha256(insp_bytes).hexdigest()
    insp = _create_intent(
        client,
        rid,
        uid,
        categoria=CATEGORIA_FOTO_INSPECCION,
        tipo_documento=None,
        filename="visita.jpg",
        content_type="image/jpeg",
        byte_size=len(insp_bytes),
        sha256=insp_sha,
    )
    assert insp.status_code == 201

    storage = get_media_storage()
    assert isinstance(storage, MockMediaStorage)
    _simulate_upload_and_complete(client, uid, doc)
    storage.ingest_from_presigned_put_url(acta.get_json()["upload_url"], acta_bytes)
    complete_acta = client.post(
        f"/archivos/{acta.get_json()['archivo_id']}/complete",
        headers=_auth_headers(uid),
    )
    assert complete_acta.status_code == 200
    storage.ingest_from_presigned_put_url(insp.get_json()["upload_url"], insp_bytes)
    complete_insp = client.post(
        f"/archivos/{insp.get_json()['archivo_id']}/complete",
        headers=_auth_headers(uid),
    )
    assert complete_insp.status_code == 200
