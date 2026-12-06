"""Carreras de alta de reinspección con transacciones y fotos distintas."""

from __future__ import annotations

import threading
import time
from datetime import date

import pytest
from sqlalchemy import text

from app.database import db
from app.domains.actuaciones.services import notificacion_iniciador_service as sync_mod
from app.domains.actuaciones.services.notificacion_iniciador_service import (
    sync_iniciadores_reinspeccion_notificacion,
)
from app.domains.actuaciones.services.notificacion_solicitud_inspeccion_service import (
    registrar_solicitud_inspeccion,
)
from app.domains.usuarios.mail import mailer
from app.models import Actuaciones
from tests.helpers.service_actor import jwt_request_context
from tests.test_notificacion_solicitud_inspeccion import _limpiar, _notificacion, _num


@pytest.fixture(autouse=True)
def _correo_aislado(monkeypatch: pytest.MonkeyPatch) -> None:
    """Corta cualquier envío: estas pruebas no deben salir a SMTP ni a Mailjet."""

    def _prohibido(*_args, **_kwargs):
        raise AssertionError("correo bloqueado en la prueba de concurrencia")

    monkeypatch.setattr(mailer, "send_email", _prohibido)
    monkeypatch.setattr(mailer, "_send_email_smtp", _prohibido)
    monkeypatch.setattr(mailer, "_send_email_mailjet", _prohibido)


def _exigir_digitaliza_test() -> None:
    """Corta el test si la sesión no es la base local de prueba."""
    url = db.engine.url
    nombre = db.session.execute(text("SELECT DATABASE()")).scalar()
    assert url.host in {"127.0.0.1", "localhost"}
    assert url.database == "digitaliza_test"
    assert nombre == "digitaliza_test"


def _bloqueantes(notificacion_id: int) -> int:
    """Cuenta iniciadores bloqueantes en una conexión nueva."""
    db.session.rollback()
    with db.engine.connect() as fresh:
        return int(
            fresh.execute(
                text(
                    """
                    SELECT COUNT(*)
                    FROM iniciador_ruta
                    WHERE notificacion_id = :nid
                      AND tipo_iniciador = 'REINSPECCION_NOTIFICACION'
                      AND deleted_at IS NULL
                      AND estado_iniciador NOT IN (
                          'ANULADO', 'CERRADO', 'CERRADO_NO_EXISTE_LOCAL'
                      )
                    """
                ),
                {"nid": int(notificacion_id)},
            ).scalar()
            or 0
        )


def _expedientes(notificacion_id: int) -> int:
    db.session.rollback()
    with db.engine.connect() as fresh:
        return int(
            fresh.execute(
                text(
                    """
                    SELECT COUNT(*) FROM expediente
                    WHERE notificacion_id = :nid AND deleted_at IS NULL
                    """
                ),
                {"nid": int(notificacion_id)},
            ).scalar()
            or 0
        )


def _correr_par(app, actor_user_id: int, monkeypatch, aid: int, nid: int, izquierda, derecha):
    """
    Arranca las dos transacciones después de una lectura normal.

    La primera que toma el candado espera antes de releer el iniciador, para
    que la otra quede bloqueada con la foto vieja.
    """
    barrier = threading.Barrier(2)
    errors: list[str] = []
    got: list[tuple[int, float]] = []
    guard = threading.Lock()
    original = sync_mod.lock_notificacion_para_reinspeccion

    def wrapped(notificacion_id: int):
        row = original(notificacion_id)
        with guard:
            primero = len(got) == 0
            got.append((threading.get_ident(), time.perf_counter()))
        if primero:
            time.sleep(0.7)
        return row

    monkeypatch.setattr(sync_mod, "lock_notificacion_para_reinspeccion", wrapped)

    def envolver(trabajo) -> None:
        try:
            trabajo()
        except Exception as exc:
            errors.append(repr(exc))

    def con_foto(cuerpo) -> None:
        db.session.execute(
            text("SELECT id FROM notificacion WHERE id = :id"),
            {"id": int(nid)},
        )
        barrier.wait(timeout=8)
        cuerpo()

    first = threading.Thread(target=envolver, args=(lambda: izquierda(con_foto),))
    second = threading.Thread(target=envolver, args=(lambda: derecha(con_foto),))
    first.start()
    second.start()
    first.join(15)
    second.join(15)
    assert errors == [], errors
    assert not first.is_alive() and not second.is_alive()
    assert len(got) >= 2
    assert got[0][0] != got[1][0]
    assert abs(got[1][1] - got[0][1]) >= 0.5
    return got


def test_solicitud_contra_solicitud_deja_un_iniciador(app, actor_user_id: int, monkeypatch):
    """Dos altas simultáneas dejan una solicitud vigente y un iniciador."""
    from app.domains.actuaciones.services import notificacion_solicitud_inspeccion_service as sol_mod

    _exigir_digitaliza_test()
    noti_ids: list[int] = []
    try:
        act, noti = _notificacion("Zzlocksol", vence=date.today())
        db.session.commit()
        noti_ids.append(int(noti.id))
        aid = int(act.id)
        nid = int(noti.id)
        original = sol_mod._lock_notificacion
        got: list[tuple[int, float]] = []
        guard = threading.Lock()

        def wrapped(notificacion_id: int):
            row = original(notificacion_id)
            with guard:
                primero = len(got) == 0
                got.append((threading.get_ident(), time.perf_counter()))
            if primero:
                time.sleep(0.7)
            return row

        monkeypatch.setattr(sol_mod, "_lock_notificacion", wrapped)
        barrier = threading.Barrier(2)
        ok: list[str] = []
        errores: list[str] = []

        def alta(numero: str) -> None:
            try:
                with jwt_request_context(app, actor_user_id):
                    db.session.execute(
                        text("SELECT id FROM notificacion WHERE id = :id"),
                        {"id": nid},
                    )
                    barrier.wait(timeout=8)
                    registrar_solicitud_inspeccion(
                        db.session.get(Actuaciones, aid),
                        numero,
                        date.today(),
                        "2026",
                    )
                    ok.append(numero)
            except RuntimeError as exc:
                errores.append(str(exc))

        first = threading.Thread(target=alta, args=(_num(),))
        second = threading.Thread(target=alta, args=(_num(),))
        first.start()
        second.start()
        first.join(15)
        second.join(15)
        assert not first.is_alive() and not second.is_alive()
        assert len(ok) == 1
        assert len(errores) == 1
        assert "solicitud de inspección vigente" in errores[0]
        assert len(got) == 2
        assert got[0][0] != got[1][0]
        assert abs(got[1][1] - got[0][1]) >= 0.5
        assert _bloqueantes(nid) == 1
        assert _expedientes(nid) == 1
    finally:
        _limpiar(noti_ids, [])


def test_sync_contra_sync_deja_un_iniciador(app, actor_user_id: int, monkeypatch):
    """Dos sincronizaciones de la misma notificación dejan un iniciador."""
    _exigir_digitaliza_test()
    noti_ids: list[int] = []
    try:
        act, noti = _notificacion("Zzlocksync", vence=date.today())
        db.session.commit()
        noti_ids.append(int(noti.id))
        aid = int(act.id)
        monkeypatch.setattr(
            sync_mod,
            "_revoke_obsolete_reinspeccion_notificacion_iniciadores",
            lambda _today: 0,
        )
        monkeypatch.setattr(
            sync_mod,
            "_eligible_inspecciones_vencidas",
            lambda: [db.session.get(Actuaciones, aid)],
        )
        outcomes = []
        guard = threading.Lock()

        def sincronizar(preparar) -> None:
            with app.app_context():
                def correr() -> None:
                    resultado = sync_iniciadores_reinspeccion_notificacion(
                        actor_user_id=actor_user_id
                    )
                    with guard:
                        outcomes.append(resultado)

                preparar(correr)

        _correr_par(
            app,
            actor_user_id,
            monkeypatch,
            aid,
            noti_ids[0],
            sincronizar,
            sincronizar,
        )
        assert _bloqueantes(noti_ids[0]) == 1
        assert sum(item.created for item in outcomes) == 1
        assert sum(item.collisions_idempotent for item in outcomes) == 0
    finally:
        _limpiar(noti_ids, [])


def test_solicitud_contra_sync_deja_un_iniciador(app, actor_user_id: int, monkeypatch):
    """La solicitud y la sincronización de la misma notificación no duplican."""
    _exigir_digitaliza_test()
    noti_ids: list[int] = []
    try:
        act, noti = _notificacion("Zzlockmix", vence=date.today())
        db.session.commit()
        noti_ids.append(int(noti.id))
        aid = int(act.id)
        monkeypatch.setattr(
            sync_mod,
            "_revoke_obsolete_reinspeccion_notificacion_iniciadores",
            lambda _today: 0,
        )
        monkeypatch.setattr(
            sync_mod,
            "_eligible_inspecciones_vencidas",
            lambda: [db.session.get(Actuaciones, aid)],
        )

        def solicitud(preparar) -> None:
            with jwt_request_context(app, actor_user_id):
                preparar(
                    lambda: registrar_solicitud_inspeccion(
                        db.session.get(Actuaciones, aid),
                        _num(),
                        date.today(),
                        "2026",
                    )
                )

        def sincronizar(preparar) -> None:
            with app.app_context():
                preparar(
                    lambda: sync_iniciadores_reinspeccion_notificacion(
                        actor_user_id=actor_user_id
                    )
                )

        _correr_par(
            app,
            actor_user_id,
            monkeypatch,
            aid,
            noti_ids[0],
            solicitud,
            sincronizar,
        )
        assert _bloqueantes(noti_ids[0]) == 1
        assert _expedientes(noti_ids[0]) == 1
    finally:
        _limpiar(noti_ids, [])
