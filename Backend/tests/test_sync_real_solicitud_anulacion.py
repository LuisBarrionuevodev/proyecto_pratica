"""Sync global real contra solicitud y anulación, sin confirmar el barrido.

`sync_iniciadores_reinspeccion_notificacion` hace commit si crea o revoca.
Estas pruebas llaman la revocación real y deshacen la transacción, para no
anular iniciadores ajenos de digitaliza_test.
"""

from __future__ import annotations

import threading
from datetime import date, timedelta

import pytest
from sqlalchemy import text

from app.database import db
from app.domains.actuaciones.services.notificacion_iniciador_service import (
    _eligible_inspecciones_vencidas,
    _revoke_obsolete_reinspeccion_notificacion_iniciadores,
    materializar_iniciador_reinspeccion_notificacion,
)
from app.domains.actuaciones.services.notificacion_solicitud_inspeccion_service import (
    anular_solicitud_inspeccion,
    registrar_solicitud_inspeccion,
)
from app.domains.usuarios.mail import mailer
from app.models import Actuaciones, IniciadorRuta
from tests.helpers.service_actor import jwt_request_context
from tests.test_notificacion_solicitud_inspeccion import _limpiar, _notificacion, _num


@pytest.fixture(autouse=True)
def _correo_aislado(monkeypatch: pytest.MonkeyPatch) -> None:
    def _prohibido(*_args, **_kwargs):
        raise AssertionError("correo bloqueado")

    monkeypatch.setattr(mailer, "send_email", _prohibido)
    monkeypatch.setattr(mailer, "_send_email_smtp", _prohibido)
    monkeypatch.setattr(mailer, "_send_email_mailjet", _prohibido)


def _exigir_digitaliza_test() -> None:
    url = db.engine.url
    nombre = db.session.execute(text("SELECT DATABASE()")).scalar()
    assert url.host in {"127.0.0.1", "localhost"}
    assert url.database == "digitaliza_test"
    assert nombre == "digitaliza_test"


def _pendientes() -> dict[int, tuple[str, str]]:
    filas = db.session.execute(
        text(
            """
            SELECT id, estado_iniciador, IFNULL(cerrado_motivo, '')
            FROM iniciador_ruta
            WHERE tipo_iniciador = 'REINSPECCION_NOTIFICACION'
              AND deleted_at IS NULL
              AND estado_iniciador = 'PENDIENTE'
            """
        )
    ).all()
    return {int(fila[0]): (str(fila[1]), str(fila[2])) for fila in filas}


def _pendientes_frescos() -> dict[int, tuple[str, str]]:
    db.session.rollback()
    with db.engine.connect() as conn:
        filas = conn.execute(
            text(
                """
                SELECT id, estado_iniciador, IFNULL(cerrado_motivo, '')
                FROM iniciador_ruta
                WHERE tipo_iniciador = 'REINSPECCION_NOTIFICACION'
                  AND deleted_at IS NULL
                  AND estado_iniciador = 'PENDIENTE'
                """
            )
        ).all()
    return {int(fila[0]): (str(fila[1]), str(fila[2])) for fila in filas}


def _estado_fresco(iniciador_id: int) -> tuple[str, str]:
    db.session.rollback()
    with db.engine.connect() as conn:
        fila = conn.execute(
            text(
                """
                SELECT estado_iniciador, IFNULL(cerrado_motivo, '')
                FROM iniciador_ruta
                WHERE id = :id
                """
            ),
            {"id": int(iniciador_id)},
        ).one()
    return str(fila[0]), str(fila[1])


def test_sync_real_no_revoca_solicitud_ni_pisa_anulacion(app, actor_user_id: int, capsys):
    """La revocación real no toca la solicitud ni la anulación, y no se confirma."""
    _exigir_digitaliza_test()
    antes = _pendientes()
    elegibles = _eligible_inspecciones_vencidas()
    notificaciones_elegibles = {
        int(act.notificacion_id) for act in elegibles if act.notificacion_id is not None
    }
    revocaria = _revoke_obsolete_reinspeccion_notificacion_iniciadores(date.today())
    db.session.rollback()
    assert _pendientes_frescos() == antes
    with capsys.disabled():
        print(
            f"SYNC_REAL eligible_notificaciones={len(notificaciones_elegibles)} "
            f"revoke_candidates={revocaria}"
        )

    noti_ids: list[int] = []
    try:
        with jwt_request_context(app, actor_user_id):
            act, noti = _notificacion(
                "Zzsyncreal",
                vence=None,
                fecha_notificacion=date.today(),
            )
            db.session.commit()
            noti_ids.append(int(noti.id))
            alta = registrar_solicitud_inspeccion(act, _num(), date.today(), "2026")
            iniciador_id = int(
                IniciadorRuta.query.filter_by(notificacion_id=noti.id)
                .order_by(IniciadorRuta.id.desc())
                .first()
                .id
            )
            _revoke_obsolete_reinspeccion_notificacion_iniciadores(date.today())
            db.session.refresh(db.session.get(IniciadorRuta, iniciador_id))
            assert db.session.get(IniciadorRuta, iniciador_id).estado_iniciador == "PENDIENTE"
            db.session.rollback()
            assert _estado_fresco(iniciador_id) == ("PENDIENTE", "")

            lista = threading.Barrier(2)
            visto: list[tuple[str, str, int]] = []

            def revocar() -> None:
                with app.app_context():
                    conn = db.engine.connect()
                    trans = conn.begin()
                    try:
                        conn.execute(
                            text("SELECT estado_iniciador FROM iniciador_ruta WHERE id = :id"),
                            {"id": iniciador_id},
                        )
                        lista.wait(timeout=8)
                        lista.wait(timeout=8)
                        candidato = conn.execute(
                            text(
                                """
                                SELECT i.id
                                FROM iniciador_ruta i
                                LEFT JOIN notificacion n ON n.id = i.notificacion_id
                                WHERE i.id = :id
                                  AND i.estado_iniciador = 'PENDIENTE'
                                  AND i.deleted_at IS NULL
                                  AND NOT EXISTS (
                                      SELECT 1 FROM expediente e
                                      WHERE e.notificacion_id = i.notificacion_id
                                        AND e.tipo_expediente = 'SOLICITUD_INSPECCION'
                                        AND e.deleted_at IS NULL
                                  )
                                  AND (
                                      n.id IS NULL
                                      OR n.deleted_at IS NOT NULL
                                      OR n.fecha_vencimiento IS NULL
                                      OR n.fecha_vencimiento > CURDATE()
                                  )
                                """
                            ),
                            {"id": iniciador_id},
                        ).first()
                        _revoke_obsolete_reinspeccion_notificacion_iniciadores(date.today())
                        fresco = conn.execute(
                            text(
                                """
                                SELECT estado_iniciador, IFNULL(cerrado_motivo, '')
                                FROM iniciador_ruta WHERE id = :id
                                """
                            ),
                            {"id": iniciador_id},
                        ).one()
                        visto.append(
                            (str(fresco[0]), str(fresco[1]), 0 if candidato is None else 1)
                        )
                    finally:
                        trans.rollback()
                        conn.close()
                        db.session.rollback()

            def anular() -> None:
                with jwt_request_context(app, actor_user_id):
                    lista.wait(timeout=8)
                    anular_solicitud_inspeccion(act.id, alta["expediente"].id)
                    lista.wait(timeout=8)

            hilo_revoca = threading.Thread(target=revocar)
            hilo_anula = threading.Thread(target=anular)
            hilo_revoca.start()
            hilo_anula.start()
            hilo_revoca.join(15)
            hilo_anula.join(15)
            assert not hilo_revoca.is_alive() and not hilo_anula.is_alive()
            assert visto == [("PENDIENTE", "", 0)]
            assert _estado_fresco(iniciador_id) == ("ANULADO", "SOLICITUD_INSPECCION_ANULADA")

            vencida_act, vencida = _notificacion(
                "Zzsyncrealv",
                vence=date.today() - timedelta(days=1),
            )
            db.session.commit()
            noti_ids.append(int(vencida.id))
            alta_vencida = registrar_solicitud_inspeccion(
                vencida_act, _num(), date.today(), "2026"
            )
            anular_solicitud_inspeccion(vencida_act.id, alta_vencida["expediente"].id)
            ini_vencida = (
                IniciadorRuta.query.filter_by(notificacion_id=vencida.id)
                .order_by(IniciadorRuta.id.desc())
                .first()
            )
            assert ini_vencida.estado_iniciador == "PENDIENTE"
            _revoke_obsolete_reinspeccion_notificacion_iniciadores(date.today())
            db.session.refresh(ini_vencida)
            assert ini_vencida.estado_iniciador == "PENDIENTE"
            db.session.rollback()
            reusado, modo = materializar_iniciador_reinspeccion_notificacion(
                notificacion_id=int(vencida.id),
                actuacion_id=int(vencida_act.id),
                domicilio_origen_id=int(vencida_act.domicilio_id),
                fecha_origen=vencida.fecha_vencimiento,
                actor_user_id=actor_user_id,
                observaciones="relectura del sync real",
            )
            assert modo == "existente"
            assert int(reusado.id) == int(ini_vencida.id)
            db.session.rollback()
            assert _estado_fresco(int(ini_vencida.id))[0] == "PENDIENTE"
    finally:
        _limpiar(noti_ids, [])
        db.session.rollback()
        restantes = _pendientes_frescos()
        assert {item: restantes[item] for item in antes if item in restantes} == {
            item: antes[item] for item in antes if item in restantes
        }
        assert set(antes).issubset(set(restantes))
