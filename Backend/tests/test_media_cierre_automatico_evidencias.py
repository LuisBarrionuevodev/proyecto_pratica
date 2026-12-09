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
from app.models import Archivo, RutaItem
from tests.test_inspector_scope_v1_1_2 import scope_fixture  # noqa: F401
from tests.test_media_pendientes_opcion_s import _publish_finalizado_con_pendiente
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


def _carrera(app, d, *, primero: str) -> tuple[dict, dict]:
    """
    Cruza el POST real de cierre y el POST real de upload-intent con el candado superpuesto.

    ``primero`` indica cuál transacción toma el candado y espera a la otra antes de confirmar.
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
                None,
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
