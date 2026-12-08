"""JWT guard: mutaciones (fase 1) y lecturas PR-A exigen Bearer; login público."""


def test_post_actuaciones_sin_jwt_401(client):
    resp = client.post("/actuaciones/", json={})
    assert resp.status_code == 401
    body = resp.get_json()
    assert body is not None
    assert "detail" in body


def test_post_actuaciones_con_jwt_no_es_401_por_auth(client, auth_headers):
    """Puede fallar por validación/negocio, pero no por guard de fase 1."""
    resp = client.post("/actuaciones/", json={}, headers=auth_headers)
    assert resp.status_code != 401


def test_get_actuaciones_sin_jwt_401_pr_a(client):
    resp = client.get("/actuaciones/")
    assert resp.status_code == 401
    assert "detail" in (resp.get_json() or {})


def test_get_actuaciones_con_jwt_no_401_por_auth(client, auth_headers):
    resp = client.get("/actuaciones/", headers=auth_headers)
    assert resp.status_code != 401


def test_get_denuncias_sin_jwt_401_pr_a(client):
    resp = client.get("/api/denuncias")
    assert resp.status_code == 401


def test_get_rutas_trabajo_sin_jwt_401_pr_a(client):
    resp = client.get("/rutas-trabajo/1")
    assert resp.status_code == 401


def test_get_relevamientos_sin_jwt_401_pr_b(client):
    resp = client.get("/relevamientos/")
    assert resp.status_code == 401
    assert "detail" in (resp.get_json() or {})


def test_get_map_puntos_sin_jwt_401_pr_c1(client):
    resp = client.get("/map/puntos")
    assert resp.status_code == 401


def test_get_map_osm_static_sin_jwt_401_pr_c1(client):
    resp = client.get("/map/osm-static?center=-26.8,-65.2&zoom=13&size=520x280")
    assert resp.status_code == 401


def test_get_api_map_pendientes_sin_jwt_401_pr_c1(client):
    resp = client.get("/api/map/pendientes")
    assert resp.status_code == 401


def test_get_map_operativo_pendientes_sin_jwt_401_pr_c1(client):
    resp = client.get("/map/operativo/pendientes")
    assert resp.status_code == 401


def test_get_map_operativo_realizados_sin_jwt_401_pr_c1(client):
    resp = client.get("/map/operativo/realizados")
    assert resp.status_code == 401


def test_get_geo_pending_sin_jwt_401_pr_c1(client):
    resp = client.get("/geo/pending")
    assert resp.status_code == 401


def test_get_geolocalizacion_calles_catalogo_sin_jwt_401_pr_c1(client):
    resp = client.get("/geolocalizacion/calles/catalogo")
    assert resp.status_code == 401


def test_get_grid_catalogs_inspectores_sin_jwt_401_pr_c2(client):
    resp = client.get("/grid/catalogs/inspectores")
    assert resp.status_code == 401
    assert "detail" in (resp.get_json() or {})


def test_get_grid_catalogs_inspectores_con_jwt_no_401_por_auth(client, auth_headers):
    resp = client.get("/grid/catalogs/inspectores", headers=auth_headers)
    assert resp.status_code != 401


def test_post_grid_start_sin_jwt_no_lo_pide_pr_c2(client):
    """PR-C2 solo cubre GET catálogos; start batch sigue sin JWT en fase 1."""
    resp = client.post("/grid/start", json={"kind": "actuaciones"})
    assert resp.status_code != 401


def test_get_relevamientos_con_jwt_no_401_por_auth(client, auth_headers):
    # Rango explícito: el default “mes actual” del schema puede fallar en último día del mes (bug conocido).
    resp = client.get(
        "/relevamientos/?desde=2026-01-01&hasta=2026-01-31",
        headers=auth_headers,
    )
    assert resp.status_code != 401


def test_login_publico_sin_jwt(client):
    resp = client.post("/api/auth/login", json={"username": "x", "password": "y"})
    assert resp.status_code != 401


def test_post_guardar_nomenclatura_sin_jwt_401(client):
    resp = client.post("/geolocalizacion/calles/guardar-nomenclatura/1", json={})
    assert resp.status_code == 401


def test_post_declarar_sin_expediente_sin_jwt_401(client):
    resp = client.post("/actuaciones/1/comprobacion/declarar-sin-expediente-envio")
    assert resp.status_code == 401
    assert "detail" in (resp.get_json() or {})


def test_mutaciones_cierre_administrativo_sin_jwt_401(client):
    """El cierre no puede llegar al servicio sin verificar el Bearer."""
    rutas = (
        ("post", "/actuaciones/1/notificacion/cierre-administrativo"),
        ("patch", "/actuaciones/1/notificacion/cierre-administrativo"),
        ("post", "/actuaciones/1/notificacion/cierre-administrativo/anular"),
        ("post", "/actuaciones/1/notificacion/cierre-administrativo/desvincular-expediente"),
    )
    for method, path in rutas:
        resp = getattr(client, method)(path, json={"motivo": "DOCUMENTACION_PRESENTADA"})
        assert resp.status_code == 401
        assert "detail" in (resp.get_json() or {})


def test_post_cierre_administrativo_con_jwt_no_es_401(client, auth_headers):
    """Con Bearer, una actuación inexistente es 404 y no un rechazo de identidad."""
    resp = client.post(
        "/actuaciones/999999/notificacion/cierre-administrativo",
        json={"motivo": "DOCUMENTACION_PRESENTADA"},
        headers=auth_headers,
    )
    assert resp.status_code == 404
    assert resp.get_json()["detail"] != "Usuario no autorizado."


def test_mutaciones_prorroga_expediente_sin_jwt_401(client):
    """Editar o borrar prórroga exige Bearer: el iniciador de reinspección se audita con el JWT."""
    rutas = (
        ("patch", "/actuaciones/1/notificacion/expedientes-prorroga/1"),
        ("delete", "/actuaciones/1/notificacion/expedientes-prorroga/1"),
    )
    for method, path in rutas:
        resp = getattr(client, method)(path, json={"plazo_otorgado": 1})
        assert resp.status_code == 401
        assert "detail" in (resp.get_json() or {})


def test_patch_prorroga_expediente_con_jwt_no_es_usuario_no_autorizado(client, auth_headers):
    """Con Bearer, una actuación inexistente no se confunde con identidad inválida."""
    resp = client.patch(
        "/actuaciones/999999/notificacion/expedientes-prorroga/1",
        json={
            "numero_expediente": "000001",
            "fecha_expediente": "2026-03-08",
            "plazo_otorgado": 4,
        },
        headers=auth_headers,
    )
    assert resp.status_code == 404
    assert resp.get_json()["detail"] != "Usuario no autorizado."
