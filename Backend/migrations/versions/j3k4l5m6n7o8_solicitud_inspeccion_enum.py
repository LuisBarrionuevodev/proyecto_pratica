"""Agrega SOLICITUD_INSPECCION a tipo_expediente.

Revision ID: j3k4l5m6n7o8
Revises: i2j3k4l5m6n7
Create Date: 2026-12-04

Valor nuevo para la solicitud anticipada de inspección.
No reclasifica prórrogas históricas ni toca comprobaciones u oficios.
"""

from __future__ import annotations

from alembic import op

revision = "j3k4l5m6n7o8"
down_revision = "i2j3k4l5m6n7"
branch_labels = None
depends_on = None

_ENUM_NEW = (
    "ENUM('ENVIO_ACTA','RESPUESTA_OFICIO','PRORROGA_NOTIFICACION',"
    "'OTRO','SOLICITUD_INSPECCION')"
)
_ENUM_OLD = (
    "ENUM('ENVIO_ACTA','RESPUESTA_OFICIO','PRORROGA_NOTIFICACION','OTRO')"
)


def upgrade() -> None:
    """Agrega el valor al enum MySQL. Las filas existentes no se modifican."""
    op.execute(
        "ALTER TABLE expediente MODIFY COLUMN tipo_expediente "
        f"{_ENUM_NEW} NULL"
    )


def downgrade() -> None:
    """Vuelve al enum anterior. Falla si ya hay solicitudes de inspección."""
    op.execute(
        "ALTER TABLE expediente MODIFY COLUMN tipo_expediente "
        f"{_ENUM_OLD} NULL"
    )
