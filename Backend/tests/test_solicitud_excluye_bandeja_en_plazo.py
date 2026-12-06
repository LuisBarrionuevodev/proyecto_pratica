"""Solicitud vigente: una sola bandeja, Pendiente reinspección."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from sqlalchemy import text

from app.database import db
from app.domains.actuaciones.schemas.pendientes_filters import ActuacionesPendientesFilters
from app.domains.actuaciones.services.expediente_completion_service import (
    complete_expediente_from_actuacion,
)
from app.domains.actuaciones.services.notificacion_iniciador_service import (
    list_reinspeccion_notificacion_operativas,
)
from app.domains.actuaciones.services.notificacion_solicitud_inspeccion_service import (
    anular_solicitud_inspeccion,
    registrar_solicitud_inspeccion,
)
from app.domains.actuaciones.services.pendientes_service import get_pendientes_expediente
from app.domains.usuarios.mail import mailer
from app.models import IniciadorRuta, Notificacion, RutaPoolDia
from app.shared.utils.business_days_ar import contar_dias_habiles_inclusive
from tests.helpers.service_actor import jwt_request_context
from tests.test_notificacion_solicitud_inspeccion import _bloqueantes, _limpiar, _notificacion, _num


@pytest.fixture(autouse=True)
def _correo_aislado(monkeypatch: pytest.MonkeyPatch) -> None:
    def _prohibido(*_args, **_kwargs):
        raise AssertionError("correo bloqueado")

    monkeypatch.setattr(mailer, "send_email", _prohibido)
    monkeypatch.setattr(mailer, "_send_email_smtp", _prohibido)
    monkeypatch.setattr(mailer, "_send_email_mailjet", _prohibido)
    monkeypatch.setattr(
        "app.domains.actuaciones.services.expediente_completion_service.revoke_reinspeccion_notificacion_iniciadores_obsoletos",
        lambda **_kwargs: 0,
    )


def _exigir_digitaliza_test() -> None:
    url = db.engine.url
    nombre = db.session.execute(text("SELECT DATABASE()")).scalar()
    assert url.host in {"127.0.0.1", "localhost"}
    assert url.database == "digitaliza_test"
    assert nombre == "digitaliza_test"


def _ids(calle: str, plazo: str) -> set[int]:
    filtros = ActuacionesPendientesFilters(
        source_type="notificacion",
        omitir_rango_fecha=True,
        plazo_slice=plazo,
        calle_q=calle,
    )
    return {int(row.id) for row in get_pendientes_expediente(filtros)}


def _en_reinspeccion(act_id: int, calle: str) -> bool:
    return any(int(row.id) == int(act_id) for row in list_reinspeccion_notificacion_operativas(calle_q=calle))


def _fecha_por_vencer() -> date:
    candidato = date.today()
    for _ in range(21):
        dias = contar_dias_habiles_inclusive(date.today(), candidato)
        if candidato > date.today() and 1 <= dias <= 4:
            return candidato
        candidato += timedelta(days=1)
    raise AssertionError("no hubo una fecha en la ventana Por vencer")


def test_con_prorroga_vigente_solo_queda_en_reinspeccion(app, actor_user_id: int):
    _exigir_digitaliza_test()
    calle = "Zzbandp"
    noti_ids: list[int] = []
    with jwt_request_context(app, actor_user_id):
        try:
            act, noti = _notificacion(calle, vence=None, fecha_notificacion=date.today())
            db.session.commit()
            noti_ids.append(int(noti.id))
            complete_expediente_from_actuacion(
                act.id,
                {
                    "expediente_numero": _num(),
                    "fecha_expediente": date.today(),
                    "prorroga_dias": 60,
                    "source_type": "NOTIFICACION",
                },
            )
            noti = db.session.get(Notificacion, noti_ids[0])
            vencimiento = noti.fecha_vencimiento
            dias = int(noti.prorroga_dias or 0)
            assert act.id in _ids(calle, "en_plazo")
            alta = registrar_solicitud_inspeccion(act, _num(), date.today(), "2026")
            db.session.refresh(noti)
            assert noti.fecha_vencimiento == vencimiento
            assert int(noti.prorroga_dias or 0) == dias == 60
            assert len(_bloqueantes(noti.id)) == 1
            assert _bloqueantes(noti.id)[0].estado_iniciador == "PENDIENTE"
            assert act.id not in _ids(calle, "en_plazo")
            assert act.id not in _ids(calle, "por_vencer")
            assert _en_reinspeccion(act.id, calle)
            anular_solicitud_inspeccion(act.id, alta["expediente"].id)
            db.session.refresh(noti)
            assert noti.fecha_vencimiento == vencimiento
            assert int(noti.prorroga_dias or 0) == 60
            assert _bloqueantes(noti.id) == []
            assert act.id in _ids(calle, "en_plazo")
            assert not _en_reinspeccion(act.id, calle)
        finally:
            _limpiar(noti_ids, [])


def test_sin_prorroga_por_vencer_vuelve_a_esa_bandeja(app, actor_user_id: int):
    _exigir_digitaliza_test()
    calle = "Zzbandv"
    noti_ids: list[int] = []
    with jwt_request_context(app, actor_user_id):
        try:
            act, noti = _notificacion(calle, vence=_fecha_por_vencer(), fecha_notificacion=date.today())
            db.session.commit()
            noti_ids.append(int(noti.id))
            assert act.id in _ids(calle, "por_vencer")
            assert act.id not in _ids(calle, "en_plazo")
            alta = registrar_solicitud_inspeccion(act, _num(), date.today(), "2026")
            assert len(_bloqueantes(noti.id)) == 1
            assert act.id not in _ids(calle, "en_plazo")
            assert act.id not in _ids(calle, "por_vencer")
            assert _en_reinspeccion(act.id, calle)
            anular_solicitud_inspeccion(act.id, alta["expediente"].id)
            assert _bloqueantes(noti.id) == []
            assert act.id in _ids(calle, "por_vencer")
            assert act.id not in _ids(calle, "en_plazo")
            assert not _en_reinspeccion(act.id, calle)
        finally:
            _limpiar(noti_ids, [])


def test_anular_despues_del_vencimiento_sigue_en_reinspeccion(app, actor_user_id: int):
    _exigir_digitaliza_test()
    calle = "Zzbandf"
    noti_ids: list[int] = []
    with jwt_request_context(app, actor_user_id):
        try:
            act, noti = _notificacion(calle, vence=date.today() - timedelta(days=1))
            db.session.commit()
            noti_ids.append(int(noti.id))
            alta = registrar_solicitud_inspeccion(act, _num(), date.today(), "2026")
            assert len(_bloqueantes(noti.id)) == 1
            assert act.id not in _ids(calle, "en_plazo")
            assert act.id not in _ids(calle, "por_vencer")
            assert _en_reinspeccion(act.id, calle)
            anular_solicitud_inspeccion(act.id, alta["expediente"].id)
            assert len(_bloqueantes(noti.id)) == 1
            assert _bloqueantes(noti.id)[0].estado_iniciador == "PENDIENTE"
            assert _en_reinspeccion(act.id, calle)
            assert act.id not in _ids(calle, "en_plazo")
            assert act.id not in _ids(calle, "por_vencer")
        finally:
            _limpiar(noti_ids, [])


def test_pool_no_duplica_ni_devuelve_a_en_plazo(app, actor_user_id: int):
    _exigir_digitaliza_test()
    calle = "Zzbandr"
    noti_ids: list[int] = []
    with jwt_request_context(app, actor_user_id):
        try:
            act, noti = _notificacion(calle, vence=None, fecha_notificacion=date.today())
            db.session.commit()
            noti_ids.append(int(noti.id))
            alta = registrar_solicitud_inspeccion(act, _num(), date.today(), "2026")
            iniciador = _bloqueantes(noti.id)[0]
            pool = RutaPoolDia(
                fecha=date.today(),
                usuario_id=actor_user_id,
                origen_tipo="INICIADOR",
                iniciador_ruta_id=iniciador.id,
                domicilio_id=act.domicilio_id,
                estado="EN_POOL",
            )
            db.session.add(pool)
            db.session.commit()
            assert len(_bloqueantes(noti.id)) == 1
            assert act.id not in _ids(calle, "en_plazo")
            assert _en_reinspeccion(act.id, calle)
            with pytest.raises(RuntimeError, match="pool"):
                anular_solicitud_inspeccion(act.id, alta["expediente"].id)
            assert len(_bloqueantes(noti.id)) == 1
            assert _bloqueantes(noti.id)[0].id == iniciador.id
            assert act.id not in _ids(calle, "en_plazo")
            assert (
                IniciadorRuta.query.filter(IniciadorRuta.notificacion_id == noti.id).count() == 1
            )
        finally:
            _limpiar(noti_ids, [])
