"""Cierre administrativo de una notificación.

Cierra el trámite completo, con o sin expediente, sin crear visita, orden de
trabajo ni acta. No suma al indicador de reinspecciones realizadas.
El usuario sale del JWT.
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
from app.domains.actuaciones.utils.cierre_administrativo_sql import (
    ETIQUETA_MOTIVO,
    MOTIVO_DOCUMENTACION,
    MOTIVO_INICIADOR_CERRADO,
    MOTIVOS_CIERRE,
    MSG_CIERRE_VIGENTE,
    TIPO_EXPEDIENTE_CIERRE,
)
from app.domains.actuaciones.utils.solicitud_inspeccion_sql import (
    hay_solicitud_inspeccion_vigente,
)
from app.domains.rutas_trabajo.services.auth_service import get_current_user_id
from app.models import (
    Actuaciones,
    Expediente,
    IniciadorRuta,
    Notificacion,
    NotificacionCierreAdministrativo,
    RutaItem,
    RutaPoolDia,
    User,
)
from app.utils.actas import acta_6

_ROLES = frozenset({"admin", "usuario"})
_ESTADOS_EN_RUTA = frozenset({"PLANIFICADO", "EN_EJECUCION"})
_ITEMS_ABIERTOS = (
    "PENDIENTE_ASIGNACION",
    "ASIGNADO",
    "EN_PROCESO",
    "NO_REALIZADO",
)
_MSG_POOL = (
    "No se puede cerrar el trámite mientras la notificación está en el pool. "
    "Sacala por el flujo del pool. Desde aquí no se modifica la ruta, la orden "
    "de trabajo ni el trabajo."
)
_MSG_RUTA = (
    "No se puede cerrar el trámite mientras la notificación está en una ruta. "
    "Retirala por el flujo de planificación si ese flujo lo permite. Desde aquí "
    "no se modifica la ruta, la orden de trabajo ni el trabajo."
)
_MSG_VISITA = (
    "Ya hay una reinspección realizada. El cierre administrativo no la reemplaza "
    "ni modifica esa visita."
)
_MSG_LOCAL_CAMPO = (
    "La visita de campo ya cerró el origen porque el local no existe. "
    "El cierre administrativo no modifica esa reinspección."
)
_MSG_ROL = (
    "Solo un administrador o un usuario pueden cerrar, editar o anular el trámite."
)


def exigir_rol_cierre_administrativo() -> int:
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
    if (user.role or "") not in _ROLES:
        raise PermissionError(_MSG_ROL)
    return int(user.id)


def puede_gestionar_cierre() -> bool:
    """
    True si el usuario del JWT puede registrar, editar o anular el cierre.

    Retorno:
        False si no hay sesión válida o el rol no está habilitado.
    """
    try:
        exigir_rol_cierre_administrativo()
    except (ValueError, PermissionError):
        return False
    return True


def _lock_notificacion(notificacion_id: int) -> Notificacion:
    noti = (
        db.session.query(Notificacion)
        .filter(Notificacion.id == int(notificacion_id))
        .with_for_update()
        .populate_existing()
        .first()
    )
    if noti is None or noti.deleted_at is not None:
        raise ValueError("No se encontró la notificación asociada a la actuación")
    return noti


def _cierre_vigente_candado(notificacion_id: int) -> NotificacionCierreAdministrativo | None:
    """Lee con candado el cierre sin anular. Ve la fila que otra transacción ya confirmó."""
    return (
        db.session.query(NotificacionCierreAdministrativo)
        .filter(
            NotificacionCierreAdministrativo.notificacion_id == int(notificacion_id),
            NotificacionCierreAdministrativo.anulado_at.is_(None),
        )
        .populate_existing()
        .with_for_update()
        .first()
    )


def _actuacion_de_notificacion(actuacion_id: int) -> Actuaciones:
    act = db.session.get(Actuaciones, int(actuacion_id))
    if act is None or act.notificacion_id is None:
        raise LookupError("Actuación no encontrada")
    return act


def _visita_realizada(notificacion_id: int) -> bool:
    """True solo si hay un cierre de visita REALIZADO o un iniciador CUMPLIDO."""
    nid = int(notificacion_id)
    cumplido = (
        db.session.query(IniciadorRuta.id)
        .filter(
            IniciadorRuta.notificacion_id == nid,
            IniciadorRuta.deleted_at.is_(None),
            IniciadorRuta.tipo_iniciador == "REINSPECCION_NOTIFICACION",
            IniciadorRuta.estado_iniciador == "CUMPLIDO",
        )
        .limit(1)
        .first()
    )
    if cumplido is not None:
        return True
    realizado = (
        db.session.query(RutaItem.id)
        .join(IniciadorRuta, RutaItem.iniciador_ruta_id == IniciadorRuta.id)
        .filter(
            IniciadorRuta.notificacion_id == nid,
            IniciadorRuta.deleted_at.is_(None),
            RutaItem.deleted_at.is_(None),
            RutaItem.estado_ruta_item == "FINALIZADO",
            RutaItem.estado_ejecucion == "REALIZADO",
        )
        .limit(1)
        .first()
    )
    return realizado is not None


def _tiene_cierre_de_campo_local_inexistente(notificacion_id: int) -> bool:
    fila = (
        db.session.query(IniciadorRuta.id)
        .filter(
            IniciadorRuta.notificacion_id == int(notificacion_id),
            IniciadorRuta.deleted_at.is_(None),
            IniciadorRuta.tipo_iniciador == "REINSPECCION_NOTIFICACION",
            IniciadorRuta.estado_iniciador == "CERRADO_NO_EXISTE_LOCAL",
        )
        .populate_existing()
        .with_for_update()
        .limit(1)
        .first()
    )
    return fila is not None


def _motivo_bloqueo_planificacion(iniciador: IniciadorRuta | None) -> str | None:
    """
    Rechaza el cierre si el trabajo está en pool o en una ruta.

    No borra el pool, el ítem ni la orden de trabajo. Un trabajo ya finalizado
    sin ítem abierto no entra aquí.
    """
    if iniciador is None:
        return None
    if (iniciador.estado_iniciador or "").upper() in _ESTADOS_EN_RUTA:
        return _MSG_RUTA
    pool = (
        RutaPoolDia.query.filter(
            RutaPoolDia.iniciador_ruta_id == iniciador.id,
            RutaPoolDia.deleted_at.is_(None),
            RutaPoolDia.estado.in_(("EN_POOL", "ASIGNADO_A_RUTA")),
        )
        .order_by(RutaPoolDia.id.desc())
        .populate_existing()
        .with_for_update()
        .first()
    )
    if pool is not None and pool.estado == "EN_POOL":
        return _MSG_POOL
    item = (
        RutaItem.query.filter(
            RutaItem.iniciador_ruta_id == iniciador.id,
            RutaItem.deleted_at.is_(None),
            RutaItem.estado_ruta_item.in_(_ITEMS_ABIERTOS),
        )
        .order_by(RutaItem.id.desc())
        .first()
    )
    if item is not None or (pool is not None and pool.estado == "ASIGNADO_A_RUTA"):
        return _MSG_RUTA
    return None


def _rechazar_si_no_se_puede_cerrar(notificacion_id: int, iniciador: IniciadorRuta | None) -> None:
    if iniciador is not None and (iniciador.estado_iniciador or "").upper() == "CUMPLIDO":
        raise RuntimeError(_MSG_VISITA)
    if _visita_realizada(notificacion_id):
        raise RuntimeError(_MSG_VISITA)
    if _tiene_cierre_de_campo_local_inexistente(notificacion_id):
        raise RuntimeError(_MSG_LOCAL_CAMPO)
    bloqueo = _motivo_bloqueo_planificacion(iniciador)
    if bloqueo:
        raise RuntimeError(bloqueo)


def _normalizar_motivo(motivo: str) -> str:
    code = (motivo or "").strip().upper()
    if code not in MOTIVOS_CIERRE:
        raise ValueError("El motivo de cierre no es válido.")
    return code


def _datos_expediente(
    numero: str | None,
    fecha: date | None,
) -> tuple[str, date, str] | None:
    """Número y fecha van juntos. Vacío significa que no hay expediente."""
    numero_txt = (numero or "").strip()
    if not numero_txt and fecha is None:
        return None
    if not numero_txt or fecha is None:
        raise ValueError("Si cargás un expediente, completá número y fecha.")
    numero_norm = acta_6(numero_txt)
    if not numero_norm:
        raise ValueError("El número de expediente no es válido.")
    return numero_norm, fecha, f"{int(fecha.year):04d}"


def _flush_numero_anio_unico() -> None:
    """Confirma el número en la transacción. Si otro activo ganó la carrera, no deja dos filas."""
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


def _expediente_ocupado(numero: str, anio: str, excepto_id: int | None) -> Expediente | None:
    q = expedientes_vigentes(
        Expediente.query.filter_by(numero_expediente=numero, anio=anio)
    )
    if excepto_id is not None:
        q = q.filter(Expediente.id != int(excepto_id))
    return q.first()


def _crear_expediente(
    noti: Notificacion,
    numero: str,
    fecha: date,
    anio: str,
) -> Expediente:
    if _expediente_ocupado(numero, anio, None) is not None:
        raise RuntimeError("Ese expediente ya existe")
    ex = Expediente(
        numero_expediente=numero,
        fecha_expediente=fecha,
        anio=anio,
        tipo_expediente=TIPO_EXPEDIENTE_CIERRE,
        comprobacion_id=None,
        notificacion_id=noti.id,
        oficio_id=None,
        prorroga_dias_otorgados=None,
    )
    db.session.add(ex)
    _flush_numero_anio_unico()
    return ex


def _cerrar_iniciador_libre(iniciador: IniciadorRuta | None) -> None:
    """Pasa a CERRADO un iniciador que no está en pool ni en ruta. No crea uno nuevo."""
    if iniciador is None:
        return
    if (iniciador.estado_iniciador or "").upper() in _ESTADOS_EN_RUTA:
        return
    if iniciador.estado_iniciador in {"ANULADO", "CERRADO", "CERRADO_NO_EXISTE_LOCAL", "CUMPLIDO"}:
        return
    iniciador.estado_iniciador = "CERRADO"
    iniciador.cerrado_motivo = MOTIVO_INICIADOR_CERRADO
    iniciador.cerrado_at = datetime.now(timezone.utc)
    db.session.add(iniciador)


def _nombre_usuario(user_id: int | None) -> str | None:
    if user_id is None:
        return None
    user = db.session.get(User, int(user_id))
    if user is None:
        return None
    return (user.username or "").strip() or None


def serializar_cierre(cierre: NotificacionCierreAdministrativo) -> dict[str, Any]:
    """
    DTO del cierre para historial y para la edición.

    No incluye orden de trabajo, acta ni inspector: no hubo visita.

    Parámetros:
        cierre: fila vigente o anulada.

    Retorno:
        Motivo, fechas, responsables y expediente si sigue activo.
    """
    ex = cierre.expediente if cierre.expediente_id is not None else None
    if ex is not None and ex.deleted_at is not None and cierre.anulado_at is None:
        ex = None
    documentacion = cierre.motivo == MOTIVO_DOCUMENTACION
    return {
        "id": int(cierre.id),
        "notificacion_id": int(cierre.notificacion_id),
        "motivo": cierre.motivo,
        "motivo_etiqueta": ETIQUETA_MOTIVO.get(cierre.motivo, cierre.motivo),
        "vigente": cierre.anulado_at is None,
        "documentacion_presentada": documentacion,
        "created_at": cierre.created_at.isoformat() if cierre.created_at else None,
        "created_by_user_id": int(cierre.created_by_user_id),
        "created_by_username": _nombre_usuario(cierre.created_by_user_id),
        "anulado_at": cierre.anulado_at.isoformat() if cierre.anulado_at else None,
        "anulado_by_user_id": (
            int(cierre.anulado_by_user_id) if cierre.anulado_by_user_id else None
        ),
        "anulado_by_username": _nombre_usuario(cierre.anulado_by_user_id),
        "expediente_id": int(ex.id) if ex is not None else None,
        "numero_expediente": ex.numero_expediente if ex is not None else None,
        "fecha_expediente": (
            ex.fecha_expediente.isoformat() if ex is not None and ex.fecha_expediente else None
        ),
        "anio_expediente": ex.anio if ex is not None else None,
        "puede_editar": cierre.anulado_at is None and puede_gestionar_cierre(),
        "puede_anular": cierre.anulado_at is None and puede_gestionar_cierre(),
        "puede_desvincular_expediente": (
            cierre.anulado_at is None and ex is not None and puede_gestionar_cierre()
        ),
    }


def obtener_cierre_administrativo(actuacion_id: int) -> dict[str, Any]:
    """
    Devuelve el cierre vigente, si existe.

    Parámetros:
        actuacion_id: actuación de la notificación.

    Retorno:
        ``cierre`` nulo cuando no hay uno vigente, y si el rol puede gestionarlo.

    Errores:
        LookupError: la actuación no existe o no tiene notificación.
        PermissionError: el rol no puede consultar este cierre.
    """
    exigir_rol_cierre_administrativo()
    act = _actuacion_de_notificacion(actuacion_id)
    cierre = (
        NotificacionCierreAdministrativo.query.filter(
            NotificacionCierreAdministrativo.notificacion_id == int(act.notificacion_id),
            NotificacionCierreAdministrativo.anulado_at.is_(None),
        )
        .order_by(NotificacionCierreAdministrativo.id.desc())
        .first()
    )
    return {
        "cierre": serializar_cierre(cierre) if cierre is not None else None,
        "puede_gestionar": True,
    }


def registrar_cierre_administrativo(
    actuacion_id: int,
    *,
    motivo: str,
    numero_expediente: str | None,
    fecha_expediente: date | None,
) -> dict[str, Any]:
    """
    Cierra la notificación completa en la misma transacción que el expediente.

    El expediente es opcional. Si se informa, se graba junto con el cierre:
    si el número ya existe, no queda ni el expediente ni el cierre.
    No crea inspección, reinspección, orden de trabajo ni acta, y no cambia
    el vencimiento.

    Parámetros:
        actuacion_id: actuación de la notificación.
        motivo: código del catálogo.
        numero_expediente: número opcional.
        fecha_expediente: fecha opcional, obligatoria si hay número.

    Retorno:
        DTO del cierre confirmado.

    Errores:
        PermissionError: rol no habilitado.
        LookupError: actuación inexistente.
        ValueError: motivo o expediente incompletos.
        RuntimeError: ya hay un cierre vigente, el número está usado, la
            notificación está en pool o ruta, o ya hubo una visita.
    """
    actor_id = exigir_rol_cierre_administrativo()
    motivo_code = _normalizar_motivo(motivo)
    datos = _datos_expediente(numero_expediente, fecha_expediente)
    act = _actuacion_de_notificacion(actuacion_id)
    noti = _lock_notificacion(int(act.notificacion_id))
    vencimiento = noti.fecha_vencimiento
    prorroga = noti.prorroga_dias
    if _cierre_vigente_candado(int(noti.id)) is not None:
        db.session.rollback()
        raise RuntimeError(MSG_CIERRE_VIGENTE)
    iniciador = iniciador_reinspeccion_notificacion_bloqueante(
        int(noti.id),
        for_update=True,
    )
    _rechazar_si_no_se_puede_cerrar(int(noti.id), iniciador)
    expediente = None
    if datos is not None:
        numero, fecha, anio = datos
        expediente = _crear_expediente(noti, numero, fecha, anio)
    cierre = NotificacionCierreAdministrativo(
        notificacion_id=int(noti.id),
        motivo=motivo_code,
        expediente_id=int(expediente.id) if expediente is not None else None,
        created_by_user_id=actor_id,
        vigente_notificacion_id=int(noti.id),
    )
    db.session.add(cierre)
    try:
        db.session.flush()
    except IntegrityError:
        db.session.rollback()
        raise RuntimeError(MSG_CIERRE_VIGENTE) from None
    except OperationalError as exc:
        codigo = exc.orig.args[0] if getattr(exc, "orig", None) is not None else None
        if codigo != 1213:
            raise
        db.session.rollback()
        raise RuntimeError("Ese expediente ya existe") from None
    _cerrar_iniciador_libre(iniciador)
    if noti.fecha_vencimiento != vencimiento or noti.prorroga_dias != prorroga:
        db.session.rollback()
        raise RuntimeError("El cierre administrativo no puede modificar el vencimiento")
    db.session.commit()
    return {"cierre": serializar_cierre(cierre), "notificacion": noti}


def _aplicar_expediente_en_edicion(
    noti: Notificacion,
    cierre: NotificacionCierreAdministrativo,
    *,
    numero_expediente: str | None,
    fecha_expediente: date | None,
    quitar_expediente: bool,
) -> None:
    if quitar_expediente and ((numero_expediente or "").strip() or fecha_expediente is not None):
        raise ValueError(
            "Para sacar el expediente usá la desvinculación, sin cargar otro número en el mismo paso."
        )
    if quitar_expediente:
        _desvincular_expediente_en_sesion(cierre)
        return
    datos = _datos_expediente(numero_expediente, fecha_expediente)
    if datos is None:
        return
    numero, fecha, anio = datos
    actual = None
    if cierre.expediente_id is not None:
        actual = db.session.get(Expediente, int(cierre.expediente_id))
        if actual is not None and actual.deleted_at is not None:
            actual = None
    if actual is None:
        nuevo = _crear_expediente(noti, numero, fecha, anio)
        cierre.expediente_id = int(nuevo.id)
        return
    if actual.tipo_expediente != TIPO_EXPEDIENTE_CIERRE or actual.notificacion_id != int(noti.id):
        raise RuntimeError("El expediente vinculado no pertenece a este cierre.")
    if actual.comprobacion_id is not None or actual.oficio_id is not None:
        raise RuntimeError("Ese expediente está vinculado a otro trámite y no se modifica desde aquí.")
    if _expediente_ocupado(numero, anio, int(actual.id)) is not None:
        raise RuntimeError("Ese expediente ya existe")
    actual.numero_expediente = numero
    actual.fecha_expediente = fecha
    actual.anio = anio
    db.session.add(actual)
    _flush_numero_anio_unico()


def actualizar_cierre_administrativo(
    actuacion_id: int,
    *,
    motivo: str,
    numero_expediente: str | None,
    fecha_expediente: date | None,
    quitar_expediente: bool = False,
) -> dict[str, Any]:
    """
    Corrige motivo y expediente. No reabre la notificación.

    Parámetros:
        actuacion_id: actuación de la notificación.
        motivo: código del catálogo.
        numero_expediente: nuevo número, o vacío para no tocarlo.
        fecha_expediente: nueva fecha, obligatoria si hay número.
        quitar_expediente: si es True, desvincula y no acepta otro número.

    Retorno:
        DTO del cierre, que sigue vigente.

    Errores:
        PermissionError, LookupError, ValueError, RuntimeError.
    """
    exigir_rol_cierre_administrativo()
    motivo_code = _normalizar_motivo(motivo)
    act = _actuacion_de_notificacion(actuacion_id)
    noti = _lock_notificacion(int(act.notificacion_id))
    vencimiento = noti.fecha_vencimiento
    cierre = _cierre_vigente_candado(int(noti.id))
    if cierre is None:
        raise LookupError("No hay un cierre administrativo vigente para editar.")
    cierre.motivo = motivo_code
    _aplicar_expediente_en_edicion(
        noti,
        cierre,
        numero_expediente=numero_expediente,
        fecha_expediente=fecha_expediente,
        quitar_expediente=quitar_expediente,
    )
    db.session.add(cierre)
    if noti.fecha_vencimiento != vencimiento:
        db.session.rollback()
        raise RuntimeError("Editar el cierre no puede modificar el vencimiento")
    db.session.commit()
    return {"cierre": serializar_cierre(cierre), "notificacion": noti}


def _liberar_numero_al_anular(cierre: NotificacionCierreAdministrativo) -> None:
    """
    Marca como eliminado el expediente de este cierre para liberar número y año.

    Conserva ``expediente_id`` como antecedente. No toca una comprobación ni un oficio.
    """
    if cierre.expediente_id is None:
        return
    ex = db.session.get(Expediente, int(cierre.expediente_id))
    if ex is None or ex.deleted_at is not None:
        return
    if (
        ex.tipo_expediente != TIPO_EXPEDIENTE_CIERRE
        or ex.notificacion_id != int(cierre.notificacion_id)
        or ex.comprobacion_id is not None
        or ex.oficio_id is not None
    ):
        return
    ex.deleted_at = datetime.now(timezone.utc)
    db.session.add(ex)


def _desvincular_expediente_en_sesion(cierre: NotificacionCierreAdministrativo) -> None:
    """
    Soft-delete del expediente de este cierre y deja el cierre vigente.

    No toca comprobaciones ni oficios. El número queda libre para una fila nueva.
    """
    if cierre.expediente_id is None:
        raise ValueError("Este cierre no tiene un expediente para desvincular.")
    ex = db.session.get(Expediente, int(cierre.expediente_id))
    if ex is None or ex.deleted_at is not None:
        cierre.expediente_id = None
        db.session.add(cierre)
        return
    if ex.tipo_expediente != TIPO_EXPEDIENTE_CIERRE or ex.notificacion_id != int(cierre.notificacion_id):
        raise RuntimeError("El expediente vinculado no pertenece a este cierre.")
    if ex.comprobacion_id is not None or ex.oficio_id is not None:
        raise RuntimeError("Ese expediente está vinculado a otro trámite y no se libera desde aquí.")
    ex.deleted_at = datetime.now(timezone.utc)
    db.session.add(ex)
    cierre.expediente_id = None
    db.session.add(cierre)


def desvincular_expediente_cierre(actuacion_id: int) -> dict[str, Any]:
    """
    Libera el número del expediente y deja el cierre vigente.

    Hace falta esta confirmación cuando el número se cargó en la notificación
    equivocada. No anula el cierre ni mueve la fila a otra notificación.

    Parámetros:
        actuacion_id: actuación de la notificación.

    Retorno:
        DTO del cierre, sin expediente.

    Errores:
        PermissionError, LookupError, ValueError, RuntimeError.
    """
    exigir_rol_cierre_administrativo()
    act = _actuacion_de_notificacion(actuacion_id)
    noti = _lock_notificacion(int(act.notificacion_id))
    cierre = _cierre_vigente_candado(int(noti.id))
    if cierre is None:
        raise LookupError("No hay un cierre administrativo vigente.")
    _desvincular_expediente_en_sesion(cierre)
    db.session.commit()
    return {"cierre": serializar_cierre(cierre), "notificacion": noti}


def anular_cierre_administrativo(actuacion_id: int) -> dict[str, Any]:
    """
    Anula el cierre y devuelve la notificación a la bandeja que corresponda.

    Conserva el cierre, quién lo anuló y el expediente usado. El número y el año
    quedan libres para otra fila activa. No borra ni reetiqueta un expediente de
    comprobación u oficio. No asigna pool, grupo, ruta ni inspector. Si está
    vencida o tiene una solicitud vigente, deja un único iniciador pendiente.
    Si sigue en plazo y no hay solicitud, no crea iniciador.

    Parámetros:
        actuacion_id: actuación de la notificación.

    Retorno:
        DTO del cierre anulado.

    Errores:
        PermissionError, LookupError, RuntimeError si una visita ya cerró el origen.
    """
    actor_id = exigir_rol_cierre_administrativo()
    act = _actuacion_de_notificacion(actuacion_id)
    noti = _lock_notificacion(int(act.notificacion_id))
    vencimiento = noti.fecha_vencimiento
    cierre = _cierre_vigente_candado(int(noti.id))
    if cierre is None:
        raise LookupError("No hay un cierre administrativo vigente para anular.")
    if _visita_realizada(int(noti.id)) or _tiene_cierre_de_campo_local_inexistente(int(noti.id)):
        raise RuntimeError(_MSG_VISITA)
    cierre.anulado_at = datetime.now(timezone.utc)
    cierre.anulado_by_user_id = actor_id
    cierre.vigente_notificacion_id = None
    db.session.add(cierre)
    _liberar_numero_al_anular(cierre)
    db.session.flush()
    _reponer_tras_anular(act, noti, actor_id)
    if noti.fecha_vencimiento != vencimiento:
        db.session.rollback()
        raise RuntimeError("Anular el cierre no puede modificar el vencimiento")
    db.session.commit()
    return {"cierre": serializar_cierre(cierre), "notificacion": noti}


def _reponer_tras_anular(act: Actuaciones, noti: Notificacion, actor_id: int) -> None:
    """
    Deja un iniciador pendiente solo si la notificación vuelve a reinspección.

    El cierre ya está marcado como anulado, así el sync y esta función no lo
    ven vigente. No toca un iniciador que esté en ruta.
    """
    hoy = date.today()
    solicitud = hay_solicitud_inspeccion_vigente(int(noti.id))
    vencida = noti.fecha_vencimiento is not None and noti.fecha_vencimiento <= hoy
    if not solicitud and not vencida:
        return
    iniciador = iniciador_reinspeccion_notificacion_bloqueante(
        int(noti.id),
        for_update=True,
    )
    if iniciador is not None:
        return
    if not act.domicilio_id or act.id is None:
        raise ValueError("La notificación no tiene domicilio para volver a la reinspección.")
    fecha_origen = noti.fecha_vencimiento or hoy
    creado, modo = materializar_iniciador_reinspeccion_notificacion(
        notificacion_id=int(noti.id),
        actuacion_id=int(act.id),
        domicilio_origen_id=int(act.domicilio_id),
        fecha_origen=fecha_origen,
        actor_user_id=int(actor_id),
        observaciones="Reapertura por anulación del cierre administrativo. Sin asignación de ruta.",
    )
    if creado is None or modo == "omitido":
        return
    if creado.estado_iniciador != "PENDIENTE":
        return
