"""Entrada del cierre administrativo. El expediente es opcional."""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field


class CierreAdministrativoIn(BaseModel):
    """Alta: motivo obligatorio y expediente opcional."""

    motivo: str = Field(..., min_length=1, max_length=40)
    numero_expediente: str | None = None
    fecha_expediente: date | None = None


class CierreAdministrativoPatchIn(BaseModel):
    """Edición de motivo y expediente. No reabre el trámite."""

    motivo: str = Field(..., min_length=1, max_length=40)
    numero_expediente: str | None = None
    fecha_expediente: date | None = None
    quitar_expediente: bool = False
