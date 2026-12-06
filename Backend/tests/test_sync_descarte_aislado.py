"""Sync y revocación reales, solo en la base local descartable.

No corre contra digitaliza_test: esa base tiene datos ajenos y el sync hace commit.
"""

from __future__ import annotations

import threading
from datetime import date, timedelta

import pytest
from sqlalchemy import text

from app.database import db
from app.domains.actuaciones.services.notificacion_iniciador_service import (
    _revoke_obsolete_reinspeccion_notificacion_iniciadores,
    list_reinspeccion_notificacion_operativas,
    sync_iniciadores_reinspeccion_notificacion,
)
from app.domains.actuaciones.services.notificacion_solicitud_inspeccion_service import (
    registrar_solicitud_inspeccion,
)
from app.domains.usuarios.mail import mailer
from app.models import Actuaciones, IniciadorRuta
from tests.helpers.service_actor import jwt_request_context
from tests.test_notificacion_solicitud_inspeccion import _notificacion, _num

DESCARTE = "digitaliza_sync_test_descarte"


@pytest.fixture(autouse=True)
def _correo_aislado(monkeypatch: pytest.MonkeyPatch) -> None:
    def _prohibido(*_args, **_kwargs):
        raise AssertionError("correo bloqueado")

    monkeypatch.setattr(mailer, "send_email", _prohibido)
    monkeypatch.setattr(mailer, "_send_email_smtp", _prohibido)
    monkeypatch.setattr(mailer, "_send_email_mailjet", _prohibido)


@pytest.fixture(autouse=True)
def _solo_base_descarte(app):
    with app.app_context():
        url = db.engine.url
        nombre = db.session.execute(text("SELECT DATABASE()")).scalar()
        if nombre != DESCARTE or url.database != DESCARTE:
            pytest.skip("solo corre en la base descartable aislada")
        if url.host not in {"127.0.0.1", "localhost"}:
            pytest.fail("la base descartable no está en el servidor local")


def _candidato(calle: str, actor_user_id: int, *, vence: date):
    act, noti = _notificacion(calle, vence=vence)
    ini = IniciadorRuta(
        tipo_iniciador="REINSPECCION_NOTIFICACION",
        estado_iniciador="PENDIENTE",
        fecha_origen=vence,
        anio=2026,
        mes=3,
        domicilio_id=act.domicilio_id,
        actuacion_id=act.id,
        notificacion_id=noti.id,
        created_by_user_id=actor_user_id,
    )
    db.session.add(ini)
    db.session.commit()
    return act, noti, ini


def _foto(iniciador_id: int, calle: str) -> dict:
    db.session.rollback()
    with db.engine.connect() as conn:
        estado, motivo = conn.execute(
            text(
                """
                SELECT estado_iniciador, IFNULL(cerrado_motivo, '')
                FROM iniciador_ruta WHERE id = :id
                """
            ),
            {"id": int(iniciador_id)},
        ).one()
        pendientes = conn.execute(
            text(
                """
                SELECT COUNT(*) FROM iniciador_ruta
                WHERE notificacion_id = (
                    SELECT notificacion_id FROM iniciador_ruta WHERE id = :id
                )
                  AND tipo_iniciador = 'REINSPECCION_NOTIFICACION'
                  AND deleted_at IS NULL
                  AND estado_iniciador = 'PENDIENTE'
                """
            ),
            {"id": int(iniciador_id)},
        ).scalar()
        solicitudes = conn.execute(
            text(
                """
                SELECT COUNT(*) FROM expediente e
                JOIN iniciador_ruta i ON i.notificacion_id = e.notificacion_id
                WHERE i.id = :id
                  AND e.tipo_expediente = 'SOLICITUD_INSPECCION'
                  AND e.deleted_at IS NULL
                """
            ),
            {"id": int(iniciador_id)},
        ).scalar()
    en_bandeja = any(
        True for _ in list_reinspeccion_notificacion_operativas(calle_q=calle)
    )
    return {
        "estado": str(estado),
        "motivo": str(motivo),
        "pendientes": int(pendientes or 0),
        "solicitudes": int(solicitudes or 0),
        "en_bandeja": en_bandeja,
    }


def test_la_base_descarte_empieza_vacia(app):
    with app.app_context():
        totales = db.session.execute(text("SELECT COUNT(*) FROM notificacion")).scalar()
        iniciadores = db.session.execute(text("SELECT COUNT(*) FROM iniciador_ruta")).scalar()
        assert int(totales or 0) == 0
        assert int(iniciadores or 0) == 0


def test_revocacion_real_anula_el_candidato_aislado(actor_user_id: int):
    """Un pendiente con vencimiento futuro y sin solicitud sí entra en la revocación."""
    _act, _noti, ini = _candidato(
        "Zzdescrev",
        actor_user_id,
        vence=date.today() + timedelta(days=30),
    )
    revocados = _revoke_obsolete_reinspeccion_notificacion_iniciadores(date.today())
    db.session.commit()
    foto = _foto(int(ini.id), "Zzdescrev")
    assert revocados == 1
    assert foto["estado"] == "ANULADO"
    assert foto["motivo"] == "SYNC_REINSPECCION_NOTIF_REVOCADA"
    assert foto["pendientes"] == 0
    assert foto["en_bandeja"] is False


def test_sync_completo_crea_vencida_y_revoca_futura(actor_user_id: int):
    """El sync de punta a punta confirma las dos ramas en esta base vacía de ajenos."""
    vencida_act, vencida = _notificacion(
        "Zzdescsyncv",
        vence=date.today() - timedelta(days=1),
    )
    db.session.commit()
    _candidato(
        "Zzdescsyncf",
        actor_user_id,
        vence=date.today() + timedelta(days=20),
    )
    primero = sync_iniciadores_reinspeccion_notificacion(actor_user_id=actor_user_id)
    db.session.rollback()
    with db.engine.connect() as conn:
        pendiente_vencida = conn.execute(
            text(
                """
                SELECT COUNT(*) FROM iniciador_ruta
                WHERE notificacion_id = :id
                  AND estado_iniciador = 'PENDIENTE'
                  AND deleted_at IS NULL
                """
            ),
            {"id": int(vencida.id)},
        ).scalar()
        anulado_futuro = conn.execute(
            text(
                """
                SELECT cerrado_motivo FROM iniciador_ruta i
                JOIN notificacion n ON n.id = i.notificacion_id
                JOIN domicilio d ON d.id = i.domicilio_id
                WHERE d.calle = 'Zzdescsyncf'
                """
            )
        ).scalar()
    assert primero.eligible_notificaciones == 1
    assert primero.created == 1
    assert primero.revoked == 1
    assert int(pendiente_vencida or 0) == 1
    assert anulado_futuro == "SYNC_REINSPECCION_NOTIF_REVOCADA"
    assert any(
        int(row.id) == int(vencida_act.id)
        for row in list_reinspeccion_notificacion_operativas(calle_q="Zzdescsyncv")
    )
    segundo = sync_iniciadores_reinspeccion_notificacion(actor_user_id=actor_user_id)
    assert segundo.created == 0
    assert segundo.revoked == 0
    assert segundo.skipped_already_blocking == 1


def test_solicitud_confirmada_antes_impide_la_revocacion(app, actor_user_id: int):
    """Orden solicitud y después revocación, en transacciones distintas."""
    act, _noti, ini = _candidato(
        "Zzdescolta",
        actor_user_id,
        vence=date.today() + timedelta(days=25),
    )
    with jwt_request_context(app, actor_user_id):
        registrar_solicitud_inspeccion(act, _num(), date.today(), "2026")
    with app.app_context():
        revocados = _revoke_obsolete_reinspeccion_notificacion_iniciadores(date.today())
        db.session.commit()
    foto = _foto(int(ini.id), "Zzdescolta")
    assert revocados == 0
    assert foto["solicitudes"] == 1
    assert foto["pendientes"] == 1
    assert foto["estado"] == "PENDIENTE"
    assert foto["en_bandeja"] is True


def test_revocacion_con_foto_anterior_no_deja_la_solicitud_sin_iniciador(app, actor_user_id: int):
    """La revocación abre la transacción antes del alta y confirma después."""
    act, noti, ini = _candidato(
        "Zzdescarr",
        actor_user_id,
        vence=date.today() + timedelta(days=18),
    )
    iniciador_id = int(ini.id)
    noti_id = int(noti.id)
    listo = threading.Barrier(2)
    alta_lista = threading.Barrier(2)
    errores: list[str] = []
    revocados: list[int] = []
    vistas: list[int] = []

    def revocar() -> None:
        try:
            with app.app_context():
                conn = db.engine.connect()
                conn.begin()
                db.session.remove()
                db.session(bind=conn)
                db.session.execute(
                    text("SELECT id FROM iniciador_ruta WHERE id = :id"),
                    {"id": iniciador_id},
                )
                listo.wait(timeout=8)
                alta_lista.wait(timeout=8)
                vista = db.session.execute(
                    text(
                        """
                        SELECT COUNT(*) FROM expediente
                        WHERE notificacion_id = :id
                          AND tipo_expediente = 'SOLICITUD_INSPECCION'
                          AND deleted_at IS NULL
                        """
                    ),
                    {"id": noti_id},
                ).scalar()
                vistas.append(int(vista or 0))
                revocados.append(
                    _revoke_obsolete_reinspeccion_notificacion_iniciadores(date.today())
                )
                db.session.commit()
                conn.close()
        except Exception as exc:
            errores.append(repr(exc))

    def alta() -> None:
        try:
            with jwt_request_context(app, actor_user_id):
                listo.wait(timeout=8)
                registrar_solicitud_inspeccion(
                    db.session.get(Actuaciones, int(act.id)),
                    _num(),
                    date.today(),
                    "2026",
                )
                alta_lista.wait(timeout=8)
        except Exception as exc:
            errores.append(repr(exc))

    hilo_revoca = threading.Thread(target=revocar)
    hilo_alta = threading.Thread(target=alta)
    hilo_revoca.start()
    hilo_alta.start()
    hilo_revoca.join(20)
    hilo_alta.join(20)
    foto = _foto(iniciador_id, "Zzdescarr")
    db.session.rollback()
    with db.engine.connect() as conn:
        pendientes_noti = conn.execute(
            text(
                """
                SELECT COUNT(*) FROM iniciador_ruta
                WHERE notificacion_id = :id
                  AND deleted_at IS NULL
                  AND estado_iniciador = 'PENDIENTE'
                """
            ),
            {"id": noti_id},
        ).scalar()
    assert errores == [], errores
    assert not hilo_revoca.is_alive() and not hilo_alta.is_alive()
    assert foto["solicitudes"] == 1, (foto, revocados, vistas)
    assert int(pendientes_noti or 0) == 1, (foto, revocados, vistas)
    assert foto["en_bandeja"] is True, (foto, revocados, vistas)
    assert vistas == [0], (foto, revocados, vistas)


def test_revocacion_confirmada_antes_y_el_alta_reponen_el_iniciador(app, actor_user_id: int):
    """Orden revocación confirmada y después el alta."""
    act, _noti, ini = _candidato(
        "Zzdescpost",
        actor_user_id,
        vence=date.today() + timedelta(days=12),
    )
    with app.app_context():
        assert _revoke_obsolete_reinspeccion_notificacion_iniciadores(date.today()) == 1
        db.session.commit()
    with jwt_request_context(app, actor_user_id):
        registrar_solicitud_inspeccion(act, _num(), date.today(), "2026")
    foto = _foto(int(ini.id), "Zzdescpost")
    assert foto["solicitudes"] == 1
    assert foto["pendientes"] == 1
    assert foto["en_bandeja"] is True
    assert foto["estado"] == "ANULADO"
    assert foto["motivo"] == "SYNC_REINSPECCION_NOTIF_REVOCADA"


def test_sync_completo_en_paralelo_conserva_la_solicitud(app, actor_user_id: int, monkeypatch):
    """El sync entero abre la foto antes del alta y no anula el iniciador."""
    from app.domains.actuaciones.services import notificacion_iniciador_service as sync_mod

    act, _noti, ini = _candidato(
        "Zzdescsyncpar",
        actor_user_id,
        vence=date.today() + timedelta(days=15),
    )
    real = sync_mod._eligible_inspecciones_vencidas
    listo = threading.Barrier(2)
    alta_lista = threading.Barrier(2)
    errores: list[str] = []

    def elegibles():
        filas = real()
        listo.wait(timeout=8)
        alta_lista.wait(timeout=8)
        return filas

    monkeypatch.setattr(sync_mod, "_eligible_inspecciones_vencidas", elegibles)

    def sincronizar() -> None:
        try:
            with app.app_context():
                sync_iniciadores_reinspeccion_notificacion(actor_user_id=actor_user_id)
        except Exception as exc:
            errores.append(repr(exc))

    def alta() -> None:
        try:
            with jwt_request_context(app, actor_user_id):
                listo.wait(timeout=8)
                registrar_solicitud_inspeccion(
                    db.session.get(Actuaciones, int(act.id)),
                    _num(),
                    date.today(),
                    "2026",
                )
                alta_lista.wait(timeout=8)
        except Exception as exc:
            errores.append(repr(exc))

    hilo_sync = threading.Thread(target=sincronizar)
    hilo_alta = threading.Thread(target=alta)
    hilo_sync.start()
    hilo_alta.start()
    hilo_sync.join(20)
    hilo_alta.join(20)
    foto = _foto(int(ini.id), "Zzdescsyncpar")
    assert errores == [], errores
    assert not hilo_sync.is_alive() and not hilo_alta.is_alive()
    assert foto["solicitudes"] == 1
    assert foto["pendientes"] == 1
    assert foto["estado"] == "PENDIENTE"
    assert foto["en_bandeja"] is True
