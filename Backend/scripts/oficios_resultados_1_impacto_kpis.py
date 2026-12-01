"""Conteo agregado de impacto OFICIOS-RESULTADOS.1 (solo lectura, base de prueba).

Uso:
  cd Backend
  python scripts/oficios_resultados_1_impacto_kpis.py

No imprime datos personales. No hace UPDATE/INSERT. Solo TEST_DATABASE_URL.
"""

from __future__ import annotations

import os
import sys

from dotenv import load_dotenv

BACKEND_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BACKEND_ROOT not in sys.path:
    sys.path.insert(0, BACKEND_ROOT)

from app import create_app  # noqa: E402
from app.database import db  # noqa: E402
from app.models import Actuaciones, Decomiso, IniciadorRuta, RutaItem, RutaTrabajo  # noqa: E402
from app.security.test_database import require_test_database_url, validate_test_database_url  # noqa: E402
from sqlalchemy import func  # noqa: E402


_TIPOS_RATIF = (
    "RATIFICACION_CLAUSURA_OFICIO",
    "RATIFICACION_DECOMISO_OFICIO",
)


def main() -> int:
    load_dotenv()
    env = (os.getenv("ENVIRONMENT") or os.getenv("FLASK_ENV") or "").strip().lower()
    if env in ("production", "prod", "staging"):
        print("Abortado: entorno production/staging. Usar base de prueba.")
        return 2

    test_url = require_test_database_url()
    validate_test_database_url(test_url, dev_uri=(os.getenv("SQLALCHEMY_DATABASE_URI") or "").strip())

    app = create_app(
        {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": test_url,
            "JWT_SECRET_KEY": "impacto-kpis-jwt-secret-32bytes-min",
        }
    )
    with app.app_context():
        q = (
            db.session.query(
                func.year(RutaTrabajo.fecha).label("anio"),
                IniciadorRuta.tipo_iniciador,
                Actuaciones.resultado_cumplimiento_oficio,
                RutaItem.estado_ejecucion,
                func.count(func.distinct(RutaItem.id)),
            )
            .select_from(RutaItem)
            .join(IniciadorRuta, RutaItem.iniciador_ruta_id == IniciadorRuta.id)
            .join(RutaTrabajo, RutaItem.ruta_trabajo_id == RutaTrabajo.id)
            .join(Actuaciones, RutaItem.actuacion_id == Actuaciones.id)
            .filter(
                RutaItem.deleted_at.is_(None),
                IniciadorRuta.deleted_at.is_(None),
                RutaItem.actuacion_id.isnot(None),
                RutaItem.estado_ruta_item == "FINALIZADO",
                RutaTrabajo.estado_ruta == "PUBLICADA",
                IniciadorRuta.tipo_iniciador.in_(_TIPOS_RATIF),
            )
            .group_by(
                func.year(RutaTrabajo.fecha),
                IniciadorRuta.tipo_iniciador,
                Actuaciones.resultado_cumplimiento_oficio,
                RutaItem.estado_ejecucion,
            )
            .order_by(
                func.year(RutaTrabajo.fecha),
                IniciadorRuta.tipo_iniciador,
                Actuaciones.resultado_cumplimiento_oficio,
            )
        )
        rows = q.all()
        print("anio\ttipo_iniciador\tresultado\testado_ejecucion\tn")
        drop_ratif = 0
        for anio, tipo, resultado, estado, n in rows:
            print(f"{anio}\t{tipo}\t{resultado}\t{estado}\t{n}")
            if estado == "REALIZADO" and (resultado or "").strip().upper() != "CUMPLE":
                drop_ratif += int(n)

        first_real = (
            db.session.query(
                Decomiso.id,
                RutaTrabajo.fecha,
                Actuaciones.resultado_cumplimiento_oficio,
                RutaItem.id,
            )
            .select_from(RutaItem)
            .join(IniciadorRuta, RutaItem.iniciador_ruta_id == IniciadorRuta.id)
            .join(RutaTrabajo, RutaItem.ruta_trabajo_id == RutaTrabajo.id)
            .join(Actuaciones, RutaItem.actuacion_id == Actuaciones.id)
            .join(Decomiso, Decomiso.actuacion_id == IniciadorRuta.actuacion_id)
            .filter(
                RutaItem.deleted_at.is_(None),
                IniciadorRuta.deleted_at.is_(None),
                RutaItem.actuacion_id.isnot(None),
                IniciadorRuta.actuacion_id.isnot(None),
                IniciadorRuta.actuacion_id != RutaItem.actuacion_id,
                RutaItem.estado_ruta_item == "FINALIZADO",
                RutaItem.estado_ejecucion == "REALIZADO",
                RutaTrabajo.estado_ruta == "PUBLICADA",
                IniciadorRuta.tipo_iniciador.in_(
                    ("RATIFICACION_DECOMISO_OFICIO", "REINSPECCION_OFICIO")
                ),
            )
            .order_by(Decomiso.id, RutaTrabajo.fecha, RutaItem.id)
            .all()
        )
        first_by_dec: dict[int, str | None] = {}
        for dec_id, _fecha, resultado, _item_id in first_real:
            if dec_id not in first_by_dec:
                first_by_dec[dec_id] = resultado
        kilos_first_not_cumple = sum(
            1
            for res in first_by_dec.values()
            if (res or "").strip().upper() != "CUMPLE"
        )

        print("")
        print(f"realizado_sin_CUMPLE_deja_de_contar_ratificacion\t{drop_ratif}")
        print(f"decomisos_cuya_primera_visita_REALIZADO_no_es_CUMPLE\t{kilos_first_not_cumple}")
        print(
            "Nota: opción A filtra CUMPLE en la consulta. No hay UPDATE de filas. "
            "kilos_ratificados se imputan al primer CUMPLE, no al primer REALIZADO."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
