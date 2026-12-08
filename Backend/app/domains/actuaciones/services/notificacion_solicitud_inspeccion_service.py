"""Solicitud anticipada de inspección sobre una notificación en plazo.

Registra el expediente, reutiliza o crea el iniciador de reinspección y permite
anular o corregir número y fecha sin tocar el vencimiento.

El usuario se toma del JWT. Administrador y usuario pueden gestionarla.
El rol de inspector de campo (``relevador``) y ``relevamiento`` no.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy.exc import IntegrityError, OperationalError

from app.database import db
from app.domains.actuaciones.queries.expediente_vigente import expedientes_vigentes
from app.domains.actuaciones.services.notificacion_iniciador_service import (
    iniciador_reinspeccion_notificacion_bloqueante,
    materializar_iniciador_reinspeccion_notificacion,
)
from app.domains.actuaciones.utils.solicitud_inspeccion_sql import (
    MSG_UNA_SOLICITUD_VIGENTE,
    TIPO_SOLICITUD_INSPECCION,
)
from app.domains.rutas_trabajo.services.auth_service import get_current_user_id
from app.models import Actuaciones, Expediente, IniciadorRuta, Notificacion, RutaItem, RutaPoolDia, User
from app.utils.actas import acta_6

_ROLES_GESTION = frozenset({"admin", "usuario"})
_ESTADOS_INICIADOR_EN_RUTA = frozenset({"PLANIFICADO", "EN_EJECUCION"})
_ESTADOS_ITEM_ABIERTOS = (
    "PENDIENTE_ASIGNACION",
    "ASIGNADO",
    "EN_PROCESO",
    "NO_REALIZADO",
)
_MSG_POOL = (
    "La solicitud sigue visible, pero no se puede editar ni anular mientras la "
    "notificación está en el pool. Sacala por el flujo del pool. Desde aquí no "
    "se modifica la ruta, la orden de trabajo ni el trabajo."
)
_MSG_RUTA = (
    "La solicitud sigue visible, pero no se puede editar ni anular mientras la "
    "notificación está en una ruta. Retirala por el flujo de planificación. "
    "Desde aquí no se modifica la ruta, la orden de trabajo ni el trabajo."
)
_OBS_INICIADOR = (
    "Solicitud de inspección anticipada. No modifica la fecha ni el plazo de la notificación."
)
_OBS_ANULACION = (
    "[solicitud inspección] Anulada: la solicitud era la habilitación anticipada "
    "y la notificación sigue en plazo."
)
_MOTIVO_ANULACION = "SOLICITUD_INSPECCION_ANULADA"


def es_solicitud_inspeccion(data: dict[str, Any]) -> bool:
    """
    Indica si el alta pide una solicitud de inspección y no una prórroga.

    Parámetros:
        data: cuerpo JSON del alta de expediente.

    Retorno:
        True solo cuando ``tipo_gestion`` o ``tipo_expediente`` es ``SOLICITUD_INSPECCION``.
    """
    raw = str(data.get("tipo_gestion") or data.get("tipo_expediente") or "").strip().upper()
    return raw == TIPO_SOLICITUD_INSPECCION


def exigir_rol_gestion_solicitud() -> int:
    """
    Exige administrador o usuario autenticado.

    Retorno:
        Id del usuario del JWT.

    Errores:
        ValueError: JWT ausente, usuario inexistente o inactivo.
        PermissionError: rol distinto de ``admin`` o ``usuario``.
    """
    user_id = get_current_user_id()
    user = db.session.get(User, user_id)
    if user is None or not getattr(user, "is_active", True):
        raise ValueError("Usuario no autorizado.")
    if (user.role or "") not in _ROLES_GESTION:
        raise PermissionError(
            "Solo un administrador o un usuario pueden gestionar la solicitud de inspección."
        )
    return int(user.id)


def puede_gestionar_solicitud() -> bool:
    """
    True si el usuario del JWT es administrador o usuario.

    Retorno:
        False si no hay sesión válida o el rol no puede gestionar la solicitud.
    """
    try:
        exigir_rol_gestion_solicitud()
    except (ValueError, PermissionError):
        return False
    return True


def _iniciador_bloqueante(notificacion_id: int) -> IniciadorRuta | None:
    """Iniciador de reinspección que todavía ocupa la clave funcional."""
    return iniciador_reinspeccion_notificacion_bloqueante(int(notificacion_id))


def asegurar_iniciador_solicitud(
    *,
    actuacion: Actuaciones,
    notificacion: Notificacion,
    fecha_origen: date,
    actor_user_id: int,
) -> tuple[IniciadorRuta, str]:
    """
    Reutiliza el iniciador bloqueante o crea uno ``PENDIENTE`` sin pool ni ruta.

    Delega en ``materializar_iniciador_reinspeccion_notificacion``, el mismo
    candado que usa la sincronización.

    Parámetros:
        actuacion: actuación de la notificación.
        notificacion: notificación cuyo vencimiento no se modifica.
        fecha_origen: fecha de la solicitud, no la de vencimiento.
        actor_user_id: usuario del JWT.

    Retorno:
        Par (iniciador, ``"existente"``, ``"creado"`` o ``"colision"``).

    Errores:
        ValueError: la actuación no tiene domicilio operativo o la notificación no está vigente.
    """
    if not actuacion.domicilio_id or notificacion.id is None or actuacion.id is None:
        raise ValueError("La notificación no tiene domicilio para planificar la visita.")
    iniciador, modo = materializar_iniciador_reinspeccion_notificacion(
        notificacion_id=int(notificacion.id),
        actuacion_id=int(actuacion.id),
        domicilio_origen_id=int(actuacion.domicilio_id),
        fecha_origen=fecha_origen,
        actor_user_id=int(actor_user_id),
        observaciones=_OBS_INICIADOR,
    )
    if iniciador is None or modo == "omitido":
        raise RuntimeError(
            "No se puede solicitar una inspección mientras el cierre administrativo esté vigente."
        )
    return iniciador, modo


def motivo_bloqueo_anulacion(iniciador: IniciadorRuta | None) -> str | None:
    """
    Motivo para rechazar edición y anulación si la visita ya está comprometida.

    Bloquea pool EN_POOL, iniciador PLANIFICADO o EN_EJECUCION, ítem de ruta
    abierto y pool ASIGNADO_A_RUTA. Un trabajo ya completado no entra en ese
    bloqueo. No modifica pool, ruta, orden de trabajo ni el ítem.

    Parámetros:
        iniciador: iniciador bloqueante, o None si no hay.

    Retorno:
        Mensaje de conflicto, o None si se puede editar o anular.
    """
    if iniciador is None:
        return None
    if (iniciador.estado_iniciador or "").upper() in _ESTADOS_INICIADOR_EN_RUTA:
        return _MSG_RUTA
    pool = (
        RutaPoolDia.query.filter(
            RutaPoolDia.iniciador_ruta_id == iniciador.id,
            RutaPoolDia.deleted_at.is_(None),
            RutaPoolDia.estado.in_(("EN_POOL", "ASIGNADO_A_RUTA")),
        )
        .order_by(RutaPoolDia.id.desc())
        .first()
    )
    if pool is not None and pool.estado == "EN_POOL":
        return _MSG_POOL
    item = (
        RutaItem.query.filter(
            RutaItem.iniciador_ruta_id == iniciador.id,
            RutaItem.deleted_at.is_(None),
            RutaItem.estado_ruta_item.in_(_ESTADOS_ITEM_ABIERTOS),
        )
        .order_by(RutaItem.id.desc())
        .first()
    )
    if item is not None or (pool is not None and pool.estado == "ASIGNADO_A_RUTA"):
        return _MSG_RUTA
    return None


def _lock_notificacion(notificacion_id: int) -> Notificacion:
    noti = (
        db.session.query(Notificacion)
        .filter(Notificacion.id == int(notificacion_id))
        .with_for_update()
        .first()
    )
    if noti is None or noti.deleted_at is not None:
        raise ValueError("No se encontró la notificación asociada a la actuación")
    return noti


def _solicitud_vigente(notificacion_id: int, expediente_id: int) -> Expediente:
    ex = db.session.get(Expediente, int(expediente_id))
    if (
        ex is None
        or ex.deleted_at is not None
        or ex.tipo_expediente != TIPO_SOLICITUD_INSPECCION
        or ex.notificacion_id != int(notificacion_id)
    ):
        raise LookupError("Solicitud de inspección no encontrada")
    return ex


def hay_otra_solicitud_vigente(notificacion_id: int, excepto_id: int) -> bool:
    """
    True si queda otra solicitud activa además de la indicada.

    Parámetros:
        notificacion_id: notificación.
        excepto_id: expediente que se está anulando.

    Retorno:
        True cuando la habilitación anticipada sigue vigente por otra fila.
    """
    otra = (
        expedientes_vigentes(
            Expediente.query.filter(
                Expediente.notificacion_id == int(notificacion_id),
                Expediente.tipo_expediente == TIPO_SOLICITUD_INSPECCION,
                Expediente.id != int(excepto_id),
            )
        ).first()
    )
    return otra is not None


def _solicitud_vigente_de_notificacion(notificacion_id: int) -> Expediente | None:
    """
    Lee con candado la solicitud activa de la notificación, si existe.

    La lectura con ``FOR UPDATE`` ve la fila que otra transacción ya confirmó
    después de esperar el candado de la notificación.

    Parámetros:
        notificacion_id: notificación ya bloqueada por el alta.

    Retorno:
        El expediente vigente, o ``None``.

    Errores:
        Ninguno.
    """
    return (
        expedientes_vigentes(
            Expediente.query.filter(
                Expediente.notificacion_id == int(notificacion_id),
                Expediente.tipo_expediente == TIPO_SOLICITUD_INSPECCION,
            )
        )
        .populate_existing()
        .with_for_update()
        .first()
    )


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


def registrar_solicitud_inspeccion(
    actuacion: Actuaciones,
    numero: str,
    fecha_expediente: date,
    anio_str: str,
) -> dict[str, Any]:
    """
    Crea la solicitud y el iniciador, sin sumar días ni mover el vencimiento.

    Parámetros:
        actuacion: actuación con notificación.
        numero: número de expediente ya normalizado.
        fecha_expediente: fecha del expediente.
        anio_str: año contable.

    Retorno:
        Mismo contrato que el alta de expediente, con ``next_state_hint``
        ``SOLICITUD_INSPECCION_REGISTRADA``.

    Errores:
        PermissionError: rol no habilitado.
        ValueError: sin notificación, sin domicilio o payload inválido.
        RuntimeError: número y año ya usados, o ya hay una solicitud vigente.
    """
    actor_id = exigir_rol_gestion_solicitud()
    if actuacion.notificacion_id is None:
        raise ValueError("La actuación no tiene notificación para solicitar la inspección")

    noti = _lock_notificacion(int(actuacion.notificacion_id))
    from app.domains.actuaciones.services.notificacion_cierre_administrativo_service import (
        _cierre_vigente_candado,
    )
    from app.domains.actuaciones.utils.cierre_administrativo_sql import MSG_SOLICITUD_CON_CIERRE

    if _cierre_vigente_candado(int(noti.id)) is not None:
        db.session.rollback()
        raise RuntimeError(MSG_SOLICITUD_CON_CIERRE)
    vencimiento_antes = noti.fecha_vencimiento
    prorroga_antes = noti.prorroga_dias

    dup = expedientes_vigentes(
        Expediente.query.filter_by(numero_expediente=numero, anio=anio_str)
    ).first()
    if dup:
        raise RuntimeError("Ese expediente ya existe")
    if _solicitud_vigente_de_notificacion(int(noti.id)) is not None:
        db.session.rollback()
        raise RuntimeError(MSG_UNA_SOLICITUD_VIGENTE)

    ex = Expediente(
        numero_expediente=numero,
        fecha_expediente=fecha_expediente,
        anio=anio_str,
        tipo_expediente=TIPO_SOLICITUD_INSPECCION,
        comprobacion_id=None,
        notificacion_id=noti.id,
        oficio_id=None,
        prorroga_dias_otorgados=None,
    )
    db.session.add(ex)
    _flush_numero_anio_unico()
    asegurar_iniciador_solicitud(
        actuacion=actuacion,
        notificacion=noti,
        fecha_origen=fecha_expediente,
        actor_user_id=actor_id,
    )
    if noti.fecha_vencimiento != vencimiento_antes or noti.prorroga_dias != prorroga_antes:
        raise RuntimeError("La solicitud de inspección no puede modificar el vencimiento")
    db.session.commit()
    return {
        "actuacion": actuacion,
        "expediente": ex,
        "source_type": "NOTIFICACION",
        "next_state_hint": "SOLICITUD_INSPECCION_REGISTRADA",
        "revoked_reinspeccion_iniciadores": 0,
        "reinspeccion_due_date": (
            noti.fecha_vencimiento.isoformat() if noti.fecha_vencimiento else None
        ),
        "plazo_dias": noti.plazo_dias,
        "prorroga_dias": noti.prorroga_dias,
    }


def actualizar_solicitud_inspeccion(
    actuacion_id: int,
    expediente_id: int,
    *,
    numero_expediente: str,
    fecha_expediente: date,
) -> dict[str, Any]:
    """
    Corrige número y fecha. No recalcula el vencimiento ni anula el iniciador.

    Si la notificación está en pool o en una ruta todavía no completada,
    rechaza el cambio y no modifica la solicitud, la ruta ni el trabajo.

    Parámetros:
        actuacion_id: actuación de contexto.
        expediente_id: solicitud vigente.
        numero_expediente: número nuevo.
        fecha_expediente: fecha nueva.

    Retorno:
        dict con ``expediente``, ``notificacion`` e ``item``.

    Errores:
        PermissionError: rol no habilitado.
        LookupError: actuación o solicitud inexistente.
        ValueError: número inválido, o hay un cierre administrativo vigente.
        RuntimeError: número y año ya usados, o la solicitud está en pool o ruta.
    """
    exigir_rol_gestion_solicitud()
    act = db.session.get(Actuaciones, int(actuacion_id))
    if act is None or act.notificacion_id is None:
        raise LookupError("Actuación no encontrada")
    noti = _lock_notificacion(int(act.notificacion_id))
    from app.domains.actuaciones.utils.cierre_administrativo_sql import (
        MSG_GESTION_CON_CIERRE,
        hay_cierre_administrativo_vigente,
    )

    if hay_cierre_administrativo_vigente(int(noti.id)):
        db.session.rollback()
        raise ValueError(MSG_GESTION_CON_CIERRE)
    ex = _solicitud_vigente(int(noti.id), int(expediente_id))
    bloqueo = motivo_bloqueo_anulacion(_iniciador_bloqueante(int(noti.id)))
    if bloqueo:
        raise RuntimeError(bloqueo)
    vencimiento_antes = noti.fecha_vencimiento
    num = acta_6(numero_expediente)
    if not num:
        raise ValueError("numero_expediente inválido")
    anio_str = str(fecha_expediente.year)
    dup = (
        expedientes_vigentes(
            Expediente.query.filter(
                Expediente.numero_expediente == num,
                Expediente.anio == anio_str,
                Expediente.id != ex.id,
            )
        ).first()
    )
    if dup:
        raise RuntimeError("Ya existe otro expediente con ese número y año")
    ex.numero_expediente = num
    ex.fecha_expediente = fecha_expediente
    ex.anio = anio_str
    db.session.add(ex)
    _flush_numero_anio_unico()
    if noti.fecha_vencimiento != vencimiento_antes:
        raise RuntimeError("Editar la solicitud no puede modificar el vencimiento")
    db.session.commit()
    return {
        "expediente": ex,
        "notificacion": noti,
        "item": serializar_solicitud(ex, notificacion_id=int(noti.id)),
    }


def _reponer_plazo_tras_anular_solicitud(
    actuacion: Actuaciones,
    notificacion: Notificacion,
    actor_user_id: int,
) -> None:
    """
    Vuelve a calcular el vencimiento desde las prórrogas activas y el iniciador que corresponda.

    No borra expedientes de prórroga ni cambia ``prorroga_dias_otorgados``.
    Si no hay prórrogas, deja el vencimiento que ya estaba guardado.
    Si el plazo resultante ya venció y no hay iniciador bloqueante, crea uno pendiente.

    Parámetros:
        actuacion: actuación de la notificación.
        notificacion: fila bloqueada de la notificación.
        actor_user_id: usuario del JWT.

    Retorno:
        None. No hace commit.

    Errores:
        ValueError: la notificación vencida no tiene domicilio para el iniciador.
    """
    from app.domains.actuaciones.services.notificacion_plazo_expediente_edit_service import (
        recalcular_vencimiento_notificacion_desde_expedientes,
    )

    hay_prorroga = (
        db.session.query(Expediente.id)
        .filter(
            Expediente.notificacion_id == int(notificacion.id),
            Expediente.tipo_expediente == "PRORROGA_NOTIFICACION",
            Expediente.deleted_at.is_(None),
        )
        .first()
        is not None
    )
    if hay_prorroga:
        recalcular_vencimiento_notificacion_desde_expedientes(notificacion)
        db.session.flush()
    hoy = date.today()
    if notificacion.fecha_vencimiento is None or notificacion.fecha_vencimiento > hoy:
        return
    if _iniciador_bloqueante(int(notificacion.id)) is not None:
        return
    if not actuacion.domicilio_id or actuacion.id is None or notificacion.fecha_vencimiento is None:
        raise ValueError("La notificación no tiene domicilio para planificar la visita.")
    materializar_iniciador_reinspeccion_notificacion(
        notificacion_id=int(notificacion.id),
        actuacion_id=int(actuacion.id),
        domicilio_origen_id=int(actuacion.domicilio_id),
        fecha_origen=notificacion.fecha_vencimiento,
        actor_user_id=int(actor_user_id),
        observaciones=(
            "Reinspección disponible porque la solicitud se anuló y el plazo de la notificación está vencido."
        ),
    )


def anular_solicitud_inspeccion(actuacion_id: int, expediente_id: int) -> dict[str, Any]:
    """
    Anula la solicitud. Las prórrogas vuelven a regir: si hay filas activas, el
    vencimiento se recalcula desde ellas, sin borrarlas ni cambiar sus días.

    Si ese plazo sigue vigente, retira el iniciador pendiente. Si la notificación
    queda vencida, deja un iniciador pendiente para reinspección, reutilizando el
    que ya exista. No asigna ruta ni pool. Si ya está en pool o en ruta, no cambia nada.

    Parámetros:
        actuacion_id: actuación de contexto.
        expediente_id: solicitud vigente.

    Retorno:
        dict con ``notificacion``, ``habilitacion_anticipada_retirada`` y el plazo que vuelve a regir.

    Errores:
        PermissionError: rol no habilitado.
        LookupError: no existe la solicitud.
        ValueError: hay un cierre administrativo vigente.
        RuntimeError: está en pool o en ruta.
    """
    actor_id = exigir_rol_gestion_solicitud()
    act = db.session.get(Actuaciones, int(actuacion_id))
    if act is None or act.notificacion_id is None:
        raise LookupError("Actuación no encontrada")
    noti = _lock_notificacion(int(act.notificacion_id))
    from app.domains.actuaciones.utils.cierre_administrativo_sql import (
        MSG_GESTION_CON_CIERRE,
        hay_cierre_administrativo_vigente,
    )

    if hay_cierre_administrativo_vigente(int(noti.id)):
        db.session.rollback()
        raise ValueError(MSG_GESTION_CON_CIERRE)
    ex = _solicitud_vigente(int(noti.id), int(expediente_id))
    iniciador = _iniciador_bloqueante(int(noti.id))
    bloqueo = motivo_bloqueo_anulacion(iniciador)
    if bloqueo:
        raise RuntimeError(bloqueo)

    ex.deleted_at = datetime.now(timezone.utc)
    db.session.add(ex)
    db.session.flush()
    if not hay_otra_solicitud_vigente(int(noti.id), int(ex.id)):
        _reponer_plazo_tras_anular_solicitud(act, noti, actor_id)
    iniciador = _iniciador_bloqueante(int(noti.id))
    hoy = date.today()
    sigue_en_plazo = noti.fecha_vencimiento is None or noti.fecha_vencimiento > hoy
    retirada = False
    if (
        iniciador is not None
        and (iniciador.estado_iniciador or "").upper() == "PENDIENTE"
        and sigue_en_plazo
        and not hay_otra_solicitud_vigente(int(noti.id), int(ex.id))
    ):
        iniciador.estado_iniciador = "ANULADO"
        iniciador.cerrado_at = iniciador.cerrado_at or datetime.now(timezone.utc).replace(tzinfo=None)
        iniciador.cerrado_motivo = iniciador.cerrado_motivo or _MOTIVO_ANULACION
        prev = (iniciador.observaciones or "").strip()
        iniciador.observaciones = f"{prev} | {_OBS_ANULACION}" if prev else _OBS_ANULACION
        db.session.add(iniciador)
        retirada = True
    db.session.flush()
    db.session.commit()
    return {
        "notificacion": noti,
        "habilitacion_anticipada_retirada": retirada,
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


def serializar_solicitud(ex: Expediente, *, notificacion_id: int) -> dict[str, Any]:
    """
    Fila de listado para una solicitud vigente.

    Parámetros:
        ex: expediente ``SOLICITUD_INSPECCION``.
        notificacion_id: notificación dueña.

    Retorno:
        dict con tipo visible, permisos de edición y de anulación.
    """
    from app.domains.actuaciones.utils.cierre_administrativo_sql import (
        MSG_GESTION_CON_CIERRE,
        hay_cierre_administrativo_vigente,
    )

    if hay_cierre_administrativo_vigente(int(notificacion_id)):
        return {
            "id": ex.id,
            "numero_expediente": ex.numero_expediente,
            "anio": ex.anio,
            "fecha_expediente": ex.fecha_expediente.isoformat() if ex.fecha_expediente else None,
            "created_at": ex.created_at.isoformat() if ex.created_at else None,
            "tipo_expediente": ex.tipo_expediente,
            "plazo_otorgado": None,
            "puede_editar": False,
            "puede_eliminar": False,
            "es_ultimo_expediente_activo": False,
            "motivo_bloqueo": MSG_GESTION_CON_CIERRE,
        }
    puede = puede_gestionar_solicitud()
    iniciador = _iniciador_bloqueante(int(notificacion_id))
    bloqueo_anular = motivo_bloqueo_anulacion(iniciador)
    motivo = None
    if not puede:
        motivo = "Solo un administrador o un usuario pueden gestionar la solicitud de inspección."
    elif bloqueo_anular:
        motivo = bloqueo_anular
    return {
        "id": ex.id,
        "numero_expediente": ex.numero_expediente,
        "anio": ex.anio,
        "fecha_expediente": ex.fecha_expediente.isoformat() if ex.fecha_expediente else None,
        "created_at": ex.created_at.isoformat() if ex.created_at else None,
        "tipo_expediente": ex.tipo_expediente,
        "plazo_otorgado": None,
        "puede_editar": puede and bloqueo_anular is None,
        "puede_eliminar": puede and bloqueo_anular is None,
        "es_ultimo_expediente_activo": False,
        "motivo_bloqueo": motivo,
    }


def listar_solicitudes_vigentes(notificacion_id: int) -> list[dict[str, Any]]:
    """
    Solicitudes activas de la notificación, sin contarlas como prórroga.

    Parámetros:
        notificacion_id: notificación.

    Retorno:
        Lista serializada, de más antigua a más nueva.
    """
    filas = (
        expedientes_vigentes(
            Expediente.query.filter(
                Expediente.notificacion_id == int(notificacion_id),
                Expediente.tipo_expediente == TIPO_SOLICITUD_INSPECCION,
            )
        )
        .order_by(Expediente.id.asc())
        .all()
    )
    return [serializar_solicitud(ex, notificacion_id=int(notificacion_id)) for ex in filas]
