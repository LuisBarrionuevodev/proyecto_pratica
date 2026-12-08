"""Registrar, corregir, desvincular o anular un cierre administrativo."""

from __future__ import annotations

from typing import Any

from flask import jsonify, request
from pydantic import ValidationError

from app.domains.actuaciones.schemas.cierre_administrativo_in import (
    CierreAdministrativoIn,
    CierreAdministrativoPatchIn,
)
from app.domains.actuaciones.services.notificacion_cierre_administrativo_service import (
    actualizar_cierre_administrativo,
    anular_cierre_administrativo,
    desvincular_expediente_cierre,
    obtener_cierre_administrativo,
    registrar_cierre_administrativo,
)

from . import actuacion


def _error(exc: Exception):
    if isinstance(exc, ValidationError):
        return jsonify({"detail": exc.errors()}), 422
    if isinstance(exc, LookupError):
        return jsonify({"detail": str(exc)}), 404
    if isinstance(exc, PermissionError):
        return jsonify({"detail": str(exc)}), 403
    if isinstance(exc, RuntimeError):
        return jsonify({"detail": str(exc)}), 409
    if isinstance(exc, ValueError):
        return jsonify({"detail": str(exc)}), 400
    raise exc


@actuacion.get("/<int:actuacion_id>/notificacion/cierre-administrativo")
def get_cierre_administrativo(actuacion_id: int):
    """
    Devuelve el cierre vigente, si existe.

    Errores:
        403: el rol no puede gestionarlo.
        404: actuación inexistente.
    """
    try:
        payload = obtener_cierre_administrativo(actuacion_id)
    except (ValidationError, LookupError, PermissionError, RuntimeError, ValueError) as exc:
        return _error(exc)
    return jsonify(payload)


@actuacion.post("/<int:actuacion_id>/notificacion/cierre-administrativo")
def post_cierre_administrativo(actuacion_id: int):
    """
    Cierra el trámite. El expediente, si se carga, queda en la misma transacción.

    No crea visita ni modifica la ruta. Si está en pool o en ruta, responde 409.

    Errores:
        400: motivo o expediente incompletos.
        403: rol no habilitado.
        404: actuación inexistente.
        409: cierre duplicado, número usado, pool, ruta o visita ya realizada.
        422: el cuerpo no cumple el esquema.
    """
    data: dict[str, Any] = request.get_json(silent=True) or {}
    try:
        body = CierreAdministrativoIn.model_validate(data)
        result = registrar_cierre_administrativo(
            actuacion_id,
            motivo=body.motivo,
            numero_expediente=body.numero_expediente,
            fecha_expediente=body.fecha_expediente,
        )
    except (ValidationError, LookupError, PermissionError, RuntimeError, ValueError) as exc:
        return _error(exc)
    return jsonify({"ok": True, "cierre": result["cierre"]}), 201


@actuacion.patch("/<int:actuacion_id>/notificacion/cierre-administrativo")
def patch_cierre_administrativo(actuacion_id: int):
    """
    Corrige motivo y expediente. El cierre sigue vigente.

    Errores:
        400, 403, 404, 409, 422: igual que el alta.
    """
    data: dict[str, Any] = request.get_json(silent=True) or {}
    try:
        body = CierreAdministrativoPatchIn.model_validate(data)
        result = actualizar_cierre_administrativo(
            actuacion_id,
            motivo=body.motivo,
            numero_expediente=body.numero_expediente,
            fecha_expediente=body.fecha_expediente,
            quitar_expediente=body.quitar_expediente,
        )
    except (ValidationError, LookupError, PermissionError, RuntimeError, ValueError) as exc:
        return _error(exc)
    return jsonify({"ok": True, "cierre": result["cierre"]})


@actuacion.post("/<int:actuacion_id>/notificacion/cierre-administrativo/anular")
def post_anular_cierre_administrativo(actuacion_id: int):
    """
    Anula el cierre y devuelve la notificación a gestión, sin asignar ruta.

    Errores:
        403, 404, 409.
    """
    try:
        result = anular_cierre_administrativo(actuacion_id)
    except (ValidationError, LookupError, PermissionError, RuntimeError, ValueError) as exc:
        return _error(exc)
    return jsonify({"ok": True, "cierre": result["cierre"]})


@actuacion.post("/<int:actuacion_id>/notificacion/cierre-administrativo/desvincular-expediente")
def post_desvincular_expediente_cierre(actuacion_id: int):
    """
    Libera el número y deja el cierre vigente.

    Errores:
        400: no hay expediente.
        403, 404, 409.
    """
    try:
        result = desvincular_expediente_cierre(actuacion_id)
    except (ValidationError, LookupError, PermissionError, RuntimeError, ValueError) as exc:
        return _error(exc)
    return jsonify({"ok": True, "cierre": result["cierre"]})
