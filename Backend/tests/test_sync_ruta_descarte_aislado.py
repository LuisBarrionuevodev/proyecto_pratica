"""Asignación a ruta contra revocación real, solo en una base descartable nueva.

No corre contra digitaliza_test: la revocación confirma cambios.
"""

from __future__ import annotations

import threading
import time
from datetime import date, timedelta

import pytest
from sqlalchemy import text

from app.database import db
from app.domains.actuaciones.services.notificacion_iniciador_service import (
    _revoke_obsolete_reinspeccion_notificacion_iniciadores,
)
from app.domains.rutas_trabajo.services.ruta_items_service import assign_iniciadores_to_grupo
from app.domains.usuarios.mail import mailer
from app.models import IniciadorRuta, RutaGrupo, RutaTrabajo
from tests.test_sync_descarte_aislado import _candidato

DESCARTE = "digitaliza_ruta_test_descarte"
_MOTIVO = "SYNC_REINSPECCION_NOTIF_REVOCADA"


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
            pytest.skip("solo corre en la base descartable de ruta")
        if url.host not in {"127.0.0.1", "localhost"}:
            pytest.fail("la base descartable no está en el servidor local")


def _leer(iniciador_id: int) -> dict:
    db.session.rollback()
    with db.engine.connect() as conn:
        estado, motivo, vence = conn.execute(
            text(
                """
                SELECT i.estado_iniciador, IFNULL(i.cerrado_motivo, ''), n.fecha_vencimiento
                FROM iniciador_ruta i
                JOIN notificacion n ON n.id = i.notificacion_id
                WHERE i.id = :id
                """
            ),
            {"id": int(iniciador_id)},
        ).one()
        items = conn.execute(
            text(
                """
                SELECT COUNT(*) FROM ruta_item
                WHERE iniciador_ruta_id = :id AND deleted_at IS NULL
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
    return {
        "estado": str(estado),
        "motivo": str(motivo),
        "vence": vence,
        "items": int(items or 0),
        "solicitudes": int(solicitudes or 0),
    }


def _ruta_borrador(actor_user_id: int, numero: int) -> tuple[int, int]:
    ruta = RutaTrabajo(
        fecha=date.today(),
        turno="TARDE",
        estado_ruta="BORRADOR",
        numero=numero,
        created_by_user_id=actor_user_id,
    )
    db.session.add(ruta)
    db.session.flush()
    grupo = RutaGrupo(
        ruta_trabajo_id=ruta.id,
        nombre=f"Gruta{numero}",
        created_by_user_id=actor_user_id,
    )
    db.session.add(grupo)
    db.session.commit()
    return int(ruta.id), int(grupo.id)


def _probar_reglas(iniciador_id: int, ruta_id: int, grupo_id: int, actor_user_id: int) -> None:
    """La fila entra en la revocación real y también en la asignación real.

    Las dos operaciones se deshacen. El escenario siguiente parte del pendiente original.
    """
    fresco = _leer(iniciador_id)
    assert fresco["estado"] == "PENDIENTE"
    assert fresco["items"] == 0
    assert fresco["solicitudes"] == 0
    assert fresco["vence"] is not None and fresco["vence"] > date.today()

    revocados = _revoke_obsolete_reinspeccion_notificacion_iniciadores(date.today())
    marcado = db.session.get(IniciadorRuta, int(iniciador_id))
    assert marcado is not None
    assert marcado.estado_iniciador == "ANULADO"
    assert marcado.cerrado_motivo == _MOTIVO
    assert revocados >= 1
    db.session.rollback()
    assert _leer(iniciador_id)["estado"] == "PENDIENTE"
    assert _leer(iniciador_id)["motivo"] == ""

    items = assign_iniciadores_to_grupo(
        ruta_id=ruta_id,
        grupo_id=grupo_id,
        iniciador_ids=[int(iniciador_id)],
        commit=False,
        actor_user_id=actor_user_id,
    )
    assert len(items) == 1
    assert items[0].estado_ruta_item == "ASIGNADO"
    assert items[0].deleted_at is None
    assert items[0].ruta_trabajo_id == ruta_id
    asignado = db.session.get(IniciadorRuta, int(iniciador_id))
    assert asignado is not None and asignado.estado_iniciador == "PLANIFICADO"
    db.session.rollback()
    restaurado = _leer(iniciador_id)
    assert restaurado["estado"] == "PENDIENTE"
    assert restaurado["items"] == 0
    assert restaurado["motivo"] == ""


def test_la_base_descarte_empieza_vacia(app):
    with app.app_context():
        notificaciones = db.session.execute(text("SELECT COUNT(*) FROM notificacion")).scalar()
        iniciadores = db.session.execute(text("SELECT COUNT(*) FROM iniciador_ruta")).scalar()
        assert int(notificaciones or 0) == 0
        assert int(iniciadores or 0) == 0


def test_foto_anterior_y_asignacion_confirmada_no_anula(app, actor_user_id: int):
    """La revocación ya eligió al pendiente; la ruta se confirma antes de anular."""
    _act, _noti, ini = _candidato(
        "Zzrutaantes",
        actor_user_id,
        vence=date.today() + timedelta(days=21),
    )
    iniciador_id = int(ini.id)
    ruta_id, grupo_id = _ruta_borrador(actor_user_id, 4101)
    _probar_reglas(iniciador_id, ruta_id, grupo_id, actor_user_id)

    listo = threading.Barrier(2)
    asignada = threading.Barrier(2)
    errores: list[str] = []
    revocados: list[int] = []
    vistas: list[tuple[str, int]] = []

    def _vista_en_esta_transaccion() -> tuple[str, int]:
        vista = db.session.execute(
            text(
                """
                SELECT i.estado_iniciador,
                       (
                         SELECT COUNT(*) FROM ruta_item ri
                         WHERE ri.iniciador_ruta_id = i.id
                           AND ri.deleted_at IS NULL
                       )
                FROM iniciador_ruta i
                WHERE i.id = :id
                """
            ),
            {"id": iniciador_id},
        ).one()
        return (str(vista[0]), int(vista[1] or 0))

    def revocar() -> None:
        conn = None
        try:
            with app.app_context():
                conn = db.engine.connect()
                conn.begin()
                db.session.remove()
                db.session(bind=conn)
                vistas.append(_vista_en_esta_transaccion())
                listo.wait(timeout=8)
                asignada.wait(timeout=8)
                vistas.append(_vista_en_esta_transaccion())
                revocados.append(
                    _revoke_obsolete_reinspeccion_notificacion_iniciadores(date.today())
                )
                db.session.commit()
                db.session.remove()
        except Exception as exc:
            errores.append(repr(exc))
        finally:
            if conn is not None:
                conn.close()

    def asignar() -> None:
        try:
            with app.app_context():
                listo.wait(timeout=8)
                assign_iniciadores_to_grupo(
                    ruta_id=ruta_id,
                    grupo_id=grupo_id,
                    iniciador_ids=[iniciador_id],
                    actor_user_id=actor_user_id,
                )
                asignada.wait(timeout=8)
                db.session.remove()
        except Exception as exc:
            errores.append(repr(exc))

    hilo_revoca = threading.Thread(target=revocar)
    hilo_asigna = threading.Thread(target=asignar)
    hilo_revoca.start()
    hilo_asigna.start()
    hilo_revoca.join(20)
    hilo_asigna.join(20)

    foto = _leer(iniciador_id)
    assert errores == [], errores
    assert not hilo_revoca.is_alive() and not hilo_asigna.is_alive()
    assert vistas == [("PENDIENTE", 0), ("PENDIENTE", 0)], (vistas, revocados, foto)
    assert revocados == [0], (vistas, revocados, foto)
    assert foto["estado"] == "PLANIFICADO"
    assert foto["motivo"] == ""
    assert foto["items"] == 1


def test_revocacion_confirmada_antes_rechaza_la_asignacion(app, actor_user_id: int):
    """La revocación se confirma primero. La asignación real ya no encuentra un pendiente."""
    _act, _noti, ini = _candidato(
        "Zzrutapost",
        actor_user_id,
        vence=date.today() + timedelta(days=16),
    )
    iniciador_id = int(ini.id)
    ruta_id, grupo_id = _ruta_borrador(actor_user_id, 4102)
    _probar_reglas(iniciador_id, ruta_id, grupo_id, actor_user_id)

    revocados = _revoke_obsolete_reinspeccion_notificacion_iniciadores(date.today())
    db.session.commit()
    with pytest.raises(RuntimeError, match="no está en estado PENDIENTE"):
        assign_iniciadores_to_grupo(
            ruta_id=ruta_id,
            grupo_id=grupo_id,
            iniciador_ids=[iniciador_id],
            actor_user_id=actor_user_id,
        )
    db.session.rollback()

    foto = _leer(iniciador_id)
    anterior = _leer_por_calle("Zzrutaantes")
    assert revocados == 1
    assert foto["estado"] == "ANULADO"
    assert foto["motivo"] == _MOTIVO
    assert foto["items"] == 0
    assert anterior["estado"] == "PLANIFICADO"
    assert anterior["items"] == 1


def _esperar_candado_de_asignacion() -> int:
    """Cuenta esperas reales sobre iniciador_ruta. Cero si no aparece ninguna."""
    limite = time.monotonic() + 8
    with db.engine.connect() as conn:
        while time.monotonic() < limite:
            espera = conn.execute(
                text(
                    """
                    SELECT COUNT(*)
                    FROM performance_schema.data_lock_waits w
                    JOIN performance_schema.data_locks pedido
                      ON pedido.ENGINE_LOCK_ID = w.REQUESTING_ENGINE_LOCK_ID
                    WHERE pedido.OBJECT_SCHEMA = :base
                      AND pedido.OBJECT_NAME = 'iniciador_ruta'
                    """
                ),
                {"base": DESCARTE},
            ).scalar()
            if int(espera or 0) > 0:
                return int(espera)
            time.sleep(0.05)
    return 0


def test_revocacion_sostiene_el_candado_y_la_asignacion_espera(app, actor_user_id: int, monkeypatch):
    """El sync tiene el candado. La asignación espera y, al confirmar, termina rechazada."""
    from app.domains.actuaciones.services import notificacion_iniciador_service as sync_mod

    _act, _noti, ini = _candidato(
        "Zzrutacandado",
        actor_user_id,
        vence=date.today() + timedelta(days=19),
    )
    iniciador_id = int(ini.id)
    ruta_id, grupo_id = _ruta_borrador(actor_user_id, 4103)
    _probar_reglas(iniciador_id, ruta_id, grupo_id, actor_user_id)

    real = sync_mod._revoke_obsolete_reinspeccion_notificacion_iniciadores
    candado_tomado = threading.Event()
    confirmar = threading.Event()
    errores: list[str] = []
    rechazos: list[str] = []
    revocados: list[int] = []

    def revocar_y_sostener(today: date) -> int:
        cantidad = real(today)
        revocados.append(int(cantidad))
        candado_tomado.set()
        if not confirmar.wait(timeout=20):
            raise TimeoutError("la asignación no mostró la espera del candado")
        return cantidad

    monkeypatch.setattr(
        sync_mod,
        "_revoke_obsolete_reinspeccion_notificacion_iniciadores",
        revocar_y_sostener,
    )

    def sincronizar() -> None:
        try:
            with app.app_context():
                sync_mod.sync_iniciadores_reinspeccion_notificacion(actor_user_id=actor_user_id)
                db.session.remove()
        except Exception as exc:
            errores.append(repr(exc))
            confirmar.set()

    def asignar() -> None:
        try:
            with app.app_context():
                if not candado_tomado.wait(timeout=15):
                    raise TimeoutError("el sync no llegó a tomar el candado")
                try:
                    assign_iniciadores_to_grupo(
                        ruta_id=ruta_id,
                        grupo_id=grupo_id,
                        iniciador_ids=[iniciador_id],
                        actor_user_id=actor_user_id,
                    )
                    errores.append("la asignación no fue rechazada")
                except RuntimeError as exc:
                    texto = str(exc)
                    if "no está en estado PENDIENTE" in texto:
                        rechazos.append(texto)
                    else:
                        errores.append(repr(exc))
                    db.session.rollback()
                db.session.remove()
        except Exception as exc:
            errores.append(repr(exc))

    hilo_sync = threading.Thread(target=sincronizar)
    hilo_asigna = threading.Thread(target=asignar)
    try:
        hilo_sync.start()
        assert candado_tomado.wait(timeout=15)
        hilo_asigna.start()
        esperas = _esperar_candado_de_asignacion()
        confirmar.set()
        hilo_sync.join(20)
        hilo_asigna.join(20)
    finally:
        confirmar.set()

    foto = _leer(iniciador_id)
    assert errores == [], errores
    assert not hilo_sync.is_alive() and not hilo_asigna.is_alive()
    assert esperas >= 1
    assert revocados == [1]
    assert len(rechazos) == 1
    assert foto["estado"] == "ANULADO"
    assert foto["motivo"] == _MOTIVO
    assert foto["items"] == 0


def _leer_por_calle(calle: str) -> dict:
    db.session.rollback()
    with db.engine.connect() as conn:
        fila = conn.execute(
            text(
                """
                SELECT i.id
                FROM iniciador_ruta i
                JOIN domicilio d ON d.id = i.domicilio_id
                WHERE d.calle = :calle
                """
            ),
            {"calle": calle},
        ).one()
    return _leer(int(fila[0]))
