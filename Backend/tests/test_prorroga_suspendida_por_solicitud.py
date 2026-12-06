"""Una solicitud vigente suspende las prórrogas sin borrar sus días."""

from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import text

from app.database import db
from app.domains.actuaciones.services.expediente_completion_service import (
    complete_expediente_from_actuacion,
)
from app.domains.actuaciones.services.notificacion_iniciador_service import (
    list_reinspeccion_notificacion_operativas,
)
from app.domains.actuaciones.services.notificacion_plazo_expediente_edit_service import (
    delete_notificacion_prorroga_expediente,
    evaluar_notificacion_edicion_permisos,
    update_notificacion_prorroga_expediente,
)
from app.domains.actuaciones.services.notificacion_prorroga_expedientes_service import (
    list_notificacion_prorroga_expedientes_for_actuacion,
)
from app.domains.actuaciones.services.notificacion_solicitud_inspeccion_service import (
    anular_solicitud_inspeccion,
    registrar_solicitud_inspeccion,
)
from app.domains.actuaciones.utils.solicitud_inspeccion_sql import MSG_PRORROGAS_SUSPENDIDAS
from app.domains.usuarios.mail import mailer
from app.models import Expediente, IniciadorRuta, Notificacion, RutaItem
from tests.helpers.service_actor import jwt_request_context
from tests.test_notificacion_solicitud_inspeccion import _limpiar, _notificacion, _num


@pytest.fixture(autouse=True)
def _correo_aislado(monkeypatch: pytest.MonkeyPatch) -> None:
    """Estas pruebas no envían correo."""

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


def test_prorroga_30_editada_a_60_se_suspende_y_vuelve_a_regir(
    app, client, auth_headers, actor_user_id: int, monkeypatch: pytest.MonkeyPatch
):
    """
    Prórroga de 30, corrección a 60, solicitud, bloqueo y anulación.

    Al anular, el plazo que rige es el de 60 días y la reinspección anticipada se retira.
    """
    monkeypatch.setattr(
        "app.domains.actuaciones.services.expediente_completion_service.revoke_reinspeccion_notificacion_iniciadores_obsoletos",
        lambda **_kwargs: 0,
    )
    monkeypatch.setattr(
        "app.domains.actuaciones.services.notificacion_plazo_expediente_edit_service.revoke_reinspeccion_notificacion_iniciadores_obsoletos",
        lambda **_kwargs: 0,
    )
    noti_ids: list[int] = []
    with jwt_request_context(app, actor_user_id):
        try:
            _exigir_digitaliza_test()
            act, noti = _notificacion("Zzsusp", vence=None, fecha_notificacion=date.today())
            db.session.commit()
            noti_ids.append(int(noti.id))
            aid = int(act.id)

            complete_expediente_from_actuacion(
                aid,
                {
                    "expediente_numero": _num(),
                    "fecha_expediente": date.today(),
                    "prorroga_dias": 30,
                    "source_type": "NOTIFICACION",
                },
            )
            noti = db.session.get(Notificacion, noti_ids[0])
            assert noti is not None
            assert int(noti.prorroga_dias or 0) == 30
            vencimiento_30 = noti.fecha_vencimiento
            ex = (
                Expediente.query.filter_by(
                    notificacion_id=noti.id,
                    tipo_expediente="PRORROGA_NOTIFICACION",
                )
                .filter(Expediente.deleted_at.is_(None))
                .one()
            )
            assert int(ex.prorroga_dias_otorgados or 0) == 30

            update_notificacion_prorroga_expediente(
                aid,
                int(ex.id),
                numero_expediente=_num(),
                fecha_expediente=date.today(),
                plazo_otorgado=60,
            )
            db.session.refresh(noti)
            db.session.refresh(ex)
            assert int(noti.prorroga_dias or 0) == 60
            assert int(ex.prorroga_dias_otorgados or 0) == 60
            vencimiento_60 = noti.fecha_vencimiento
            assert vencimiento_60 is not None and vencimiento_60 != vencimiento_30
            assert vencimiento_60 > date.today()

            registrar_solicitud_inspeccion(act, _num(), date.today(), "2026")
            db.session.refresh(noti)
            db.session.refresh(ex)
            assert noti.fecha_vencimiento == vencimiento_60
            assert int(noti.prorroga_dias or 0) == 60
            assert int(ex.prorroga_dias_otorgados or 0) == 60
            assert ex.deleted_at is None

            en_bandeja = [
                row
                for row in list_reinspeccion_notificacion_operativas(calle_q="Zzsusp")
                if int(row.id) == aid
            ]
            assert len(en_bandeja) == 1
            iniciadores = (
                IniciadorRuta.query.filter(
                    IniciadorRuta.notificacion_id == noti.id,
                    IniciadorRuta.tipo_iniciador == "REINSPECCION_NOTIFICACION",
                    IniciadorRuta.deleted_at.is_(None),
                    IniciadorRuta.estado_iniciador.notin_(
                        ("ANULADO", "CERRADO", "CERRADO_NO_EXISTE_LOCAL")
                    ),
                )
                .all()
            )
            assert len(iniciadores) == 1
            assert iniciadores[0].estado_iniciador == "PENDIENTE"
            assert (
                RutaItem.query.filter(
                    RutaItem.iniciador_ruta_id == iniciadores[0].id,
                    RutaItem.deleted_at.is_(None),
                ).count()
                == 0
            )

            permisos = evaluar_notificacion_edicion_permisos(act)
            assert permisos["puede_editar_expediente_prorroga"] is False
            assert permisos["puede_eliminar_expediente_prorroga"] is False
            assert permisos["prorrogas_suspendidas"] is True
            listado = list_notificacion_prorroga_expedientes_for_actuacion(aid)
            assert listado["plazo_notificacion"]["prorrogas_suspendidas"] is True
            assert listado["plazo_notificacion"]["fecha_vencimiento"] == vencimiento_60.isoformat()
            assert listado["plazo_notificacion"]["prorroga_total_dias"] == 60
            prorroga_item = next(
                item for item in listado["items"] if item["tipo_expediente"] == "PRORROGA_NOTIFICACION"
            )
            assert prorroga_item["plazo_otorgado"] == 60
            assert prorroga_item["puede_editar"] is False
            assert prorroga_item["puede_eliminar"] is False

            with pytest.raises(ValueError, match="suspendidas"):
                update_notificacion_prorroga_expediente(
                    aid,
                    int(ex.id),
                    numero_expediente=_num(),
                    fecha_expediente=date.today(),
                    plazo_otorgado=90,
                )
            resp_edit = client.patch(
                f"/actuaciones/{aid}/notificacion/expedientes-prorroga/{ex.id}",
                headers=auth_headers,
                json={
                    "numero_expediente": _num(),
                    "fecha_expediente": date.today().isoformat(),
                    "plazo_otorgado": 90,
                },
            )
            assert resp_edit.status_code == 400
            assert "suspendidas" in (resp_edit.get_json() or {}).get("detail", "")
            resp_del = client.delete(
                f"/actuaciones/{aid}/notificacion/expedientes-prorroga/{ex.id}",
                headers=auth_headers,
            )
            assert resp_del.status_code == 400
            with pytest.raises(ValueError, match="suspendidas"):
                delete_notificacion_prorroga_expediente(aid, int(ex.id))
            with pytest.raises(ValueError, match="suspendidas"):
                complete_expediente_from_actuacion(
                    aid,
                    {
                        "expediente_numero": _num(),
                        "fecha_expediente": date.today(),
                        "prorroga_dias": 5,
                        "source_type": "NOTIFICACION",
                    },
                )
            db.session.refresh(ex)
            db.session.refresh(noti)
            assert int(ex.prorroga_dias_otorgados or 0) == 60
            assert ex.deleted_at is None
            assert noti.fecha_vencimiento == vencimiento_60

            solicitud = next(
                item for item in listado["items"] if item["tipo_expediente"] == "SOLICITUD_INSPECCION"
            )
            anulada = anular_solicitud_inspeccion(aid, int(solicitud["id"]))
            db.session.refresh(noti)
            db.session.refresh(ex)
            assert noti.fecha_vencimiento == vencimiento_60
            assert int(noti.prorroga_dias or 0) == 60
            assert int(ex.prorroga_dias_otorgados or 0) == 60
            assert ex.deleted_at is None
            assert anulada["plazo_notificacion"]["prorroga_total_dias"] == 60
            assert anulada["plazo_notificacion"]["fecha_vencimiento"] == vencimiento_60.isoformat()
            assert anulada["habilitacion_anticipada_retirada"] is True
            assert (
                list_reinspeccion_notificacion_operativas(calle_q="Zzsusp") == []
                or all(int(row.id) != aid for row in list_reinspeccion_notificacion_operativas(calle_q="Zzsusp"))
            )
            assert (
                IniciadorRuta.query.filter(
                    IniciadorRuta.notificacion_id == noti.id,
                    IniciadorRuta.tipo_iniciador == "REINSPECCION_NOTIFICACION",
                    IniciadorRuta.deleted_at.is_(None),
                    IniciadorRuta.estado_iniciador.notin_(
                        ("ANULADO", "CERRADO", "CERRADO_NO_EXISTE_LOCAL")
                    ),
                ).count()
                == 0
            )
            assert MSG_PRORROGAS_SUSPENDIDAS
        finally:
            _limpiar(noti_ids, [])
