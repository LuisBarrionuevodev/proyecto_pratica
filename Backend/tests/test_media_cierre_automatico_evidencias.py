"""Cierre automático de evidencias: idempotencia, candado y reapertura frente a Finalizar por ahora."""

from __future__ import annotations

import threading
import time

import pytest
from flask_jwt_extended import create_access_token
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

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
from app.domains.media.services import media_cerrar_evidencias_confirmadas_service as close_mod
from app.domains.media.services import media_upload_intent_service as intent_mod
from app.domains.media.services.media_ruta_item_resumen_service import build_media_resumen_ruta_item
from app.models import Archivo, RutaItem, RutaItemArchivo
from tests.test_inspector_scope_v1_1_2 import scope_fixture  # noqa: F401
from tests.test_media_pendientes_opcion_s import _publish_finalizado_con_pendiente
from app.integrations.media_storage.factory import get_media_storage
from app.integrations.media_storage.mock_storage import MockMediaStorage
from tests.test_media_storage_v1_1_0 import (
    PDF_SHA,
    _create_intent,
    _intent_payload,
    _simulate_upload_and_complete,
    pdf_bytes_variant,
    pdf_sha_variant,
)


def _headers(user_id: int) -> dict[str, str]:
    token = create_access_token(identity=str(user_id))
    return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}


def _cerrar(client, item_id: int, user_id: int):
    return client.post(
        f"/ruta-items/{item_id}/fotos/cerrar-evidencias-confirmadas",
        headers=_headers(user_id),
    )


def test_cierre_rechaza_si_hay_pending_y_el_reintento_es_idempotente(
    app, client, app_ctx, scope_fixture
) -> None:
    d = scope_fixture
    _publish_finalizado_con_pendiente(d["item_a"], d["act_a"].id)
    intent = _create_intent(client, d["item_a"].id, d["user_a"].id)
    assert intent.status_code == 201

    first = _cerrar(client, d["item_a"].id, d["user_a"].id)
    assert first.status_code == 200
    assert first.get_json()["closed"] is False
    assert first.get_json()["pending_count"] == 1
    db.session.expire_all()
    item = db.session.get(RutaItem, d["item_a"].id)
    assert item.evidencias_pendientes_abiertas is True
    assert item.fotos_pendientes_cerradas_at is None

    _simulate_upload_and_complete(client, d["user_a"].id, intent)
    closed = _cerrar(client, d["item_a"].id, d["user_a"].id)
    assert closed.get_json()["closed"] is True
    assert closed.get_json()["explicit_finalize"] is False
    again = _cerrar(client, d["item_a"].id, d["user_a"].id)
    body = again.get_json()
    assert body["closed"] is True
    assert body["already_closed"] is True
    db.session.expire_all()
    item = db.session.get(RutaItem, d["item_a"].id)
    assert item.evidencias_pendientes_abiertas is False
    assert item.fotos_pendientes_cerradas_at is None
    arch = db.session.get(Archivo, intent.get_json()["archivo_id"])
    assert arch.status == "READY"
    assert arch.sha256 == PDF_SHA


def _assert_pendiente_visible(item_id: int, inspector_id: int, fecha) -> None:
    db.session.rollback()
    db.session.expire_all()
    item = db.session.get(RutaItem, item_id)
    assert item.evidencias_pendientes_abiertas is True
    assert item.fotos_pendientes_cerradas_at is None
    assert count_pending_completar_trabajo(item_id) >= 1
    resumen = build_media_resumen_ruta_item(item_id)
    assert resumen["tiene_evidencias_pendientes"] is True
    rows, _meta = list_completar_trabajo_pendientes(
        fecha=fecha,
        page=1,
        per_page=50,
        inspector_id_effective=inspector_id,
    )
    assert item_id in {int(r["ruta_item_id"]) for r in rows}
    assert count_completar_trabajo_fotos_pendientes_inspector(
        inspector_id_effective=int(inspector_id)
    ) >= 1


def _assert_finalizar_no_reabre(item_id: int, inspector_id: int, fecha) -> None:
    db.session.rollback()
    db.session.expire_all()
    item = db.session.get(RutaItem, item_id)
    assert item.fotos_pendientes_cerradas_at is not None
    assert item.evidencias_pendientes_abiertas is False
    assert count_pending_completar_trabajo(item_id) >= 1
    resumen = build_media_resumen_ruta_item(item_id)
    assert resumen["tiene_evidencias_pendientes"] is False
    rows, _meta = list_completar_trabajo_pendientes(
        fecha=fecha,
        page=1,
        per_page=50,
        inspector_id_effective=inspector_id,
    )
    assert item_id not in {int(r["ruta_item_id"]) for r in rows}
    assert (
        count_completar_trabajo_fotos_pendientes_inspector(inspector_id_effective=int(inspector_id))
        == 0
    )


def test_cierre_luego_intento_completar_reabre_y_finalizar_no(
    app, client, app_ctx, scope_fixture
) -> None:
    d = scope_fixture
    ruta = _publish_finalizado_con_pendiente(d["item_a"], d["act_a"].id)
    intent = _create_intent(client, d["item_a"].id, d["user_a"].id)
    _simulate_upload_and_complete(client, d["user_a"].id, intent)
    assert _cerrar(client, d["item_a"].id, d["user_a"].id).get_json()["closed"] is True

    nuevo = pdf_bytes_variant(7)
    reabierto = _create_intent(
        client,
        d["item_a"].id,
        d["user_a"].id,
        filename="otra.pdf",
        byte_size=len(nuevo),
        sha256=pdf_sha_variant(7),
        upload_origin="COMPLETAR_TRABAJO",
    )
    assert reabierto.status_code == 201
    _assert_pendiente_visible(d["item_a"].id, d["ins_a"].id, ruta.fecha)

    fin = client.post(
        f"/ruta-items/{d['item_a'].id}/fotos/finalizar-por-ahora",
        headers=_headers(d["user_a"].id),
    )
    assert fin.status_code == 200
    otro = pdf_bytes_variant(8)
    despues = _create_intent(
        client,
        d["item_a"].id,
        d["user_a"].id,
        filename="tras-finalizar.pdf",
        byte_size=len(otro),
        sha256=pdf_sha_variant(8),
        upload_origin="COMPLETAR_TRABAJO",
    )
    assert despues.status_code == 201
    _assert_finalizar_no_reabre(d["item_a"].id, d["ins_a"].id, ruta.fecha)


def test_pending_huerfano_bloquea_cierre_hasta_reutilizar_el_mismo_sha(
    app, client, app_ctx, scope_fixture
) -> None:
    """PUT sin complete deja PENDING; otras READY no cierran; el mismo SHA reutiliza y permite cerrar."""
    d = scope_fixture
    _publish_finalizado_con_pendiente(d["item_a"], d["act_a"].id)
    ready = _create_intent(client, d["item_a"].id, d["user_a"].id)
    _simulate_upload_and_complete(client, d["user_a"].id, ready)

    blob = pdf_bytes_variant(2)
    orphan = _create_intent(
        client,
        d["item_a"].id,
        d["user_a"].id,
        filename="corte.pdf",
        byte_size=len(blob),
        sha256=pdf_sha_variant(2),
        upload_origin="COMPLETAR_TRABAJO",
    )
    assert orphan.status_code == 201
    storage = get_media_storage()
    assert isinstance(storage, MockMediaStorage)
    storage.ingest_from_presigned_put_url(orphan.get_json()["upload_url"], blob)
    db.session.expire_all()
    orphan_id = int(orphan.get_json()["archivo_id"])
    assert db.session.get(Archivo, orphan_id).status == "PENDING"

    blocked = _cerrar(client, d["item_a"].id, d["user_a"].id)
    assert blocked.status_code == 200
    assert blocked.get_json()["closed"] is False
    assert blocked.get_json()["pending_count"] == 1

    reuse = _create_intent(
        client,
        d["item_a"].id,
        d["user_a"].id,
        filename="corte.pdf",
        byte_size=len(blob),
        sha256=pdf_sha_variant(2),
        upload_origin="COMPLETAR_TRABAJO",
    )
    assert reuse.get_json()["archivo_id"] == orphan_id
    complete = client.post(
        f"/archivos/{orphan_id}/complete",
        headers=_headers(d["user_a"].id),
    )
    assert complete.status_code == 200
    db.session.expire_all()
    assert db.session.get(Archivo, orphan_id).status == "READY"

    closed = _cerrar(client, d["item_a"].id, d["user_a"].id)
    assert closed.get_json()["closed"] is True
    db.session.expire_all()
    item = db.session.get(RutaItem, d["item_a"].id)
    assert item.evidencias_pendientes_abiertas is False
    assert item.fotos_pendientes_cerradas_at is None
    assert db.session.get(Archivo, ready.get_json()["archivo_id"]).status == "READY"
    assert db.session.get(Archivo, orphan_id).status == "READY"


def test_intento_mis_trabajos_no_reabre_tras_cierre_automatico(
    app, client, app_ctx, scope_fixture
) -> None:
    d = scope_fixture
    _publish_finalizado_con_pendiente(d["item_a"], d["act_a"].id)
    intent = _create_intent(client, d["item_a"].id, d["user_a"].id)
    _simulate_upload_and_complete(client, d["user_a"].id, intent)
    assert _cerrar(client, d["item_a"].id, d["user_a"].id).get_json()["closed"] is True

    extra = pdf_bytes_variant(9)
    mis = _create_intent(
        client,
        d["item_a"].id,
        d["user_a"].id,
        filename="mis.pdf",
        byte_size=len(extra),
        sha256=pdf_sha_variant(9),
        upload_origin="MIS_TRABAJOS",
    )
    assert mis.status_code == 201
    db.session.expire_all()
    item = db.session.get(RutaItem, d["item_a"].id)
    assert item.evidencias_pendientes_abiertas is False
    assert item.fotos_pendientes_cerradas_at is None


def _post_en_hilo(app, path: str, user_id: int, body: dict | None, box: dict, ident_slot: dict, ident_key: str) -> None:
    """Ejecuta el endpoint real en otro hilo, con su propia sesión de base."""
    try:
        ident_slot[ident_key] = threading.get_ident()
        with app.app_context():
            token = create_access_token(identity=str(user_id))
            resp = app.test_client().post(
                path,
                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                json=body,
            )
            box["status"] = resp.status_code
            box["json"] = resp.get_json()
    except Exception as exc:  # noqa: BLE001 — el hilo debe devolver el fallo al test
        box["error"] = exc


def _hay_espera_de_candado() -> bool:
    try:
        with db.engine.connect() as conn:
            locks = conn.execute(
                text("SELECT COUNT(*) FROM performance_schema.data_lock_waits")
            ).scalar()
            if int(locks or 0) > 0:
                return True
    except Exception:
        pass
    with db.engine.connect() as conn:
        waiting = conn.execute(
            text(
                "SELECT COUNT(*) FROM information_schema.processlist "
                "WHERE STATE LIKE '%lock%'"
            )
        ).scalar()
        return int(waiting or 0) > 0


def _esperar_candado(timeout: float = 8.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if _hay_espera_de_candado():
            return
        time.sleep(0.05)
    raise AssertionError("La otra transacción no quedó esperando el candado de ruta_item.")


def test_candado_for_update_entre_dos_conexiones(app, app_ctx, scope_fixture) -> None:
    d = scope_fixture
    item_id = d["item_a"].id
    db.session.query(RutaItem).filter(RutaItem.id == item_id).with_for_update().one()
    other = db.engine.connect()
    try:
        other.execute(text("SET innodb_lock_wait_timeout = 1"))
        with pytest.raises(OperationalError):
            other.execute(
                text("SELECT id FROM ruta_item WHERE id = :id FOR UPDATE"),
                {"id": item_id},
            )
    finally:
        other.close()
        db.session.rollback()


def _preparar_finalizado_sin_pending(client, d):
    """Deja el ítem FINALIZADO, con una foto READY y sin PENDING de Completar trabajo."""
    ruta = _publish_finalizado_con_pendiente(d["item_a"], d["act_a"].id)
    intent = _create_intent(client, d["item_a"].id, d["user_a"].id)
    data = _simulate_upload_and_complete(client, d["user_a"].id, intent)
    db.session.expire_all()
    assert count_pending_completar_trabajo(d["item_a"].id) == 0
    return ruta, int(data["archivo_id"])


def _carrera(app, d, *, primero: str, close_json: dict | None = None) -> tuple[dict, dict]:
    """
    Cruza el POST real de cierre y el POST real de upload-intent con el candado superpuesto.

    ``primero`` indica cuál transacción toma el candado y espera a la otra antes de confirmar.
    ``close_json`` es el cuerpo del cierre (None = automático).
    """
    gate = {
        "close_ident": None,
        "intent_ident": None,
        "pause_close": primero == "cierre",
        "pause_intent": primero == "intent",
        "close_holding": threading.Event(),
        "intent_holding": threading.Event(),
        "release_close": threading.Event(),
        "release_intent": threading.Event(),
    }
    real_count = close_mod._contar_pending_completar_lectura_actual
    real_retry = intent_mod.run_with_deadlock_retry

    def paused_count(ruta_item_id: int) -> int:
        total = real_count(ruta_item_id)
        if gate["pause_close"] and threading.get_ident() == gate["close_ident"]:
            gate["close_holding"].set()
            assert gate["release_close"].wait(20)
        return total

    def paused_retry(action, **kwargs):
        if gate["pause_intent"] and threading.get_ident() == gate["intent_ident"]:
            gate["intent_holding"].set()
            assert gate["release_intent"].wait(20)
        return real_retry(action, **kwargs)

    close_mod._contar_pending_completar_lectura_actual = paused_count
    intent_mod.run_with_deadlock_retry = paused_retry
    close_box: dict = {}
    intent_box: dict = {}
    close_thread = threading.Thread()
    intent_thread = threading.Thread()
    try:
        db.session.rollback()
        variant = 21 if primero == "intent" else 22
        if close_json:
            variant += 10
        content = pdf_bytes_variant(variant)
        intent_body = _intent_payload(
            filename=f"carrera-{primero}.pdf",
            byte_size=len(content),
            sha256=pdf_sha_variant(variant),
            upload_origin="COMPLETAR_TRABAJO",
        )
        close_thread = threading.Thread(
            target=_post_en_hilo,
            args=(
                app,
                f"/ruta-items/{d['item_a'].id}/fotos/cerrar-evidencias-confirmadas",
                d["user_a"].id,
                close_json,
                close_box,
                gate,
                "close_ident",
            ),
        )
        intent_thread = threading.Thread(
            target=_post_en_hilo,
            args=(
                app,
                f"/ruta-items/{d['item_a'].id}/archivos/upload-intents",
                d["user_a"].id,
                intent_body,
                intent_box,
                gate,
                "intent_ident",
            ),
        )
        if primero == "intent":
            intent_thread.start()
            assert gate["intent_holding"].wait(15), intent_box
            close_thread.start()
            _esperar_candado()
            assert "status" not in close_box
            gate["release_intent"].set()
        else:
            close_thread.start()
            assert gate["close_holding"].wait(15), close_box
            intent_thread.start()
            _esperar_candado()
            assert "status" not in intent_box
            gate["release_close"].set()
        close_thread.join(30)
        intent_thread.join(30)
        assert not close_thread.is_alive()
        assert not intent_thread.is_alive()
        return close_box, intent_box
    finally:
        gate["release_close"].set()
        gate["release_intent"].set()
        if close_thread.ident is not None:
            close_thread.join(5)
        if intent_thread.ident is not None:
            intent_thread.join(5)
        close_mod._contar_pending_completar_lectura_actual = real_count
        intent_mod.run_with_deadlock_retry = real_retry


def test_carrera_intent_mantiene_candado_y_el_cierre_ve_el_pending(
    app, client, scope_fixture
) -> None:
    """El intent confirma el PENDING mientras el cierre espera; el cierre no lo pierde."""
    d = scope_fixture
    ruta, ready_id = _preparar_finalizado_sin_pending(client, d)
    close_box, intent_box = _carrera(app, d, primero="intent")
    assert close_box.get("error") is None
    assert intent_box.get("error") is None
    assert intent_box["status"] == 201
    assert close_box["status"] == 200
    assert close_box["json"]["closed"] is False
    assert close_box["json"]["pending_count"] >= 1
    _assert_pendiente_visible(d["item_a"].id, d["ins_a"].id, ruta.fecha)
    ready = db.session.get(Archivo, ready_id)
    assert ready.status == "READY"


def test_carrera_cierre_mantiene_candado_y_el_intent_reabre(
    app, client, scope_fixture
) -> None:
    """El cierre confirma con cero PENDING mientras el intent espera; el intent reabre la marca."""
    d = scope_fixture
    ruta, ready_id = _preparar_finalizado_sin_pending(client, d)
    close_box, intent_box = _carrera(app, d, primero="cierre")
    assert close_box.get("error") is None
    assert intent_box.get("error") is None
    assert close_box["status"] == 200
    assert close_box["json"]["closed"] is True
    assert close_box["json"]["explicit_finalize"] is False
    assert intent_box["status"] == 201
    _assert_pendiente_visible(d["item_a"].id, d["ins_a"].id, ruta.fecha)
    ready = db.session.get(Archivo, ready_id)
    assert ready.status == "READY"


def _gen_item(item_id: int) -> int:
    db.session.expire_all()
    item = db.session.get(RutaItem, item_id)
    assert item is not None
    return int(getattr(item, "evidencias_cierre_gen", 0) or 0)


def _cerrar_explicito(client, item_id: int, user_id: int, gen: int | None = None):
    """POST de cierre con aceptación de carga anterior incompleta y gen congelada."""
    if gen is None:
        gen = _gen_item(item_id)
    return client.post(
        f"/ruta-items/{item_id}/fotos/cerrar-evidencias-confirmadas",
        headers=_headers(user_id),
        json={"aceptar_carga_incompleta": True, "evidencias_cierre_gen": gen},
    )


def _dejar_ready_y_orphan_pending(client, d) -> tuple[object, int, int]:
    """Una foto READY y otra PENDING (PUT sin complete), distinto SHA."""
    ruta = _publish_finalizado_con_pendiente(d["item_a"], d["act_a"].id)
    ready = _create_intent(client, d["item_a"].id, d["user_a"].id)
    _simulate_upload_and_complete(client, d["user_a"].id, ready)
    blob = pdf_bytes_variant(2)
    orphan = _create_intent(
        client,
        d["item_a"].id,
        d["user_a"].id,
        filename="corte.pdf",
        byte_size=len(blob),
        sha256=pdf_sha_variant(2),
        upload_origin="COMPLETAR_TRABAJO",
    )
    storage = get_media_storage()
    assert isinstance(storage, MockMediaStorage)
    storage.ingest_from_presigned_put_url(orphan.get_json()["upload_url"], blob)
    db.session.expire_all()
    return ruta, int(ready.get_json()["archivo_id"]), int(orphan.get_json()["archivo_id"])


def test_cierre_explicito_con_pending_conserva_ready_y_no_borra_intent(
    app, client, app_ctx, scope_fixture
) -> None:
    d = scope_fixture
    ruta, ready_id, orphan_id = _dejar_ready_y_orphan_pending(client, d)
    auto = _cerrar(client, d["item_a"].id, d["user_a"].id)
    assert auto.get_json()["closed"] is False
    assert auto.get_json()["pending_count"] == 1

    explicito = _cerrar_explicito(client, d["item_a"].id, d["user_a"].id)
    body = explicito.get_json()
    assert explicito.status_code == 200
    assert body["closed"] is True
    assert body["accepted_incomplete"] is True
    assert body["pending_count"] == 1
    assert body["explicit_finalize"] is False
    db.session.expire_all()
    item = db.session.get(RutaItem, d["item_a"].id)
    assert item.evidencias_pendientes_abiertas is False
    assert item.fotos_pendientes_cerradas_at is None
    assert db.session.get(Archivo, ready_id).status == "READY"
    assert db.session.get(Archivo, orphan_id).status == "PENDING"
    resumen = build_media_resumen_ruta_item(d["item_a"].id)
    assert resumen["tiene_evidencias_pendientes"] is False
    rows, _meta = list_completar_trabajo_pendientes(
        fecha=ruta.fecha,
        page=1,
        per_page=50,
        inspector_id_effective=d["ins_a"].id,
    )
    assert d["item_a"].id not in {int(r["ruta_item_id"]) for r in rows}


def test_cierre_explicito_idempotente_y_complete_tardio_no_reabre(
    app, client, app_ctx, scope_fixture
) -> None:
    d = scope_fixture
    _ruta, ready_id, orphan_id = _dejar_ready_y_orphan_pending(client, d)
    assert _cerrar_explicito(client, d["item_a"].id, d["user_a"].id).get_json()["closed"] is True
    again = _cerrar_explicito(client, d["item_a"].id, d["user_a"].id)
    assert again.get_json()["closed"] is True
    assert again.get_json()["already_closed"] is True
    complete = client.post(
        f"/archivos/{orphan_id}/complete",
        headers=_headers(d["user_a"].id),
    )
    assert complete.status_code == 200
    db.session.expire_all()
    item = db.session.get(RutaItem, d["item_a"].id)
    assert item.evidencias_pendientes_abiertas is False
    assert db.session.get(Archivo, orphan_id).status == "READY"
    assert db.session.get(Archivo, ready_id).status == "READY"


def test_cierre_explicito_luego_intent_de_otra_sesion_reabre(
    app, client, app_ctx, scope_fixture
) -> None:
    d = scope_fixture
    ruta, ready_id, orphan_id = _dejar_ready_y_orphan_pending(client, d)
    assert _cerrar_explicito(client, d["item_a"].id, d["user_a"].id).get_json()["closed"] is True
    nuevo = pdf_bytes_variant(11)
    reabierto = _create_intent(
        client,
        d["item_a"].id,
        d["user_a"].id,
        filename="otra-sesion.pdf",
        byte_size=len(nuevo),
        sha256=pdf_sha_variant(11),
        upload_origin="COMPLETAR_TRABAJO",
    )
    assert reabierto.status_code == 201
    _assert_pendiente_visible(d["item_a"].id, d["ins_a"].id, ruta.fecha)
    assert db.session.get(Archivo, ready_id).status == "READY"
    assert db.session.get(Archivo, orphan_id).status == "PENDING"


def test_cierre_explicito_no_borra_finalizar_por_ahora(
    app, client, app_ctx, scope_fixture
) -> None:
    d = scope_fixture
    _dejar_ready_y_orphan_pending(client, d)
    fin = client.post(
        f"/ruta-items/{d['item_a'].id}/fotos/finalizar-por-ahora",
        headers=_headers(d["user_a"].id),
    )
    assert fin.status_code == 200
    explicito = _cerrar_explicito(client, d["item_a"].id, d["user_a"].id)
    body = explicito.get_json()
    assert body["closed"] is True
    assert body["explicit_finalize"] is True
    db.session.expire_all()
    item = db.session.get(RutaItem, d["item_a"].id)
    assert item.fotos_pendientes_cerradas_at is not None
    assert item.evidencias_pendientes_abiertas is False


def test_reintento_cierre_explicito_tras_intent_nuevo_es_stale_y_no_apaga(
    app, client, app_ctx, scope_fixture
) -> None:
    """Respuesta perdida + intent nuevo: el reintento con gen vieja no mueve la marca."""
    d = scope_fixture
    ruta, ready_id, orphan_id = _dejar_ready_y_orphan_pending(client, d)
    gen_n = _gen_item(d["item_a"].id)
    primero = _cerrar_explicito(client, d["item_a"].id, d["user_a"].id, gen_n)
    assert primero.get_json()["closed"] is True
    db.session.expire_all()
    assert db.session.get(RutaItem, d["item_a"].id).evidencias_pendientes_abiertas is False

    nuevo = pdf_bytes_variant(41)
    sesion_b = _create_intent(
        client,
        d["item_a"].id,
        d["user_a"].id,
        filename="sesion-b.pdf",
        byte_size=len(nuevo),
        sha256=pdf_sha_variant(41),
        upload_origin="COMPLETAR_TRABAJO",
    )
    assert sesion_b.status_code == 201
    nuevo_id = int(sesion_b.get_json()["archivo_id"])
    _assert_pendiente_visible(d["item_a"].id, d["ins_a"].id, ruta.fecha)
    assert _gen_item(d["item_a"].id) == gen_n + 1

    reintento = _cerrar_explicito(client, d["item_a"].id, d["user_a"].id, gen_n)
    body = reintento.get_json()
    assert reintento.status_code == 200
    assert body["closed"] is False
    assert body["stale"] is True
    db.session.expire_all()
    item = db.session.get(RutaItem, d["item_a"].id)
    assert item.evidencias_pendientes_abiertas is True
    assert item.fotos_pendientes_cerradas_at is None
    assert db.session.get(Archivo, ready_id).status == "READY"
    assert db.session.get(Archivo, orphan_id).status == "PENDING"
    assert db.session.get(Archivo, nuevo_id).status == "PENDING"


def test_reintento_cierre_explicito_tras_reutilizar_pending_es_stale(
    app, client, app_ctx, scope_fixture
) -> None:
    """Reusar el PENDING huérfano sube la gen; el reintento con N vieja no apaga."""
    d = scope_fixture
    ruta, ready_id, orphan_id = _dejar_ready_y_orphan_pending(client, d)
    gen_n = _gen_item(d["item_a"].id)
    assert _cerrar_explicito(client, d["item_a"].id, d["user_a"].id, gen_n).get_json()["closed"] is True

    blob = pdf_bytes_variant(2)
    reuse = _create_intent(
        client,
        d["item_a"].id,
        d["user_a"].id,
        filename="corte.pdf",
        byte_size=len(blob),
        sha256=pdf_sha_variant(2),
        upload_origin="COMPLETAR_TRABAJO",
    )
    assert reuse.status_code == 201
    assert int(reuse.get_json()["archivo_id"]) == orphan_id
    _assert_pendiente_visible(d["item_a"].id, d["ins_a"].id, ruta.fecha)

    reintento = _cerrar_explicito(client, d["item_a"].id, d["user_a"].id, gen_n)
    assert reintento.get_json()["closed"] is False
    assert reintento.get_json()["stale"] is True
    db.session.expire_all()
    item = db.session.get(RutaItem, d["item_a"].id)
    assert item.evidencias_pendientes_abiertas is True
    assert db.session.get(Archivo, ready_id).status == "READY"
    assert db.session.get(Archivo, orphan_id).status == "PENDING"


def test_carrera_explicito_intent_primero_el_cierre_es_stale(
    app, client, scope_fixture
) -> None:
    """El intent confirma primero y sube la gen; el cierre con N vieja queda stale y no apaga."""
    d = scope_fixture
    ruta, ready_id = _preparar_finalizado_sin_pending(client, d)
    gen_n = _gen_item(d["item_a"].id)
    close_box, intent_box = _carrera(
        app,
        d,
        primero="intent",
        close_json={"aceptar_carga_incompleta": True, "evidencias_cierre_gen": gen_n},
    )
    assert close_box.get("error") is None
    assert intent_box.get("error") is None
    assert intent_box["status"] == 201
    assert close_box["status"] == 200
    assert close_box["json"]["closed"] is False
    assert close_box["json"]["stale"] is True
    _assert_pendiente_visible(d["item_a"].id, d["ins_a"].id, ruta.fecha)
    assert db.session.get(Archivo, ready_id).status == "READY"
    nuevo = db.session.get(Archivo, int(intent_box["json"]["archivo_id"]))
    assert nuevo.status == "PENDING"


def test_carrera_explicito_cierre_primero_el_intent_reabre(
    app, client, scope_fixture
) -> None:
    """El cierre explícito confirma primero con N vigente; el intent que esperaba reabre."""
    d = scope_fixture
    ruta, ready_id = _preparar_finalizado_sin_pending(client, d)
    gen_n = _gen_item(d["item_a"].id)
    close_box, intent_box = _carrera(
        app,
        d,
        primero="cierre",
        close_json={"aceptar_carga_incompleta": True, "evidencias_cierre_gen": gen_n},
    )
    assert close_box.get("error") is None
    assert intent_box.get("error") is None
    assert close_box["status"] == 200
    assert close_box["json"]["closed"] is True
    assert intent_box["status"] == 201
    _assert_pendiente_visible(d["item_a"].id, d["ins_a"].id, ruta.fecha)
    assert db.session.get(Archivo, ready_id).status == "READY"
    assert db.session.get(Archivo, int(intent_box["json"]["archivo_id"])).status == "PENDING"


def test_cliente_viejo_explicito_sin_gen_no_mueve_la_marca(
    app, client, app_ctx, scope_fixture
) -> None:
    d = scope_fixture
    _dejar_ready_y_orphan_pending(client, d)
    resp = client.post(
        f"/ruta-items/{d['item_a'].id}/fotos/cerrar-evidencias-confirmadas",
        headers=_headers(d["user_a"].id),
        json={"aceptar_carga_incompleta": True},
    )
    assert resp.status_code == 422
    db.session.expire_all()
    item = db.session.get(RutaItem, d["item_a"].id)
    assert item.evidencias_pendientes_abiertas is True
    ready_count = (
        db.session.query(Archivo)
        .join(RutaItemArchivo, RutaItemArchivo.archivo_id == Archivo.id)
        .filter(RutaItemArchivo.ruta_item_id == d["item_a"].id, Archivo.status == "READY")
        .count()
    )
    assert ready_count >= 1


def test_reintento_misma_gen_sin_cambios_already_closed(
    app, client, app_ctx, scope_fixture
) -> None:
    d = scope_fixture
    _ruta, ready_id, orphan_id = _dejar_ready_y_orphan_pending(client, d)
    gen_n = _gen_item(d["item_a"].id)
    primero = _cerrar_explicito(client, d["item_a"].id, d["user_a"].id, gen_n)
    assert primero.get_json()["closed"] is True
    segundo = _cerrar_explicito(client, d["item_a"].id, d["user_a"].id, gen_n)
    body = segundo.get_json()
    assert body["closed"] is True
    assert body["already_closed"] is True
    assert body["stale"] is False
    db.session.expire_all()
    assert db.session.get(Archivo, ready_id).status == "READY"
    assert db.session.get(Archivo, orphan_id).status == "PENDING"


def test_cierre_explicito_con_gen_que_ya_incluye_intent_de_b(
    app, client, app_ctx, scope_fixture
) -> None:
    """A vio la gen de B: confirmar esa N es decisión compartida, no abandono."""
    d = scope_fixture
    _ruta, ready_id, orphan_id = _dejar_ready_y_orphan_pending(client, d)
    gen_con_b = _gen_item(d["item_a"].id)
    assert gen_con_b >= 1
    body = _cerrar_explicito(client, d["item_a"].id, d["user_a"].id, gen_con_b).get_json()
    assert body["closed"] is True
    assert body["stale"] is False
    db.session.expire_all()
    assert db.session.get(RutaItem, d["item_a"].id).evidencias_pendientes_abiertas is False
    assert db.session.get(Archivo, ready_id).status == "READY"
    assert db.session.get(Archivo, orphan_id).status == "PENDING"


def test_relevador_puede_post_cerrar_evidencias(app_ctx) -> None:
    from app.domains.usuarios.security.role_permissions import relevador_may_access

    assert relevador_may_access(
        "POST", "/ruta-items/12/fotos/cerrar-evidencias-confirmadas"
    ) is True

