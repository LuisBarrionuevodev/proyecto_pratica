from __future__ import annotations

from flask import jsonify
from flask_jwt_extended import jwt_required

from app.domains.actuaciones.routes import actuacion
from app.domains.actuaciones.services.completar_trabajo_fotos_pendientes_count_service import (
    resumen_completar_trabajo_fotos_pendientes_inspector,
)
from app.domains.actuaciones.services.completar_trabajo_inspector_scope import (
    resolve_completar_trabajo_effective_inspector_id,
)


@actuacion.get("/completar-trabajo/pendientes/fotos-inspector")
@jwt_required()
def contar_fotos_pendientes_inspector():
    """
    Aviso persistente Inspector: trabajos propios con cierre guardado y fotos pendientes.

    Respuesta:
        ``count``: cantidad de ítems FINALIZADOS con pendiente de fotos.
        ``fechas``: días distintos de ``RutaTrabajo.fecha`` (YYYY-MM-DD), sin tope de calendario.

    Admin/usuario: el inspector efectivo es None y este GET ya devolvía ``count`` 0
    (no llama al servicio global). Se conserva ese contrato; ``fechas`` queda [].
    El banner de UI sigue oculto para esos roles.
    """
    inspector_id = resolve_completar_trabajo_effective_inspector_id()
    if inspector_id is None:
        return jsonify({"count": 0, "fechas": []}), 200
    resumen = resumen_completar_trabajo_fotos_pendientes_inspector(
        inspector_id_effective=int(inspector_id),
    )
    return jsonify(resumen), 200
