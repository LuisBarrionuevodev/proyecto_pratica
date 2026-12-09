"""MEDIA-PENDIENTES opción S: el pendiente compartido solo lo cierra Finalizar por ahora."""

from __future__ import annotations

from flask_jwt_extended import create_access_token

from app.database import db
from app.domains.actuaciones.services.completar_trabajo_fotos_pendientes_count_service import (
    count_completar_trabajo_fotos_pendientes_inspector,
)
from app.domains.actuaciones.services.completar_trabajo_pendiente_filters import (
    count_pending_completar_trabajo,
)
from app.domains.actuaciones.services.completar_trabajo_pendientes_list_service import (
    list_completar_trabajo_pendientes,
)
from app.domains.media.services.media_ruta_item_resumen_service import build_media_resumen_ruta_item
from app.models import Archivo, RutaItem, RutaTrabajo
from tests.test_inspector_scope_v1_1_2 import scope_fixture  # noqa: F401
from tests.test_media_storage_v1_1_0 import PDF_BYTES, _create_intent, _simulate_upload_and_complete


def _auth_headers(user_id: int) -> dict[str, str]:
    token = create_access_token(identity=str(user_id))
    return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}


def _publish_finalizado_con_pendiente(item: RutaItem, actuacion_id: int) -> RutaTrabajo:
    from app.models import Actuaciones

    ruta: RutaTrabajo = item.ruta_trabajo
    ruta.estado_ruta = "PUBLICADA"
    item.actuacion_id = actuacion_id
    act = db.session.get(Actuaciones, actuacion_id)
    if act is not None and act.orden_trabajo_id is not None:
        item.orden_trabajo_id = act.orden_trabajo_id
    item.estado_ruta_item = "FINALIZADO"
    item.evidencias_pendientes_abiertas = True
    item.fotos_pendientes_cerradas_at = None
    db.session.commit()
    return ruta


def test_complete_ready_no_apaga_pendiente_compartido(app, client, scope_fixture) -> None:
    """Subida completa a READY no cierra el flag; el ítem sigue en lista y banner."""
    d = scope_fixture
    item: RutaItem = d["item_a"]
    ruta = _publish_finalizado_con_pendiente(item, d["act_a"].id)

    intent = _create_intent(client, item.id, d["user_a"].id)
    assert intent.status_code == 201
    data = _simulate_upload_and_complete(client, d["user_a"].id, intent)

    fresh = db.session.get(RutaItem, item.id)
    assert fresh is not None
    assert fresh.evidencias_pendientes_abiertas is True
    assert fresh.fotos_pendientes_cerradas_at is None
    assert count_pending_completar_trabajo(int(item.id)) == 0

    arch = db.session.get(Archivo, int(data["archivo_id"]))
    assert arch is not None
    assert arch.status == "READY"

    resumen = build_media_resumen_ruta_item(int(item.id))
    assert resumen["tiene_evidencias_pendientes"] is True
    assert resumen["evidencias_pendientes_total"] == 0

    rows, _meta = list_completar_trabajo_pendientes(
        fecha=ruta.fecha,
        page=1,
        per_page=50,
        inspector_id_effective=d["ins_a"].id,
    )
    assert item.id in {int(r["ruta_item_id"]) for r in rows}

    count = count_completar_trabajo_fotos_pendientes_inspector(
        inspector_id_effective=int(d["ins_a"].id),
    )
    assert count >= 1


def test_finalizar_cierra_pendiente_y_conserva_ready(app, client, scope_fixture) -> None:
    """Finalizar por ahora saca el ítem de pendientes y deja los READY."""
    d = scope_fixture
    item: RutaItem = d["item_a"]
    ruta = _publish_finalizado_con_pendiente(item, d["act_a"].id)

    intent = _create_intent(client, item.id, d["user_a"].id)
    assert intent.status_code == 201
    data = _simulate_upload_and_complete(client, d["user_a"].id, intent)

    resp = client.post(
        f"/ruta-items/{item.id}/fotos/finalizar-por-ahora",
        headers=_auth_headers(d["user_a"].id),
    )
    assert resp.status_code == 200

    fresh = db.session.get(RutaItem, item.id)
    assert fresh is not None
    assert fresh.evidencias_pendientes_abiertas is False
    assert fresh.fotos_pendientes_cerradas_at is not None

    arch = db.session.get(Archivo, int(data["archivo_id"]))
    assert arch is not None
    assert arch.status == "READY"
    assert arch.deleted_at is None

    rows, _meta = list_completar_trabajo_pendientes(
        fecha=ruta.fecha,
        page=1,
        per_page=50,
        inspector_id_effective=d["ins_a"].id,
    )
    assert item.id not in {int(r["ruta_item_id"]) for r in rows}

    count = count_completar_trabajo_fotos_pendientes_inspector(
        inspector_id_effective=int(d["ins_a"].id),
    )
    assert count == 0


def test_pending_anterior_no_lo_cierra_otro_ready(app, client, scope_fixture) -> None:
    """Un READY nuevo no confirma ni borra un PENDING de un intento anterior."""
    from tests.test_media_storage_v1_1_0 import pdf_bytes_variant, pdf_sha_variant

    d = scope_fixture
    item: RutaItem = d["item_a"]
    ruta = _publish_finalizado_con_pendiente(item, d["act_a"].id)
    otro = pdf_bytes_variant(2)
    pending = _create_intent(
        client,
        item.id,
        d["user_a"].id,
        filename="anterior.pdf",
        byte_size=len(otro),
        sha256=pdf_sha_variant(2),
    )
    assert pending.status_code == 201
    pending_id = int(pending.get_json()["archivo_id"])

    ready_intent = _create_intent(client, item.id, d["user_a"].id, filename="esta-seleccion.pdf")
    assert ready_intent.status_code == 201
    ready = _simulate_upload_and_complete(client, d["user_a"].id, ready_intent)

    assert db.session.get(Archivo, pending_id).status == "PENDING"
    assert db.session.get(Archivo, int(ready["archivo_id"])).status == "READY"
    fresh = db.session.get(RutaItem, item.id)
    assert fresh is not None
    assert fresh.evidencias_pendientes_abiertas is True
    resumen = build_media_resumen_ruta_item(int(item.id))
    assert resumen["evidencias_pendientes_total"] == 1
    rows, _meta = list_completar_trabajo_pendientes(
        fecha=ruta.fecha,
        page=1,
        per_page=50,
        inspector_id_effective=d["ins_a"].id,
    )
    assert item.id in {int(r["ruta_item_id"]) for r in rows}


def test_complete_service_no_invoca_maybe_clear() -> None:
    from pathlib import Path

    src = (
        Path(__file__).resolve().parents[1]
        / "app"
        / "domains"
        / "media"
        / "services"
        / "media_complete_service.py"
    ).read_text(encoding="utf-8")
    assert "maybe_clear_evidencias_pendientes_abiertas" not in src
