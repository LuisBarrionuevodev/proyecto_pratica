"""V1.1-MEDIA.2 — cleanup operativo, idempotencia y observabilidad."""

from __future__ import annotations

from datetime import datetime, timedelta
from unittest.mock import patch

import pytest

from app.database import db
from app.domains.media.services.cleanup_pending_media_service import cleanup_pending_media
from app.integrations.media_storage.factory import get_media_storage, reset_media_storage_singleton
from app.integrations.media_storage.mock_storage import MockMediaStorage
from app.models import Archivo
from tests.test_inspector_scope_v1_1_2 import scope_fixture  # noqa: F401
from tests.test_media_storage_v1_1_0 import (
    _auth_headers,
    _create_intent,
    _simulate_upload_and_complete,
    pdf_bytes_variant,
    pdf_sha_variant,
)

pytestmark = pytest.mark.usefixtures("_reset_media_storage")


@pytest.fixture(autouse=True)
def _reset_media_storage():
    reset_media_storage_singleton()
    yield
    reset_media_storage_singleton()


def test_cleanup_idempotent(app, client, app_ctx, scope_fixture) -> None:
    """Solo el PENDING del caso; no barre otros PENDING viejos de la DB compartida."""
    d = scope_fixture
    extra = pdf_bytes_variant(41)
    with app.test_client() as client:
        intent = _create_intent(client, d["item_a"].id, d["user_a"].id)
        archivo_id = intent.get_json()["archivo_id"]
        alien = _create_intent(
            client,
            d["item_b"].id,
            d["user_b"].id,
            byte_size=len(extra),
            sha256=pdf_sha_variant(41),
        )
        assert alien.status_code == 201, alien.get_json()
        alien_id = alien.get_json()["archivo_id"]
    now = datetime.utcnow()
    target = Archivo.query.get(archivo_id)
    other = Archivo.query.get(alien_id)
    target.created_at = now - timedelta(hours=30)
    other.created_at = now - timedelta(hours=30)
    db.session.commit()
    first = cleanup_pending_media(older_than_hours=24, archivo_ids=[archivo_id])
    assert first.processed == 1
    db.session.expire_all()
    assert Archivo.query.get(archivo_id).status == "DELETED"
    assert Archivo.query.get(alien_id).status == "PENDING"
    assert Archivo.query.get(alien_id).deleted_at is None
    second = cleanup_pending_media(older_than_hours=24, archivo_ids=[archivo_id])
    assert second.processed == 0
    assert Archivo.query.get(alien_id).status == "PENDING"


def test_cleanup_no_toca_ready(app, client, app_ctx, scope_fixture) -> None:
    d = scope_fixture
    with app.test_client() as client:
        intent = _create_intent(client, d["item_a"].id, d["user_a"].id)
        data = _simulate_upload_and_complete(client, d["user_a"].id, intent)
    arch = Archivo.query.get(data["archivo_id"])
    arch.created_at = datetime.utcnow() - timedelta(hours=48)
    db.session.commit()
    result = cleanup_pending_media(
        older_than_hours=24, archivo_ids=[int(data["archivo_id"])]
    )
    assert result.processed == 0
    arch2 = Archivo.query.get(data["archivo_id"])
    assert arch2.status == "READY"
    assert arch2.deleted_at is None


def test_cleanup_storage_delete_error_soft_deletes(app, client, app_ctx, scope_fixture) -> None:
    d = scope_fixture
    with app.test_client() as client:
        intent = _create_intent(client, d["item_a"].id, d["user_a"].id)
        archivo_id = intent.get_json()["archivo_id"]
    arch = Archivo.query.get(archivo_id)
    arch.created_at = datetime.utcnow() - timedelta(hours=30)
    db.session.commit()
    storage = get_media_storage()
    assert isinstance(storage, MockMediaStorage)

    with patch.object(storage, "delete_object", side_effect=RuntimeError("s3 down")):
        result = cleanup_pending_media(older_than_hours=24, archivo_ids=[archivo_id])
    assert result.processed == 1
    assert result.storage_delete_errors == 1
    arch2 = Archivo.query.get(archivo_id)
    assert arch2.status == "DELETED"
    assert arch2.deleted_at is not None


def test_logs_no_presigned_url(app, client, app_ctx, scope_fixture, caplog) -> None:
    import logging

    caplog.set_level(logging.INFO, logger="app.domains.media")
    d = scope_fixture
    with app.test_client() as client:
        intent = _create_intent(client, d["item_a"].id, d["user_a"].id)
    body = intent.get_json()
    assert "upload_url" in body
    url = body["upload_url"]
    for record in caplog.records:
        msg = record.getMessage()
        assert url not in msg
        assert "AWS_SECRET" not in msg
    assert any("media_upload_intent_created" in r.getMessage() for r in caplog.records)


def test_cleanup_pending_mas_de_24h_sin_heartbeat_se_limpia(
    app, client, app_ctx, scope_fixture
) -> None:
    """PENDING de 30 h se limpia aunque no se haya hecho complete (sigue 'activo' en UI).

    El job no mira uploaded_at ni un heartbeat: solo status + created_at.
    Tras DELETED, complete ve deleted_at y responde 404 (no llega a MEDIA_STATE_INVALID).
    """
    d = scope_fixture
    with app.test_client() as client:
        intent = _create_intent(client, d["item_a"].id, d["user_a"].id)
        body = intent.get_json()
        archivo_id = int(body["archivo_id"])
        storage = get_media_storage()
        assert isinstance(storage, MockMediaStorage)
        storage.ingest_from_presigned_put_url(body["upload_url"], pdf_bytes_variant(0))
    arch = Archivo.query.get(archivo_id)
    assert arch.status == "PENDING"
    assert arch.uploaded_at is None
    arch.created_at = datetime.utcnow() - timedelta(hours=30)
    db.session.commit()
    result = cleanup_pending_media(older_than_hours=24, archivo_ids=[archivo_id])
    assert result.processed == 1
    db.session.expire_all()
    assert Archivo.query.get(archivo_id).status == "DELETED"
    with app.test_client() as client:
        complete = client.post(
            f"/archivos/{archivo_id}/complete",
            headers=_auth_headers(d["user_a"].id),
        )
    assert complete.status_code == 404
