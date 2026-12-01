"""V1.1-OFICIOS-RESULTADOS.1: amplía resultado_cumplimiento_oficio.

Revision ID: i2j3k4l5m6n7
Revises: h1i2j3k4l5m6
Create Date: 2026-12-01

Agrega códigos de visita realizada (levantamiento, mercadería ausente, trámites).
No convierte ni actualiza filas existentes.
"""

from __future__ import annotations

from alembic import op

revision = "i2j3k4l5m6n7"
down_revision = "h1i2j3k4l5m6"
branch_labels = None
depends_on = None

_ENUM_NEW = (
    "ENUM('CUMPLE','NO_CUMPLE','NO_LEVANTAMIENTO_CLAUSURA',"
    "'NO_MERCADERIA_AUSENTE','NO_TRAMITES_RETIRO')"
)
_ENUM_OLD = "ENUM('CUMPLE','NO_CUMPLE')"


def upgrade() -> None:
    """Agrega valores al enum MySQL; las filas históricas no se tocan."""
    op.execute(
        "ALTER TABLE actuaciones MODIFY COLUMN resultado_cumplimiento_oficio "
        f"{_ENUM_NEW} NULL"
    )


def downgrade() -> None:
    """Vuelve al enum de dos valores. Falla si hay filas con códigos nuevos."""
    op.execute(
        "ALTER TABLE actuaciones MODIFY COLUMN resultado_cumplimiento_oficio "
        f"{_ENUM_OLD} NULL"
    )
