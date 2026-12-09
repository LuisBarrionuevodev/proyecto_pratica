"""MEDIA — generación de cierre de evidencias en ruta_item."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "l5m6n7o8p9q0"
down_revision = "k4l5m6n7o8p9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "ruta_item",
        sa.Column(
            "evidencias_cierre_gen",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
    )


def downgrade() -> None:
    op.drop_column("ruta_item", "evidencias_cierre_gen")
