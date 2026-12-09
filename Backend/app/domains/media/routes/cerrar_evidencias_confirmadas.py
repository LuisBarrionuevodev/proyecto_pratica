from __future__ import annotations

from flask import jsonify, request
from flask_jwt_extended import jwt_required

from app.domains.actuaciones.services.completar_trabajo_ruta_item_access import RutaItemAccessError
from app.domains.media.routes import media_bp
from app.domains.media.services.media_cerrar_evidencias_confirmadas_service import (
    CerrarEvidenciasConfirmadasError,
    cerrar_evidencias_pendientes_confirmadas,
)


@media_bp.post("/ruta-items/<int:ruta_item_id>/fotos/cerrar-evidencias-confirmadas")
@jwt_required()
def cerrar_evidencias_confirmadas_route(ruta_item_id: int):
    """
    Cierra el pendiente de evidencias confirmadas.

    Sin cuerpo, o con ``aceptar_carga_incompleta`` falso: solo si no hay PENDING.
    Con ``aceptar_carga_incompleta`` verdadero: exige ``evidencias_cierre_gen``;
    si no coincide, no mueve la marca (stale). No borra intents ni fotos.

    Errores:
        401/403/404: scope.
        422: el ítem no está FINALIZADO o falta la gen en el cierre explícito.
    """
    data = request.get_json(silent=True) or {}
    aceptar = bool(data.get("aceptar_carga_incompleta"))
    raw_gen = data.get("evidencias_cierre_gen")
    gen: int | None = None
    if raw_gen is not None and raw_gen != "":
        try:
            gen = int(raw_gen)
        except (TypeError, ValueError):
            gen = None
    try:
        out = cerrar_evidencias_pendientes_confirmadas(
            ruta_item_id,
            aceptar_carga_incompleta=aceptar,
            evidencias_cierre_gen=gen,
        )
        return jsonify(out), 200
    except RutaItemAccessError as e:
        return jsonify({"detail": str(e)}), e.status_code
    except CerrarEvidenciasConfirmadasError as e:
        return jsonify({"detail": str(e)}), e.status_code
