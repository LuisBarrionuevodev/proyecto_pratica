"""Cierre administrativo de notificaciones, con expediente opcional.

Revision ID: k4l5m6n7o8p9
Revises: j3k4l5m6n7o8
Create Date: 2026-12-07

Agrega el tipo de expediente CIERRE_ADMINISTRATIVO y la tabla del cierre.
No reclasifica filas existentes ni toca comprobaciones, oficios ni visitas.
``vigente_notificacion_id`` lo escribe el servicio: vale el id de la
notificación mientras el cierre está vigente y NULL al anular. MySQL no
aceptó una columna generada sobre la clave foránea.
El downgrade no corre si ya hay un expediente de ese tipo: el ALTER del enum
falla y la tabla queda para inspección.
"""

from __future__ import annotations

from alembic import op

revision = "k4l5m6n7o8p9"
down_revision = "j3k4l5m6n7o8"
branch_labels = None
depends_on = None

_ENUM_NEW = (
    "ENUM('ENVIO_ACTA','RESPUESTA_OFICIO','PRORROGA_NOTIFICACION',"
    "'OTRO','SOLICITUD_INSPECCION','CIERRE_ADMINISTRATIVO')"
)
_ENUM_OLD = (
    "ENUM('ENVIO_ACTA','RESPUESTA_OFICIO','PRORROGA_NOTIFICACION',"
    "'OTRO','SOLICITUD_INSPECCION')"
)


def upgrade() -> None:
    """Agrega el valor de enum y la tabla. Las filas viejas no se modifican."""
    op.execute(
        "ALTER TABLE expediente MODIFY COLUMN tipo_expediente "
        f"{_ENUM_NEW} NULL"
    )
    op.execute(
        """
        CREATE TABLE notificacion_cierre_administrativo (
            id INT NOT NULL AUTO_INCREMENT,
            notificacion_id INT NOT NULL,
            motivo VARCHAR(40) NOT NULL,
            expediente_id INT NULL,
            created_by_user_id INT NOT NULL,
            created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
                ON UPDATE CURRENT_TIMESTAMP,
            anulado_at DATETIME NULL,
            anulado_by_user_id INT NULL,
            vigente_notificacion_id INT NULL,
            PRIMARY KEY (id),
            UNIQUE KEY uq_cierre_admin_vigente (vigente_notificacion_id),
            KEY ix_cierre_admin_notificacion (notificacion_id),
            KEY ix_cierre_admin_expediente (expediente_id),
            KEY ix_cierre_admin_creador (created_by_user_id),
            KEY ix_cierre_admin_anulador (anulado_by_user_id),
            CONSTRAINT fk_cierre_admin_notificacion
                FOREIGN KEY (notificacion_id) REFERENCES notificacion (id)
                ON UPDATE CASCADE ON DELETE RESTRICT,
            CONSTRAINT fk_cierre_admin_expediente
                FOREIGN KEY (expediente_id) REFERENCES expediente (id)
                ON UPDATE CASCADE ON DELETE RESTRICT,
            CONSTRAINT fk_cierre_admin_creador
                FOREIGN KEY (created_by_user_id) REFERENCES users (id)
                ON UPDATE CASCADE ON DELETE RESTRICT,
            CONSTRAINT fk_cierre_admin_anulador
                FOREIGN KEY (anulado_by_user_id) REFERENCES users (id)
                ON UPDATE CASCADE ON DELETE RESTRICT
        )
        """
    )


def downgrade() -> None:
    """
    Vuelve el enum y borra la tabla.

    Si existe un expediente CIERRE_ADMINISTRATIVO, el ALTER falla y no se
    borra la tabla. Hay que inspeccionar esas filas antes de reintentar.
    """
    op.execute(
        "ALTER TABLE expediente MODIFY COLUMN tipo_expediente "
        f"{_ENUM_OLD} NULL"
    )
    op.execute("DROP TABLE notificacion_cierre_administrativo")
