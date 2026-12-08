"""Cierre administrativo de una notificación, con o sin expediente."""

from app.database import db


class NotificacionCierreAdministrativo(db.Model):
    """
    Un cierre vigente por notificación.

    La unicidad del vigente la impone ``vigente_notificacion_id``:
    el servicio copia el id de la notificación al crear y lo deja en NULL al anular.
    """

    __tablename__ = "notificacion_cierre_administrativo"

    id = db.Column(db.Integer, primary_key=True)
    notificacion_id = db.Column(
        db.Integer,
        db.ForeignKey("notificacion.id", ondelete="RESTRICT", onupdate="CASCADE"),
        nullable=False,
        index=True,
    )
    motivo = db.Column(db.String(40), nullable=False)
    expediente_id = db.Column(
        db.Integer,
        db.ForeignKey("expediente.id", ondelete="RESTRICT", onupdate="CASCADE"),
        nullable=True,
        index=True,
    )
    created_by_user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="RESTRICT", onupdate="CASCADE"),
        nullable=False,
        index=True,
    )
    created_at = db.Column(
        db.DateTime, nullable=False, server_default=db.func.current_timestamp()
    )
    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        server_default=db.func.current_timestamp(),
        onupdate=db.func.current_timestamp(),
    )
    anulado_at = db.Column(db.DateTime, nullable=True)
    # Copia de notificacion_id mientras el cierre está vigente. NULL al anular.
    # El índice único permite varios NULL y un solo vigente por notificación.
    vigente_notificacion_id = db.Column(db.Integer, nullable=True, unique=True)
    anulado_by_user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="RESTRICT", onupdate="CASCADE"),
        nullable=True,
        index=True,
    )

    notificacion = db.relationship("Notificacion")
    expediente = db.relationship("Expediente")
    created_by = db.relationship("User", foreign_keys=[created_by_user_id])
    anulado_by = db.relationship("User", foreign_keys=[anulado_by_user_id])
