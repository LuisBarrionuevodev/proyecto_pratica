"""Entrada para corregir número y fecha de una solicitud de inspección."""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field


class SolicitudInspeccionPatchIn(BaseModel):
    """
    Corrige número y fecha de un expediente ``SOLICITUD_INSPECCION``.

    No incluye días: la solicitud no modifica el vencimiento.
    """

    numero_expediente: str = Field(..., min_length=1, max_length=32)
    fecha_expediente: date
