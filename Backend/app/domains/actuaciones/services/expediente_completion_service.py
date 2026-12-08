from __future__ import annotations

import logging
from datetime import date
from typing import Any, Dict, Tuple

from sqlalchemy.exc import IntegrityError, OperationalError

from app.database import db
from app.domains.actuaciones.queries.expediente_vigente import expedientes_vigentes
from app.domains.actuaciones.services.expediente_reactivacion_service import (
    aplicar_reactivacion_envio_comprobacion,
    aplicar_reactivacion_prorroga,
    buscar_expediente_envio_comprobacion_reactivable,
    buscar_expediente_prorroga_notificacion_reactivable,
)
from app.domains.actuaciones.services.notificacion_plazo_expediente_edit_service import (
    recalcular_vencimiento_notificacion_desde_expedientes,
)
from app.models import Actuaciones, Expediente, Notificacion
from app.utils.actas import acta_6
from app.domains.actuaciones.services.notificacion_iniciador_service import (
    revoke_reinspeccion_notificacion_iniciadores_obsoletos,
)

logger = logging.getLogger(__name__)


def _flush_numero_anio_unico() -> None:
    """Si dos altas usan el mismo número y año a la vez, queda una sola fila activa."""
    try:
        db.session.flush()
    except IntegrityError:
        db.session.rollback()
        raise RuntimeError("Ese expediente ya existe") from None
    except OperationalError as exc:
        codigo = exc.orig.args[0] if getattr(exc, "orig", None) is not None else None
        if codigo != 1213:
            raise
        db.session.rollback()
        raise RuntimeError("Ese expediente ya existe") from None

# Actuación con notificación y comprobación: el cliente debe enviar ``source_type`` en el payload
# de ``complete_expediente_from_actuacion`` (ver PR2).
AMBIGUO_EXPEDIENTE_SOURCE = "AMBIGUO"


def infer_source_type_from_actuacion(act: Actuaciones) -> str:
    """
    Infiere el canal por defecto de expediente a partir del estado DB.

    Reglas:
    - Si hay **solo** comprobación → ``COMPROBACION``.
    - Si hay **solo** notificación → ``NOTIFICACION``.
    - Si hay **ambas** en la misma actuación → ``AMBIGUO_EXPEDIENTE_SOURCE`` (el canal se elige con
      ``source_type`` explícito en el payload de alta).
    - Si no hay ninguna → ``UNKNOWN``.
    """
    has_n = act.notificacion_id is not None
    has_c = act.comprobacion_id is not None
    if has_n and has_c:
        return AMBIGUO_EXPEDIENTE_SOURCE
    if has_c:
        return "COMPROBACION"
    if has_n:
        return "NOTIFICACION"
    return "UNKNOWN"


def _parse_expediente_payload(data: Dict[str, Any]) -> Tuple[str, date, str]:
    """
    Valida y normaliza `expediente_numero`/`fecha_expediente`.

    Raises:
        ValueError: si faltan campos requeridos o son inválidos.
    """
    # Front histórico envió `numero_expediente`; contrato estable es `expediente_numero`.
    numero = acta_6(data.get("expediente_numero") or data.get("numero_expediente"))
    fecha_expediente = data.get("fecha_expediente")
    if not numero or fecha_expediente is None:
        raise ValueError("expediente_numero y fecha_expediente son obligatorios")
    if isinstance(fecha_expediente, date):
        fecha_val = fecha_expediente
    else:
        try:
            fecha_val = date.fromisoformat(str(fecha_expediente).strip())
        except Exception as exc:
            raise ValueError("fecha_expediente debe tener formato YYYY-MM-DD") from exc

    anio_str = str(fecha_val.year)
    return numero, fecha_val, anio_str


def _parse_prorroga_payload(data: Dict[str, Any]) -> int:
    """
    Valida prorroga_dias para rama NOTIFICACION.
    """
    value = data.get("prorroga_dias")
    if value is None:
        raise ValueError("prorroga_dias es obligatorio para NOTIFICACION")
    try:
        parsed = int(value)
    except Exception as exc:
        raise ValueError("prorroga_dias debe ser un entero") from exc
    if parsed < 0:
        raise ValueError("prorroga_dias debe ser mayor o igual a 0")
    return parsed


def complete_expediente_from_actuacion(
    actuacion_id: int,
    data: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Flujo **Esperando expediente**: crea el expediente administrativo inicial (envío), no el de oficio.

    - Rama COMPROBACION: expediente de envío con `oficio_id` NULL (`ENVIO_ACTA`); no debe existir ya
      otro expediente de envío para esa comprobación (se ignora el expediente de respuesta de oficio).
      Si existía uno borrado en soft delete con la misma comprobación y mismo número/año, se **reactiva**.
    - Rama NOTIFICACION: expediente(s) `PRORROGA_NOTIFICACION` ligados a la notificación (0..N como
      historial documental de plazo/prórroga). Cada alta nueva aplica prórroga acumulativa sobre
      `Notificacion` y crea una fila adicional; si la misma notificación ya tenía una prórroga soft-deleted
      con el mismo número/año, se **reactiva** esa fila y se recalcula el plazo desde las filas activas
      (sin sumar dos veces la misma carga). El vencimiento operativo sigue consolidado en la notificación.

    Si la actuación tiene **notificación y comprobación**, el payload debe incluir ``source_type``
    ``NOTIFICACION`` o ``COMPROBACION`` para indicar el canal; sin eso se rechaza con ``ValueError``.

    Retorno:
        dict con `actuacion`, `expediente`, `source_type`, `next_state_hint`.

    Errores:
        ValueError: 400 por payload inválido o actuación sin origen válido.
        LookupError: 404 cuando la actuación no existe.
        RuntimeError: 409 por conflictos de unicidad/consistencia.
    """
    act = Actuaciones.query.get(actuacion_id)
    if not act:
        raise LookupError("Actuación no encontrada")

    inferred = infer_source_type_from_actuacion(act)
    if inferred == "UNKNOWN":
        raise ValueError("La actuación no tiene acta de notificación ni de comprobación")

    provided_raw = data.get("source_type")
    if inferred == AMBIGUO_EXPEDIENTE_SOURCE:
        if provided_raw is None or str(provided_raw).strip() == "":
            raise ValueError(
                "La actuación tiene acta de notificación y de comprobación. "
                "Indicá source_type: NOTIFICACION (plazo/prórroga) o COMPROBACION (envío de acta)."
            )
        source_type = str(provided_raw).strip().upper()
        if source_type not in ("NOTIFICACION", "COMPROBACION"):
            raise ValueError(
                "source_type debe ser NOTIFICACION o COMPROBACION cuando la actuación tiene ambas actas."
            )
        if source_type == "NOTIFICACION" and act.notificacion_id is None:
            raise ValueError("La actuación no tiene notificación para el canal NOTIFICACION")
        if source_type == "COMPROBACION" and act.comprobacion_id is None:
            raise ValueError("La actuación no tiene comprobación para el canal COMPROBACION")
    else:
        source_type = inferred
        if provided_raw is not None and str(provided_raw).strip() != "":
            provided = str(provided_raw).strip().upper()
            if provided != source_type:
                raise RuntimeError("source_type no coincide con el estado real de la actuación")

    numero, fecha_expediente, anio_str = _parse_expediente_payload(data)

    from app.domains.actuaciones.services.notificacion_solicitud_inspeccion_service import (
        es_solicitud_inspeccion,
        registrar_solicitud_inspeccion,
    )

    if es_solicitud_inspeccion(data):
        if source_type != "NOTIFICACION":
            raise ValueError("La solicitud de inspección solo aplica a una notificación.")
        return registrar_solicitud_inspeccion(act, numero, fecha_expediente, anio_str)

    ex: Expediente
    if source_type == "COMPROBACION":
        if "prorroga_dias" in data:
            raise ValueError("prorroga_dias no aplica para COMPROBACION")
        existente = (
            expedientes_vigentes(
                Expediente.query.filter_by(comprobacion_id=act.comprobacion_id, oficio_id=None)
            )
            .order_by(Expediente.id.asc())
            .first()
        )
        if existente:
            raise RuntimeError(
                "Ya existe un expediente de envío (comprobación) vinculado a esta comprobación"
            )

        reactivable = buscar_expediente_envio_comprobacion_reactivable(
            comprobacion_id=int(act.comprobacion_id),
            numero_expediente=numero,
            anio=anio_str,
        )
        if reactivable:
            dup_otro = (
                expedientes_vigentes(
                    Expediente.query.filter_by(numero_expediente=numero, anio=anio_str).filter(
                        Expediente.id != reactivable.id
                    )
                ).first()
            )
            if dup_otro:
                raise RuntimeError("Ese expediente ya existe en otro trámite activo")
            aplicar_reactivacion_envio_comprobacion(
                reactivable,
                fecha_expediente=fecha_expediente,
                anio_str=anio_str,
            )
            db.session.add(reactivable)
            _flush_numero_anio_unico()
            ex = reactivable
        else:
            dup = (
                expedientes_vigentes(
                    Expediente.query.filter_by(numero_expediente=numero, anio=anio_str)
                ).first()
            )
            if dup:
                raise RuntimeError("Ese expediente ya existe")

            ex = Expediente(
                numero_expediente=numero,
                fecha_expediente=fecha_expediente,
                anio=anio_str,
                tipo_expediente="ENVIO_ACTA",
                comprobacion_id=act.comprobacion_id,
                notificacion_id=None,
                oficio_id=None,
                prorroga_dias_otorgados=None,
            )
            db.session.add(ex)
            _flush_numero_anio_unico()
    else:
        from app.domains.actuaciones.utils.solicitud_inspeccion_sql import (
            MSG_PRORROGAS_SUSPENDIDAS,
            hay_solicitud_inspeccion_vigente,
        )

        if act.notificacion_id is not None and hay_solicitud_inspeccion_vigente(int(act.notificacion_id)):
            raise ValueError(MSG_PRORROGAS_SUSPENDIDAS)
        from app.domains.actuaciones.utils.cierre_administrativo_sql import (
            MSG_PRORROGA_CON_CIERRE,
            hay_cierre_administrativo_vigente,
        )

        if act.notificacion_id is not None and hay_cierre_administrativo_vigente(int(act.notificacion_id)):
            raise ValueError(MSG_PRORROGA_CON_CIERRE)
        prorroga_dias = _parse_prorroga_payload(data)
        logger.info(
            "complete_expediente_prorroga actuacion_id=%s payload_fecha_expediente=%s plazo_otorgado=%s",
            actuacion_id,
            fecha_expediente.isoformat(),
            prorroga_dias,
        )
        if act.notificacion_id is None:
            raise ValueError("La actuación no tiene notificación para aplicar prórroga")
        noti = db.session.get(Notificacion, act.notificacion_id)
        if not noti:
            raise ValueError("No se encontró la notificación asociada a la actuación")

        reactivable_n = buscar_expediente_prorroga_notificacion_reactivable(
            notificacion_id=int(act.notificacion_id),
            numero_expediente=numero,
            anio=anio_str,
        )
        if reactivable_n:
            dup_otro = (
                expedientes_vigentes(
                    Expediente.query.filter_by(numero_expediente=numero, anio=anio_str).filter(
                        Expediente.id != reactivable_n.id
                    )
                ).first()
            )
            if dup_otro:
                raise RuntimeError("Ese expediente ya existe en otro trámite activo")
            aplicar_reactivacion_prorroga(
                reactivable_n,
                fecha_expediente=fecha_expediente,
                anio_str=anio_str,
                prorroga_dias_otorgados=prorroga_dias,
            )
            db.session.add(reactivable_n)
            _flush_numero_anio_unico()
            recalcular_vencimiento_notificacion_desde_expedientes(noti)
            ex = reactivable_n
        else:
            dup = (
                expedientes_vigentes(
                    Expediente.query.filter_by(numero_expediente=numero, anio=anio_str)
                ).first()
            )
            if dup:
                raise RuntimeError("Ese expediente ya existe")

            ex = Expediente(
                numero_expediente=numero,
                fecha_expediente=fecha_expediente,
                anio=anio_str,
                tipo_expediente="PRORROGA_NOTIFICACION",
                comprobacion_id=None,
                notificacion_id=act.notificacion_id,
                oficio_id=None,
                prorroga_dias_otorgados=prorroga_dias,
            )
            db.session.add(ex)
            _flush_numero_anio_unico()
            recalcular_vencimiento_notificacion_desde_expedientes(noti)

        logger.info(
            "complete_expediente_prorroga persistido expediente_id=%s fecha_expediente=%s "
            "created_at=%s notificacion_id=%s fecha_vencimiento=%s",
            ex.id,
            ex.fecha_expediente.isoformat() if ex.fecha_expediente else None,
            ex.created_at.isoformat() if ex.created_at else None,
            noti.id,
            noti.fecha_vencimiento.isoformat() if noti.fecha_vencimiento else None,
        )

    revoked_reinspeccion_iniciadores = 0
    if source_type == "NOTIFICACION":
        db.session.flush()
        revoked_reinspeccion_iniciadores = revoke_reinspeccion_notificacion_iniciadores_obsoletos()

    db.session.commit()

    today = date.today()
    if source_type == "COMPROBACION":
        next_state_hint = "ESPERANDO_OFICIO"
    else:
        venc = act.notificacion.fecha_vencimiento if act.notificacion else None
        next_state_hint = (
            "EN_PLAZO" if venc is not None and venc > today else "PENDIENTE_REINSPECCION"
        )

    return {
        "actuacion": act,
        "expediente": ex,
        "source_type": source_type,
        "next_state_hint": next_state_hint,
        "revoked_reinspeccion_iniciadores": revoked_reinspeccion_iniciadores,
        "reinspeccion_due_date": (
            act.notificacion.fecha_vencimiento.isoformat()
            if source_type == "NOTIFICACION"
            and act.notificacion
            and act.notificacion.fecha_vencimiento
            else None
        ),
        "plazo_dias": (
            act.notificacion.plazo_dias
            if source_type == "NOTIFICACION" and act.notificacion
            else None
        ),
        "prorroga_dias": (
            act.notificacion.prorroga_dias
            if source_type == "NOTIFICACION" and act.notificacion
            else None
        ),
    }
