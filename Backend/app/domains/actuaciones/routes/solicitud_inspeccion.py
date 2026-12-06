"""Corregir o anular una solicitud anticipada de inspección."""

from __future__ import annotations

from typing import Any

from flask import jsonify, request
from pydantic import ValidationError

from app.domains.actuaciones.schemas.solicitud_inspeccion_in import SolicitudInspeccionPatchIn
from app.domains.actuaciones.services.notificacion_solicitud_inspeccion_service import (
    actualizar_solicitud_inspeccion,
    anular_solicitud_inspeccion,
)

from . import actuacion


@actuacion.patch(
    "/<int:actuacion_id>/notificacion/solicitudes-inspeccion/<int:expediente_id>"
)
def patch_solicitud_inspeccion(actuacion_id: int, expediente_id: int):
    """
    Corrige número y fecha de una solicitud de inspección.

    No modifica el vencimiento ni la habilitación anticipada.
    Si está en pool o en una ruta no completada, responde 409 y no cambia
    la solicitud, la ruta, la orden de trabajo ni el trabajo.

    Errores:
        400: validación o número inválido.
        403: el rol no puede gestionar la solicitud.
        404: actuación o solicitud inexistente.
        409: número y año ya usados, o la solicitud está en pool o en ruta.
    """
    data: dict[str, Any] = request.get_json(silent=True) or {}
    try:
        body = SolicitudInspeccionPatchIn.model_validate(data)
        result = actualizar_solicitud_inspeccion(
            actuacion_id,
            expediente_id,
            numero_expediente=body.numero_expediente,
            fecha_expediente=body.fecha_expediente,
        )
    except ValidationError as exc:
        return jsonify({"detail": exc.errors()}), 422
    except LookupError as exc:
        return jsonify({"detail": str(exc)}), 404
    except PermissionError as exc:
        return jsonify({"detail": str(exc)}), 403
    except RuntimeError as exc:
        return jsonify({"detail": str(exc)}), 409
    except ValueError as exc:
        return jsonify({"detail": str(exc)}), 400
    noti = result["notificacion"]
    return jsonify(
        {
            "ok": True,
            "expediente_id": result["expediente"].id,
            "item": result["item"],
            "plazo_notificacion": {
                "plazo_legal_dias": noti.plazo_dias,
                "prorroga_total_dias": noti.prorroga_dias,
                "fecha_notificacion": (
                    noti.fecha_notificacion.isoformat() if noti.fecha_notificacion else None
                ),
                "fecha_vencimiento": (
                    noti.fecha_vencimiento.isoformat() if noti.fecha_vencimiento else None
                ),
            },
        }
    )


@actuacion.delete(
    "/<int:actuacion_id>/notificacion/solicitudes-inspeccion/<int:expediente_id>"
)
def delete_solicitud_inspeccion(actuacion_id: int, expediente_id: int):
    """
    Anula una solicitud de inspección y conserva el expediente con ``deleted_at``.

    Si está en pool o en ruta responde 409 y no la retira de la planificación.
    Si sigue en plazo y era la única habilitación anticipada, anula el iniciador pendiente.
    Si ya venció, el iniciador queda para la reinspección habitual.

    Errores:
        403: el rol no puede anular.
        404: no existe la solicitud.
        409: está en pool o en ruta.
    """
    try:
        result = anular_solicitud_inspeccion(actuacion_id, expediente_id)
    except LookupError as exc:
        return jsonify({"detail": str(exc)}), 404
    except PermissionError as exc:
        return jsonify({"detail": str(exc)}), 403
    except RuntimeError as exc:
        return jsonify({"detail": str(exc)}), 409
    except ValueError as exc:
        return jsonify({"detail": str(exc)}), 400
    return jsonify(
        {
            "ok": True,
            "habilitacion_anticipada_retirada": result["habilitacion_anticipada_retirada"],
            "plazo_notificacion": result["plazo_notificacion"],
        }
    )
