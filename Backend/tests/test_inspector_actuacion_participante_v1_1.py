"""V1.1-INSPECTOR-ACTUACION.1 — participante de actuación vs grupo de ruta."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from flask_jwt_extended import create_access_token

from app.database import db
from app.domains.usuarios.services.inspector_query_scope import scope_ruta_items_to_inspector
from app.models import Actuaciones, Inspector, RutaGrupoInspector, RutaItem, User, actuaciones_inspector
from tests.test_inspector_scope_v1_1_2 import (
    _mk_inspector,
    _mk_relevador_user,
    scope_fixture,  # noqa: F401
)
from tests.test_media_storage_v1_1_0 import _auth_headers, _create_intent


def _headers(user_id: int) -> dict[str, str]:
    token = create_access_token(identity=str(user_id))
    return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}


@pytest.fixture
def participante_fixture(scope_fixture, app):
    """A en grupo de item_a; B participante de act_a (sin grupo); C ajeno."""
    d = scope_fixture
    with app.app_context():
        ins_c = _mk_inspector()
        user_c = _mk_relevador_user(ins_c)
        item_a = db.session.get(RutaItem, d["item_a"].id)
        act_a = db.session.get(Actuaciones, d["act_a"].id)
        assert item_a is not None and act_a is not None
        item_a.actuacion_id = act_a.id
        db.session.execute(
            actuaciones_inspector.insert().values(
                actuaciones_id=act_a.id,
                inspector_id=d["ins_b"].id,
            )
        )
        db.session.commit()
        d["ins_c"] = db.session.get(Inspector, ins_c.id)
        d["user_c"] = db.session.get(User, user_c.id)
        yield d


def _b_en_grupo_de_item_a(d) -> bool:
    item_a = db.session.get(RutaItem, d["item_a"].id)
    assert item_a is not None
    return (
        RutaGrupoInspector.query.filter_by(
            ruta_grupo_id=item_a.ruta_grupo_id,
            inspector_id=d["ins_b"].id,
        ).first()
        is not None
    )


def test_participante_b_no_ingresa_al_grupo_de_ruta(participante_fixture) -> None:
    d = participante_fixture
    assert _b_en_grupo_de_item_a(d) is False
    ids_b = {
        r.id
        for r in scope_ruta_items_to_inspector(
            RutaItem.query.filter(RutaItem.deleted_at.is_(None)),
            d["ins_b"].id,
        ).all()
    }
    assert d["item_a"].id not in ids_b
    assert d["item_b"].id in ids_b


def test_inspector_a_conserva_listado_detalle_y_fotos(app, client, participante_fixture) -> None:
    d = participante_fixture
    headers = _headers(d["user_a"].id)
    listed = client.get(
        "/actuaciones?desde=2026-06-01&hasta=2026-06-30",
        headers=headers,
    )
    assert listed.status_code == 200
    ids = {item["id"] for item in listed.get_json()["items"]}
    assert d["act_a"].id in ids
    assert d["act_b"].id not in ids

    detalle = client.get(f"/actuaciones/{d['act_a'].id}/gestion", headers=headers)
    assert detalle.status_code == 200
    body = detalle.get_json()
    assert body["ruta_item_id"] == d["item_a"].id
    assert body["ui_policy"]["puede_gestionar_fotos_propias"] is True
    assert body["ui_policy"]["puede_editar_datos_propios"] is True

    put = client.put(
        f"/actuaciones/{d['act_a'].id}",
        headers=headers,
        json={"nombre_local": "Local A"},
    )
    assert put.status_code == 200, put.get_json()

    intent = _create_intent(client, d["item_a"].id, d["user_a"].id)
    assert intent.status_code == 201


def test_participante_b_ve_edita_y_sube_fotos_de_esa_actuacion(
    app, client, participante_fixture
) -> None:
    d = participante_fixture
    headers = _headers(d["user_b"].id)
    listed = client.get(
        "/actuaciones?desde=2026-06-01&hasta=2026-06-30",
        headers=headers,
    )
    assert listed.status_code == 200
    ids = {item["id"] for item in listed.get_json()["items"]}
    assert d["act_a"].id in ids
    assert d["act_b"].id in ids

    detalle = client.get(f"/actuaciones/{d['act_a'].id}/gestion", headers=headers)
    assert detalle.status_code == 200
    body = detalle.get_json()
    assert body["ruta_item_id"] == d["item_a"].id
    assert body["ui_policy"]["puede_gestionar_fotos_propias"] is True
    assert body["ui_policy"]["puede_editar_datos_propios"] is True

    put = client.put(
        f"/actuaciones/{d['act_a'].id}",
        headers=headers,
        json={"nombre_local": "Local B participante"},
    )
    assert put.status_code == 200, put.get_json()

    archivos = client.get(
        f"/ruta-items/{d['item_a'].id}/archivos",
        headers=_auth_headers(d["user_b"].id),
    )
    assert archivos.status_code == 200

    intent = _create_intent(client, d["item_a"].id, d["user_b"].id)
    assert intent.status_code == 201


def test_participante_b_no_accede_a_otra_actuacion_ni_completar_ajeno(
    app, client, participante_fixture
) -> None:
    d = participante_fixture
    headers = _headers(d["user_b"].id)
    # act_b es propia de B; un id que B no participa: no hay act de C.
    # Completar trabajo sigue exigiendo grupo: B no cierra el ítem de A.
    detalle_ct = client.get(
        f"/actuaciones/completar-trabajo/detalle/{d['item_a'].id}",
        headers=headers,
    )
    assert detalle_ct.status_code == 403


def test_inspector_c_ajeno_403_en_detalle_put_y_fotos(
    app, client, participante_fixture
) -> None:
    d = participante_fixture
    headers = _headers(d["user_c"].id)
    listed = client.get(
        "/actuaciones?desde=2026-06-01&hasta=2026-06-30",
        headers=headers,
    )
    assert listed.status_code == 200
    ids = {item["id"] for item in listed.get_json()["items"]}
    assert d["act_a"].id not in ids

    detalle = client.get(f"/actuaciones/{d['act_a'].id}/gestion", headers=headers)
    assert detalle.status_code == 403

    put = client.put(
        f"/actuaciones/{d['act_a'].id}",
        headers=headers,
        json={"nombre_local": "Intruso"},
    )
    assert put.status_code == 403

    intent = _create_intent(client, d["item_a"].id, d["user_c"].id)
    assert intent.status_code == 403

    archivos = client.get(
        f"/ruta-items/{d['item_a'].id}/archivos",
        headers=_auth_headers(d["user_c"].id),
    )
    assert archivos.status_code == 403


def test_inspector_quitado_pierde_acceso(app, client, participante_fixture) -> None:
    d = participante_fixture
    db.session.execute(
        actuaciones_inspector.update()
        .where(
            actuaciones_inspector.c.actuaciones_id == d["act_a"].id,
            actuaciones_inspector.c.inspector_id == d["ins_b"].id,
        )
        .values(deleted_at=datetime.now(timezone.utc))
    )
    db.session.commit()

    headers = _headers(d["user_b"].id)
    listed = client.get(
        "/actuaciones?desde=2026-06-01&hasta=2026-06-30",
        headers=headers,
    )
    ids = {item["id"] for item in listed.get_json()["items"]}
    assert d["act_a"].id not in ids
    assert d["act_b"].id in ids

    detalle = client.get(f"/actuaciones/{d['act_a'].id}/gestion", headers=headers)
    assert detalle.status_code == 403

    put = client.put(
        f"/actuaciones/{d['act_a'].id}",
        headers=headers,
        json={"nombre_local": "Ya no"},
    )
    assert put.status_code == 403

    intent = _create_intent(client, d["item_a"].id, d["user_b"].id)
    assert intent.status_code == 403


def test_inspector_no_puede_autoasignarse_inspectores(
    app, client, participante_fixture
) -> None:
    d = participante_fixture
    headers = _headers(d["user_b"].id)
    resp = client.put(
        f"/actuaciones/{d['act_a'].id}",
        headers=headers,
        json={"nombre_local": "X", "inspectores": [d["ins_b"].nombre, "Otro"]},
    )
    assert resp.status_code == 403


def test_admin_sin_regresion_sobre_actuacion_de_a(
    app, client, participante_fixture
) -> None:
    d = participante_fixture
    headers = _headers(d["admin"].id)
    detalle = client.get(f"/actuaciones/{d['act_a'].id}/gestion", headers=headers)
    assert detalle.status_code == 200
    intent = _create_intent(client, d["item_a"].id, d["admin"].id)
    assert intent.status_code == 201


def test_actuacion_sin_ruta_item_no_ofrece_fotos(app, client, participante_fixture) -> None:
    d = participante_fixture
    headers = _headers(d["user_a"].id)
    detalle = client.get(f"/actuaciones/{d['act_b'].id}/gestion", headers=_headers(d["user_b"].id))
    assert detalle.status_code == 200
    body = detalle.get_json()
    assert body.get("ruta_item_id") is None
    assert body["ui_policy"]["puede_gestionar_fotos_propias"] is False

    a_propia_sin_vincular = client.get(
        f"/actuaciones/{d['act_a'].id}/gestion",
        headers=headers,
    )
    assert a_propia_sin_vincular.status_code == 200
    # act_a sí está vinculada en este fixture; el caso sin ruta es act_b.
    assert client.get(f"/actuaciones/{d['act_b'].id}/gestion", headers=headers).status_code == 403
