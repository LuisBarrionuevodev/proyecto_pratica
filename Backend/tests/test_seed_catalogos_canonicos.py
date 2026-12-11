"""Tests CATALOGOS-PREDEPLOY.3 — seed canónico de catálogos."""

from __future__ import annotations

import csv
import os
from pathlib import Path

import pytest

from app.domains.catalogos.canonical.normalize import normalize_ai_ci_identity
from app.domains.catalogos.canonical.juzgados import JUZGADOS_CANONICOS
from app.domains.catalogos.canonical.items_inspeccion import ITEMS_INSPECCION_CANONICOS
from app.domains.catalogos.canonical.manifest import CATALOG_VERSION, EXPECTED_COUNTS
from app.domains.catalogos.canonical.relevadores import RELEVADORES_CANONICOS
from app.domains.catalogos.canonical.rubros import RUBROS_CANONICOS
from app.domains.catalogos.seeds.seed_canonical_service import (
    CALLES_CANONICAS_CSV,
    canonical_names_contain_qa,
    run_canonical_catalog_seed,
)
from app.domains.catalogos.seeds.validate_canonical import validate_canonical_catalogs
from app.models import JuzgadoCatalogo, Rubro

BACKEND_ROOT = Path(__file__).resolve().parents[1]


def test_i_manifest_rubros_count():
    assert len(RUBROS_CANONICOS) == EXPECTED_COUNTS["rubros"]


def test_rubros_canonicos_identidades_unicas_y_sangucheria():
    from collections import Counter

    from app.domains.catalogos.canonical.normalize import normalize_ai_ci_identity

    keys = [normalize_ai_ci_identity(n) for n in RUBROS_CANONICOS]
    dupes = [k for k, c in Counter(keys).items() if c > 1]
    assert dupes == []
    assert sum(1 for n in RUBROS_CANONICOS if n == "Sanguchería") == 1
    assert "Sandwichería de miga" in RUBROS_CANONICOS
    assert normalize_ai_ci_identity("Sanguchería") != normalize_ai_ci_identity(
        "Sandwichería de miga"
    )


def test_rubros_canonicos_incluye_alimenticios_nuevos():
    nuevos = (
        "Pizzería",
        "Hamburguesería",
        "Lomitería",
        "Casa de comidas rápidas",
        "Casa de comidas para llevar",
        "Servicio de catering",
        "Salón de fiestas con servicio gastronómico",
        "Puesto de comida / food truck",
        "Sandwichería de miga",
        "Pastelería / repostería",
        "Golosinería",
        "Fábrica de pastas",
        "Venta de pastas",
        "Elaboración de productos regionales",
        "Elaboración de salsas y conservas",
        "Fábrica de hielo",
        "Elaboración de productos sin gluten",
        "Quesería",
        "Lácteos",
        "Venta de frutos secos",
        "Venta de especias y condimentos",
        "Venta de productos congelados",
        "Pescados y mariscos",
        "Venta de productos regionales",
        "Venta de productos a granel",
        "Depósito de alimentos",
        "Distribuidora de bebidas",
        "Comedor escolar",
        "Comedor institucional",
        "Cocina de hotel",
        "Cocina de sanatorio u hospital",
    )
    for nombre in nuevos:
        assert nombre in RUBROS_CANONICOS


def test_rubros_canonicos_incluye_v1_1_ux(app):
    nuevos = (
        "Hotel",
        "Chacinados",
        "Huevería",
        "Bebidas",
        "Ventas por mayor",
        "Parrillada",
        "Forrajería",
        "Achuras",
    )
    for nombre in nuevos:
        assert nombre in RUBROS_CANONICOS


def test_seed_rubros_nuevos_idempotente(app):
    from app.database import db

    with app.app_context():
        run_canonical_catalog_seed(db.session, dry_run=False)
        ids = {normalize_ai_ci_identity(r.nombre) for r in Rubro.query.all()}
        for nombre in ("Hotel", "Huevería", "Achuras"):
            assert normalize_ai_ci_identity(nombre) in ids
        second = run_canonical_catalog_seed(db.session, dry_run=False)
        assert sum(m["created"] for m in second.catalogs.values()) == 0


def test_h_relevadores_10():
    assert len(RELEVADORES_CANONICOS) == EXPECTED_COUNTS["relevadores"]


def test_g_juzgados_15_sin_iix():
    assert len(JUZGADOS_CANONICOS) == 15
    codigos = [c for c, _ in JUZGADOS_CANONICOS]
    assert "IIX" not in "".join(codigos)
    assert all(c.startswith("JF") for c in codigos)


def test_e_calles_csv_734():
    with CALLES_CANONICAS_CSV.open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == EXPECTED_COUNTS["calles"]


def test_d_canonical_sources_sin_qa():
    assert canonical_names_contain_qa() == []


def test_catalog_version_defined():
    assert CATALOG_VERSION


def test_items_inspeccion_canonicos_6():
    assert len(ITEMS_INSPECCION_CANONICOS) == EXPECTED_COUNTS["items_inspeccion_seed"]
    assert sum(1 for i in ITEMS_INSPECCION_CANONICOS if i["tipo_respuesta"] == "ESTADO") == 5
    assert sum(1 for i in ITEMS_INSPECCION_CANONICOS if i["tipo_respuesta"] == "SI_NO") == 1
    hab = [i for i in ITEMS_INSPECCION_CANONICOS if i["codigo"] == "TIENE_HABILITACION"]
    assert len(hab) == 1


def test_c_dry_run_sin_writes(app):
    from app.database import db

    with app.app_context():
        before = Rubro.query.count()
        result = run_canonical_catalog_seed(db.session, dry_run=True)
        after = Rubro.query.count()
        assert before == after
        assert result.dry_run is True


def test_a_b_seed_idempotente_y_validacion(app):
    from app.database import db

    with app.app_context():
        first = run_canonical_catalog_seed(db.session, dry_run=False)
        validate_canonical_catalogs(db.session)
        second = run_canonical_catalog_seed(db.session, dry_run=False)
        total_created_second = sum(m["created"] for m in second.catalogs.values())
        assert total_created_second == 0
        assert first.catalog_version == CATALOG_VERSION


def test_juzgados_canonicos_codes(app):
    from app.database import db

    with app.app_context():
        run_canonical_catalog_seed(db.session, dry_run=False)
        rows = JuzgadoCatalogo.query.filter(JuzgadoCatalogo.codigo.like("JF%")).all()
        codes = {r.codigo for r in rows}
        for codigo, _ in JUZGADOS_CANONICOS:
            assert codigo in codes
