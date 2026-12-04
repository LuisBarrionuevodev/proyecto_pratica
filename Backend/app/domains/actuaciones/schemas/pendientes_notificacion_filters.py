"""Filtros GET /actuaciones/pendientes-notificacion (OPER-RUTA.3)."""

from __future__ import annotations

from datetime import date
from typing import Optional

from pydantic import BaseModel, field_validator


class PendientesNotificacionFilters(BaseModel):
    """
    Filtros opcionales de la cola operativa de reinspección por notificación.

    Parámetros:
        desde, hasta: rango sobre ``Actuaciones.fecha`` (fecha de la inspección base).
        numero_notificacion: subcadena sobre ``Notificacion.numero_acta``.
    """

    desde: Optional[date] = None
    hasta: Optional[date] = None
    numero_notificacion: Optional[str] = None
    calle_q: Optional[str] = None
    orden_trabajo: Optional[str] = None
    motivo_composicion: Optional[str] = None
    motivo_id: Optional[int] = None

    @field_validator("motivo_composicion")
    @classmethod
    def validate_motivo_composicion(cls, v: Optional[str]) -> Optional[str]:
        from app.domains.actuaciones.utils.notificacion_motivo_composicion import (
            MOTIVO_COMPOSICION_TODOS,
            normalize_motivo_composicion,
        )

        if v is None or v == "":
            return None
        normalized = normalize_motivo_composicion(v)
        if normalized == MOTIVO_COMPOSICION_TODOS:
            return None
        return normalized

    @field_validator("numero_notificacion", "calle_q", "orden_trabajo")
    @classmethod
    def _strip_optional(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        s = str(v).strip()
        return s or None
