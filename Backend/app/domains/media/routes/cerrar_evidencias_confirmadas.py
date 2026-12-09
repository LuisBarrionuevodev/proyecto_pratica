from __future__ import annotations

from flask import jsonify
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
    Cierre automático del pendiente cuando el servidor no ve PENDING de Completar trabajo.

    Idempotente si la marca ya está apagada y sigue sin PENDING.
    No anuncia éxito al cliente: solo informa si el cierre quedó confirmado.

    Errores:
        401/403/404: scope.
        422: el ítem no está FINALIZADO.
    """
    try:
        out = cerrar_evidencias_pendientes_confirmadas(ruta_item_id)
        return jsonify(out), 200
    except RutaItemAccessError as e:
        return jsonify({"detail": str(e)}), e.status_code
    except CerrarEvidenciasConfirmadasError as e:
        return jsonify({"detail": str(e)}), e.status_code
