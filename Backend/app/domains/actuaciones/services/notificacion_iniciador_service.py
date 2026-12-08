from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
import logging
import os

from sqlalchemy import and_, exists, func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import aliased

from app.database import db
from app.domains.rutas_trabajo.services.auth_service import resolve_actor_user_id, validate_actor_user_id
from app.models import (
    Actuaciones,
    Domicilio,
    Expediente,
    IniciadorRuta,
    Notificacion,
    OrdenTrabajo,
    RutaItem,
)
from app.models.notificacion_motivo import notificacion_motivo
from app.domains.rutas_trabajo.services.iniciador_domicilio_service import (
    resolve_domicilio_operativo_para_iniciador,
)
from app.domains.rutas_trabajo.services.iniciador_policy_service import (
    inactive_estados,
    priority_for_tipo,
)
from app.domains.actuaciones.utils.actuaciones_bandeja_eager import apply_bandeja_grid_eager
from app.domains.actuaciones.utils.actuacion_base_workflow_documental import (
    actuacion_equivale_a_inspeccion_para_workflow_documental,
    filtro_sql_actuacion_base_workflow_documental,
)
from app.domains.actuaciones.utils.notificacion_motivo_composicion import (
    criterio_sql_motivo_composicion,
)
from app.domains.actuaciones.utils.cierre_administrativo_sql import (
    criterio_cierre_administrativo_vigente,
)
from app.domains.actuaciones.utils.solicitud_inspeccion_sql import (
    TIPO_SOLICITUD_INSPECCION,
    criterio_solicitud_inspeccion_vigente,
)
from app.utils.actas import acta_6

logger = logging.getLogger(__name__)

# --- PR3 política de negocio (actuación mixta notificación + comprobación) ---
# Gestión y expediente operan por canal en paralelo (PR1/PR2). La materialización de
# REINSPECCION_NOTIFICACION por notificación vencida **no** se suprime por tener
# `comprobacion_id` en la misma INSPECCION: el plazo de la notificación sigue siendo un
# compromiso operativo independiente. Idempotencia: una fila bloqueante por `notificacion_id`
# (índice único + prefiltro en sync). Iniciadores de otros tipos/canales (p. ej. oficio) no
# compiten con esa clave.


@dataclass(frozen=True)
class SyncReinspeccionNotificacionOutcome:
    """
    Métricas operativas de una corrida de sync (Fase C: trazabilidad).
    No modifica reglas de negocio ni idempotencia (Fases A/B).

    revoked:
        Iniciadores `REINSPECCION_NOTIFICACION` en `PENDIENTE` anulados en esta corrida
        porque la notificación dejó de estar vencida operativa (reconciliación).
    """

    created: int
    eligible_notificaciones: int
    skipped_already_blocking: int
    collisions_idempotent: int
    revoked: int = 0


def materializacion_notificacion_vencida_on_read_enabled() -> bool:
    """
    Compatibilidad transitoria (Fase C): si es True, algunos GET pueden disparar sync.

    Desaconsejado en producción; usar CLI / scheduler. Variable: `SYNC_NOTIFICACIONES_VENCIDAS_ON_READ`.
    """
    return os.environ.get("SYNC_NOTIFICACIONES_VENCIDAS_ON_READ", "").strip().lower() in (
        "1",
        "true",
        "yes",
    )


_ESTADOS_INICIADOR_BANDEJA_REINSPECCION_NOTIF = ("PENDIENTE", "PLANIFICADO")


def estado_bloquea_nueva_materializacion_reinspeccion_notificacion(estado_iniciador: str | None) -> bool:
    """
    Indica si un iniciador `REINSPECCION_NOTIFICACION` en ese estado impide crear otro
    para la misma notificación (idempotencia en aplicación).

    Política (Fase A, alineada a `inactive_estados()`):
    - **No bloquean** (se puede materializar de nuevo si el flujo lo permite): `ANULADO`,
      `CERRADO`, `CERRADO_NO_EXISTE_LOCAL`.
    - **Bloquean** (no se crea duplicado mientras exista uno así): `PENDIENTE`, `PLANIFICADO`,
      `EN_EJECUCION`, `CUMPLIDO`, `NO_REALIZADO_REPROGRAMAR`.

    Si `estado_iniciador` es None, se considera que no bloquea (no hay fila).
    """
    if estado_iniciador is None:
        return False
    return estado_iniciador not in inactive_estados()


def elegir_actuacion_base_inspeccion_para_notificacion(
    candidates: list[Actuaciones],
) -> Actuaciones | None:
    """
    Elige la actuación base de nueva inspección para materializar el iniciador por notificación vencida.

    Regla explícita (Fase A): si hay varias actuaciones elegibles para la misma
    notificación, se usa **la de mayor `id`** (la más reciente en inserción).
    """
    elegibles = [
        a for a in candidates if actuacion_equivale_a_inspeccion_para_workflow_documental(a)
    ]
    if not elegibles:
        return None
    return max(elegibles, key=lambda a: a.id)


def _agrupar_eligible_por_notificacion_id(
    actuaciones: list[Actuaciones],
) -> dict[int, Actuaciones]:
    """
    Agrupa actuaciones elegibles por `notificacion_id` y aplica `elegir_actuacion_base_inspeccion_para_notificacion`
    en cada grupo (un solo acto base por notificación).
    """
    by_nid: dict[int, list[Actuaciones]] = defaultdict(list)
    for act in actuaciones:
        if act.notificacion_id is None:
            continue
        by_nid[int(act.notificacion_id)].append(act)
    return {
        nid: elegir_actuacion_base_inspeccion_para_notificacion(acts)
        for nid, acts in by_nid.items()
    }


def _subq_reinsp_misma_notificacion():
    """Existe actuación REINSPECCION con el mismo ``notificacion_id`` que la fila base."""
    A2 = aliased(Actuaciones)
    return exists().where(
        and_(
            A2.notificacion_id == Actuaciones.notificacion_id,
            A2.tipo == "REINSPECCION",
        )
    )


def _subq_reinsp_via_ruta_item_iniciador():
    """
    Existe RutaItem activo del iniciador con actuación de trabajo tipo REINSPECCION,
    aunque esa actuación tenga ``notificacion_id`` NULL (reinspección huérfana en datos).
    """
    A_rein = aliased(Actuaciones)
    return exists().where(
        and_(
            RutaItem.iniciador_ruta_id == IniciadorRuta.id,
            RutaItem.deleted_at.is_(None),
            RutaItem.actuacion_id.isnot(None),
            RutaItem.actuacion_id == A_rein.id,
            A_rein.tipo == "REINSPECCION",
        )
    )


def _subq_reinsp_exitosa_misma_notificacion():
    """
    Existe reinspección **realizada** (ítem FINALIZADO + REALIZADO) para la misma notificación.

    No cuenta intentos NO_REALIZADO reencolables (LOCAL CERRADO, CLIMA, etc.).
    """
    A2 = aliased(Actuaciones)
    return exists().where(
        and_(
            A2.notificacion_id == Actuaciones.notificacion_id,
            A2.tipo == "REINSPECCION",
            exists().where(
                and_(
                    RutaItem.actuacion_id == A2.id,
                    RutaItem.deleted_at.is_(None),
                    RutaItem.estado_ruta_item == "FINALIZADO",
                    RutaItem.estado_ejecucion == "REALIZADO",
                )
            ),
        )
    )


def _subq_reinsp_via_ruta_item_bloqueante_iniciador():
    """
    Ítem de ruta del iniciador que bloquea aparición en bandeja operativa.

    Bloquea visita EN_PROCESO o reinspección exitosa. No bloquea intentos
    FINALIZADO + NO_REALIZADO reencolables.
    """
    A_rein = aliased(Actuaciones)
    return exists().where(
        and_(
            RutaItem.iniciador_ruta_id == IniciadorRuta.id,
            RutaItem.deleted_at.is_(None),
            RutaItem.actuacion_id.isnot(None),
            RutaItem.actuacion_id == A_rein.id,
            A_rein.tipo == "REINSPECCION",
            or_(
                RutaItem.estado_ruta_item == "EN_PROCESO",
                and_(
                    RutaItem.estado_ruta_item == "FINALIZADO",
                    RutaItem.estado_ejecucion == "REALIZADO",
                ),
            ),
        )
    )


def _subq_reinsp_via_ruta_item_misma_notificacion():
    """
    Para elegibilidad de sync: existe iniciador REINSPECCION_NOTIFICACION de la misma
    notificación con ítem de ruta apuntando a actuación REINSPECCION.
    """
    A_rein = aliased(Actuaciones)
    Ini = aliased(IniciadorRuta)
    return exists().where(
        and_(
            Ini.notificacion_id == Actuaciones.notificacion_id,
            Ini.tipo_iniciador == "REINSPECCION_NOTIFICACION",
            Ini.deleted_at.is_(None),
            RutaItem.iniciador_ruta_id == Ini.id,
            RutaItem.deleted_at.is_(None),
            RutaItem.actuacion_id.isnot(None),
            RutaItem.actuacion_id == A_rein.id,
            A_rein.tipo == "REINSPECCION",
        )
    )


def _eligible_inspecciones_vencidas() -> list[Actuaciones]:
    """
    Retorna actuaciones base de nueva inspección elegibles para crear iniciador por
    vencimiento de notificación.

    Puede haber **varias filas** por el mismo `notificacion_id`; la elección de una sola
    actuación base por notificación se hace en `_agrupar_eligible_por_notificacion_id`
    (mayor `id`).

    Elegibilidad:
    - notificación no borrada.
    - fecha_vencimiento no nula y <= hoy.
    - actuación base: ``INSPECCION`` o ``VERIFICAR E INFORMAR`` con ``realizo_nueva_inspeccion``.
    - domicilio operativo (domicilio_id no nulo y domicilio no soft-deleteado).
    - sin reinspección ya registrada para la misma notificación.

    **Actuación mixta** (misma fila con ``notificacion_id`` y ``comprobacion_id``): sigue siendo
    elegible si cumple lo anterior (canal notificación en paralelo al de comprobación; PR3).
    """
    today = date.today()
    subq_reinsp = _subq_reinsp_misma_notificacion()
    subq_reinsp_via_ruta = _subq_reinsp_via_ruta_item_misma_notificacion()
    return (
        Actuaciones.query.join(Notificacion, Notificacion.id == Actuaciones.notificacion_id)
        .join(Domicilio, Domicilio.id == Actuaciones.domicilio_id)
        .filter(filtro_sql_actuacion_base_workflow_documental())
        .filter(Actuaciones.notificacion_id.isnot(None))
        .filter(Actuaciones.domicilio_id.isnot(None))
        .filter(Domicilio.deleted_at.is_(None))
        .filter(Notificacion.deleted_at.is_(None))
        .filter(Notificacion.fecha_vencimiento.isnot(None))
        .filter(Notificacion.fecha_vencimiento <= today)
        .filter(~subq_reinsp)
        .filter(~subq_reinsp_via_ruta)
        .filter(~criterio_cierre_administrativo_vigente(Notificacion.id))
        .all()
    )


def iniciador_reinspeccion_notificacion_bloqueante(
    notificacion_id: int,
    *,
    for_update: bool = False,
) -> IniciadorRuta | None:
    """
    Devuelve el iniciador de reinspección que todavía impide crear otro.

    Parámetros:
        notificacion_id: notificación dueña de la clave funcional.
        for_update: si es True, la lectura bloquea y ve la última fila confirmada.
            Hace falta después de ``lock_notificacion_para_reinspeccion``: un
            ``SELECT`` normal, en REPEATABLE READ, sigue la foto tomada por
            cualquier lectura anterior de la transacción.

    Retorno:
        El iniciador bloqueante de mayor id, o None.

    Errores:
        Ninguno. No crea ni confirma la transacción.
    """
    query = IniciadorRuta.query.filter(
        IniciadorRuta.notificacion_id == int(notificacion_id),
        IniciadorRuta.tipo_iniciador == "REINSPECCION_NOTIFICACION",
        IniciadorRuta.deleted_at.is_(None),
        IniciadorRuta.estado_iniciador.notin_(inactive_estados()),
    ).order_by(IniciadorRuta.id.desc())
    if for_update:
        query = query.with_for_update().populate_existing()
    return query.first()


def lock_notificacion_para_reinspeccion(notificacion_id: int) -> Notificacion:
    """
    Bloquea la fila de la notificación para ordenar las altas del iniciador.

    Solicitud y sincronización tienen que pasar por aquí antes de decidir si
    insertan. El candado se sostiene hasta el commit de la transacción llamadora.

    Parámetros:
        notificacion_id: notificación a reservar.

    Retorno:
        Fila de notificación bloqueada.

    Errores:
        ValueError: la notificación no existe o está borrada.
    """
    noti = (
        db.session.query(Notificacion)
        .filter(Notificacion.id == int(notificacion_id))
        .with_for_update()
        .populate_existing()
        .first()
    )
    if noti is None or noti.deleted_at is not None:
        raise ValueError("No se encontró la notificación para materializar la reinspección")
    return noti


def materializar_iniciador_reinspeccion_notificacion(
    *,
    notificacion_id: int,
    actuacion_id: int,
    domicilio_origen_id: int,
    fecha_origen: date,
    actor_user_id: int,
    observaciones: str,
) -> tuple[IniciadorRuta | None, str]:
    """
    Reutiliza el iniciador bloqueante o crea uno ``PENDIENTE``.

    Orden, igual para solicitud y sincronización: bloquea la notificación y
    recién ahí lee el iniciador con ``FOR UPDATE``. Esa lectura ve lo que otra
    transacción confirmó mientras esta esperaba el candado, aunque la
    transacción ya hubiera leído otras tablas. El domicilio se resuelve solo
    si va a crear, con el candado todavía tomado.

    No borra duplicados que ya existían. Si hay varios bloqueantes, reutiliza
    el de mayor id y no agrega otro. No hace commit.

    Parámetros:
        notificacion_id: notificación de la reinspección.
        actuacion_id: actuación base que queda referenciada.
        domicilio_origen_id: domicilio de origen, antes de resolver el operativo.
        fecha_origen: vencimiento en el sync, o fecha de la solicitud.
        actor_user_id: usuario de auditoría, ya validado por el llamador.
        observaciones: texto propio del camino que crea.

    Retorno:
        Par (iniciador o None, ``"creado"``, ``"existente"``, ``"colision"`` u ``"omitido"``).
        ``omitido`` significa que hay un cierre administrativo vigente y no se crea iniciador.

    Errores:
        ValueError: sin domicilio operativo o sin notificación vigente.
        IntegrityError: se relanza solo si, tras una colisión, no aparece el iniciador.
    """
    if fecha_origen is None:
        raise ValueError("La reinspección no tiene fecha de origen")
    lock_notificacion_para_reinspeccion(int(notificacion_id))
    from app.domains.actuaciones.services.notificacion_cierre_administrativo_service import (
        _cierre_vigente_candado,
    )

    if _cierre_vigente_candado(int(notificacion_id)) is not None:
        return None, "omitido"
    existente = iniciador_reinspeccion_notificacion_bloqueante(
        int(notificacion_id),
        for_update=True,
    )
    if existente is not None:
        return existente, "existente"

    domicilio_id = resolve_domicilio_operativo_para_iniciador(int(domicilio_origen_id))
    iniciador = IniciadorRuta(
        tipo_iniciador="REINSPECCION_NOTIFICACION",
        estado_iniciador="PENDIENTE",
        fecha_origen=fecha_origen,
        anio=int(fecha_origen.year),
        mes=int(fecha_origen.month),
        domicilio_id=domicilio_id,
        prioridad=priority_for_tipo("REINSPECCION_NOTIFICACION"),
        notificacion_id=int(notificacion_id),
        actuacion_id=int(actuacion_id),
        created_by_user_id=int(actor_user_id),
        observaciones=observaciones,
    )
    try:
        with db.session.begin_nested():
            db.session.add(iniciador)
            db.session.flush()
    except IntegrityError:
        recuperado = iniciador_reinspeccion_notificacion_bloqueante(
            int(notificacion_id),
            for_update=True,
        )
        if recuperado is None:
            raise
        return recuperado, "colision"
    return iniciador, "creado"


def _exists_iniciador_reinspeccion_notificacion_que_bloquea_nueva_materializacion(
    notificacion_id: int,
) -> bool:
    """
    True si una lectura normal ya ve un iniciador que bloquea otra materialización.

    Es un atajo. No decide el alta: si no ve ninguno, el llamador igual entra a
    ``materializar_iniciador_reinspeccion_notificacion``, que vuelve a leer con
    candado. En REPEATABLE READ esta lectura puede no ver un alta concurrente.
    """
    return (
        iniciador_reinspeccion_notificacion_bloqueante(int(notificacion_id)) is not None
    )


_REVOKE_OBSERVACIONES_SUFFIX = (
    "[sync notif vencidas] Anulado por reconciliación: la notificación asociada ya no "
    "está vencida operativa (p. ej. prórroga), fue borrada, no tiene fecha de vencimiento "
    "o no existe."
)
_REVOKE_CERRADO_MOTIVO = "SYNC_REINSPECCION_NOTIF_REVOCADA"


def _lock_notificacion_observada(notificacion_id: int) -> Notificacion | None:
    """
    Bloquea la notificación y trae la fila confirmada más reciente.

    No falla si está borrada o no existe: en esos casos la revocación puede seguir.

    Parámetros:
        notificacion_id: notificación del iniciador candidato.

    Retorno:
        La fila bloqueada, o ``None`` si no está.

    Errores:
        Ninguno.
    """
    return (
        db.session.query(Notificacion)
        .filter(Notificacion.id == int(notificacion_id))
        .populate_existing()
        .with_for_update()
        .first()
    )


def _hay_solicitud_vigente_para_revocacion(notificacion_id: int) -> bool:
    """
    Lee con candado si hay una solicitud de inspección activa.

    Tiene que correr después del candado de la notificación. En REPEATABLE READ
    un ``SELECT`` normal no ve el alta confirmada mientras esta transacción
    esperaba; ``FOR UPDATE`` sí.

    Parámetros:
        notificacion_id: notificación ya bloqueada.

    Retorno:
        True si hay un expediente ``SOLICITUD_INSPECCION`` sin ``deleted_at``.

    Errores:
        Ninguno.
    """
    return (
        db.session.query(Expediente.id)
        .filter(
            Expediente.notificacion_id == int(notificacion_id),
            Expediente.tipo_expediente == TIPO_SOLICITUD_INSPECCION,
            Expediente.deleted_at.is_(None),
        )
        .populate_existing()
        .with_for_update()
        .first()
        is not None
    )


def _iniciador_revocable_bajo_candado(ini: IniciadorRuta, today: date) -> IniciadorRuta | None:
    """
    Revalida un candidato antes de anularlo.

    Orden de candados, el mismo que el alta de la solicitud: notificación,
    expediente de solicitud e iniciador. Si la solicitud se confirmó después
    de abrir esta transacción, el iniciador se deja pendiente.

    Parámetros:
        ini: fila vista por la consulta inicial, posiblemente en una foto vieja.
        today: fecha de corte de la corrida.

    Retorno:
        El iniciador fresco si todavía corresponde anularlo. ``None`` si no.

    Errores:
        Ninguno.
    """
    if ini.notificacion_id is None:
        return None
    noti = _lock_notificacion_observada(int(ini.notificacion_id))
    if _hay_solicitud_vigente_para_revocacion(int(ini.notificacion_id)):
        return None
    fresco = (
        db.session.query(IniciadorRuta)
        .filter(IniciadorRuta.id == int(ini.id))
        .populate_existing()
        .with_for_update()
        .first()
    )
    if (
        fresco is None
        or fresco.deleted_at is not None
        or fresco.estado_iniciador != "PENDIENTE"
        or fresco.tipo_iniciador != "REINSPECCION_NOTIFICACION"
    ):
        return None
    sigue_vencida = (
        noti is not None
        and noti.deleted_at is None
        and noti.fecha_vencimiento is not None
        and noti.fecha_vencimiento <= today
    )
    if sigue_vencida:
        return None
    return fresco


def _revoke_obsolete_reinspeccion_notificacion_iniciadores(today: date) -> int:
    """
    Anula iniciadores `REINSPECCION_NOTIFICACION` en `PENDIENTE` que ya no deben estar en
    cola operativa por notificación vencida.

    La búsqueda inicial puede usar una foto REPEATABLE READ. Antes de anular, cada
    candidato se revalida con candado: si aparece una solicitud vigente, el iniciador
    queda pendiente y la notificación sigue en reinspección.

    Solo filas con `notificacion_id` no nulo, sin `RutaItem` activo (`deleted_at` nulo),
    `deleted_at` nulo en el iniciador, y cuya notificación: no existe (join), está borrada,
    tiene `fecha_vencimiento` nula o tiene `fecha_vencimiento` posterior a `today`.

    No borra físicamente: pasa a `ANULADO` y deja trazabilidad en `observaciones` /
    `cerrado_motivo` / `cerrado_at`.

    Args:
        today: Fecha de corte para considerar vencida operativa (`fecha_vencimiento <= today`).

    Returns:
        Cantidad de iniciadores actualizados en esta corrida.
    """
    tiene_item_activo = exists().where(
        and_(
            RutaItem.iniciador_ruta_id == IniciadorRuta.id,
            RutaItem.deleted_at.is_(None),
        )
    )
    candidatos = (
        IniciadorRuta.query.outerjoin(Notificacion, Notificacion.id == IniciadorRuta.notificacion_id)
        .filter(IniciadorRuta.tipo_iniciador == "REINSPECCION_NOTIFICACION")
        .filter(IniciadorRuta.estado_iniciador == "PENDIENTE")
        .filter(IniciadorRuta.deleted_at.is_(None))
        .filter(IniciadorRuta.notificacion_id.isnot(None))
        .filter(~tiene_item_activo)
        .filter(~criterio_solicitud_inspeccion_vigente(IniciadorRuta.notificacion_id))
        .filter(
            or_(
                Notificacion.id.is_(None),
                Notificacion.deleted_at.isnot(None),
                Notificacion.fecha_vencimiento.is_(None),
                Notificacion.fecha_vencimiento > today,
            )
        )
        .all()
    )
    if not candidatos:
        return 0

    ahora = datetime.utcnow()
    n = 0
    for ini in sorted(candidatos, key=lambda row: (int(row.notificacion_id), int(row.id))):
        fresco = _iniciador_revocable_bajo_candado(ini, today)
        if fresco is None:
            continue
        fresco.estado_iniciador = "ANULADO"
        fresco.cerrado_at = fresco.cerrado_at or ahora
        fresco.cerrado_motivo = fresco.cerrado_motivo or _REVOKE_CERRADO_MOTIVO
        prev = (fresco.observaciones or "").strip()
        suffix = _REVOKE_OBSERVACIONES_SUFFIX
        fresco.observaciones = f"{prev} | {suffix}" if prev else suffix
        db.session.add(fresco)
        n += 1
    return n


def asegurar_iniciador_reinspeccion_si_corresponde(
    *,
    actuacion: Actuaciones,
    notificacion: Notificacion,
    actor_user_id: int | None = None,
    observaciones: str | None = None,
    today: date | None = None,
) -> tuple[IniciadorRuta | None, str]:
    """
    Deja un iniciador pendiente si, tras un cambio de plazo, la notificación vuelve a reinspección.

    Solo esta notificación. No corre el sync global. No asigna pool, grupo, ruta ni
    inspector. Si hay cierre vigente, no crea. Si ya hay un iniciador bloqueante, lo
    reutiliza. Si sigue en plazo y no hay solicitud vigente, no crea.

    Parámetros:
        actuacion: actuación de la notificación.
        notificacion: con ``fecha_vencimiento`` ya recalculada y flusheada.
        actor_user_id: usuario de auditoría; si falta, sale del JWT.
        observaciones: texto del alta; por defecto indica reposición por plazo.
        today: fecha de corte; por defecto ``date.today()``.

    Retorno:
        Par (iniciador o None, ``"creado"``, ``"existente"``, ``"colision"``,
        ``"omitido"`` o ``"no_corresponde"``).

    Errores:
        ValueError: sin domicilio, sin notificación vigente o sin usuario autenticado.
    """
    from app.domains.actuaciones.utils.solicitud_inspeccion_sql import (
        hay_solicitud_inspeccion_vigente,
    )

    hoy = today or date.today()
    if notificacion.id is None:
        raise ValueError("La notificación no tiene id")
    solicitud = hay_solicitud_inspeccion_vigente(int(notificacion.id))
    vencida = (
        notificacion.fecha_vencimiento is not None and notificacion.fecha_vencimiento <= hoy
    )
    if not solicitud and not vencida:
        return None, "no_corresponde"
    if not actuacion.domicilio_id or actuacion.id is None:
        raise ValueError("La notificación no tiene domicilio para volver a la reinspección.")
    user_id = resolve_actor_user_id(actor_user_id)
    fecha_origen = notificacion.fecha_vencimiento or hoy
    obs = observaciones or (
        "Reposición por cambio de plazo de la notificación. Sin asignación de ruta."
    )
    return materializar_iniciador_reinspeccion_notificacion(
        notificacion_id=int(notificacion.id),
        actuacion_id=int(actuacion.id),
        domicilio_origen_id=int(actuacion.domicilio_id),
        fecha_origen=fecha_origen,
        actor_user_id=user_id,
        observaciones=obs,
    )


def revoke_reinspeccion_notificacion_iniciadores_obsoletos(
    *,
    today: date | None = None,
) -> int:
    """
    Anula iniciadores ``REINSPECCION_NOTIFICACION`` en ``PENDIENTE`` cuya notificación ya no
    está vencida operativa (p. ej. tras prórroga que extiende ``fecha_vencimiento``).

    Invocar en la misma transacción que actualiza el vencimiento, tras ``flush`` y antes del
    ``commit``, para que el JOIN vea el nuevo plazo.

    Parámetros:
        today: fecha de corte; por defecto ``date.today()``.

    Retorno:
        Cantidad de iniciadores pasados a ``ANULADO``.

    Errores:
        Ninguno (operación idempotente sobre candidatos elegibles).
    """
    return _revoke_obsolete_reinspeccion_notificacion_iniciadores(today or date.today())


def sync_iniciadores_reinspeccion_notificacion(
    *,
    actor_user_id: int,
) -> SyncReinspeccionNotificacionOutcome:
    """
    Materializa iniciadores derivados para notificaciones vencidas y reconcilia obsoletos.

    Al inicio de cada corrida se anulan iniciadores `REINSPECCION_NOTIFICACION` en `PENDIENTE`
    sin ítem de ruta activo cuya notificación ya no está vencida operativa (ver
    `_revoke_obsolete_reinspeccion_notificacion_iniciadores`). Esa anulación vuelve a
    leer, con candado, si la solicitud de inspección se confirmó después de abrir la
    transacción. Si está vigente, el iniciador no se toca.

    **Ejecución (Fase C):** camino canónico = CLI / `flask sync-notificaciones-vencidas` / pipeline
    `sync_notificaciones_vencidas` (scheduler externo). No depender de GETs de lectura.

    Idempotencia:
    - Una sola actuación base por `notificacion_id`: la INSPECCION elegible con **mayor `id`**.
    - El alta pasa por ``materializar_iniciador_reinspeccion_notificacion``: bloquea la
      notificación y relee el iniciador con ``FOR UPDATE``, también si esta transacción
      ya había leído otras filas.
    - El índice único de esa clave no está aplicado. El ``IntegrityError`` queda como
      resguardo para cuando exista; hoy no es lo que impide el duplicado.

    **Caso mixto** (notificación + comprobación en la misma actuación): no se suprime la creación;
    convive con otros ``tipo_iniciador`` que usen otras claves (p. ej. comprobación/oficio).

    Parámetros:
        actor_user_id: usuario que audita la materialización (obligatorio; sin fallback).

    Returns:
        Métricas de la corrida (`SyncReinspeccionNotificacionOutcome`).

    Errores:
        ValueError: actor_user_id inválido o usuario inactivo/inexistente.
    """
    user_id = validate_actor_user_id(actor_user_id)
    eligible = _eligible_inspecciones_vencidas()
    actuacion_por_noti = _agrupar_eligible_por_notificacion_id(eligible)

    eligible_n = len(actuacion_por_noti)
    today = date.today()
    revoked = _revoke_obsolete_reinspeccion_notificacion_iniciadores(today)
    logger.info(
        "sync_reinspeccion_notificacion_inicio eligible_notificaciones=%s revoked=%s",
        eligible_n,
        revoked,
    )

    created = 0
    skipped_already_blocking = 0
    collisions_idempotent = 0
    processed_notificacion_ids: set[int] = set()

    for notificacion_id in sorted(actuacion_por_noti.keys()):
        act = actuacion_por_noti[notificacion_id]
        noti = act.notificacion
        if not noti or not noti.fecha_vencimiento:
            continue
        if noti.deleted_at is not None:
            continue
        if noti.fecha_vencimiento > today:
            # El sync no crea iniciadores anticipados. Solo una solicitud explícita lo hace.
            continue
        if not act.domicilio_id:
            continue
        if notificacion_id in processed_notificacion_ids:
            continue
        if _exists_iniciador_reinspeccion_notificacion_que_bloquea_nueva_materializacion(
            notificacion_id
        ):
            skipped_already_blocking += 1
            processed_notificacion_ids.add(notificacion_id)
            continue

        obs_base = (
            f"Derivado automático por vencimiento de notificación "
            f"{noti.numero_acta}/{noti.anio}"
        )
        if getattr(act, "comprobacion_id", None) is not None:
            obs_base += (
                " | Misma actuación con acta de comprobación; canal notificación en paralelo (PR3)."
            )

        _iniciador, modo = materializar_iniciador_reinspeccion_notificacion(
            notificacion_id=int(notificacion_id),
            actuacion_id=int(act.id),
            domicilio_origen_id=int(act.domicilio_id),
            fecha_origen=noti.fecha_vencimiento,
            actor_user_id=user_id,
            observaciones=obs_base,
        )
        processed_notificacion_ids.add(notificacion_id)
        if modo == "creado":
            created += 1
        elif modo == "colision":
            collisions_idempotent += 1
        else:
            skipped_already_blocking += 1

    if created > 0 or revoked > 0:
        db.session.commit()

    outcome = SyncReinspeccionNotificacionOutcome(
        created=created,
        eligible_notificaciones=eligible_n,
        skipped_already_blocking=skipped_already_blocking,
        collisions_idempotent=collisions_idempotent,
        revoked=revoked,
    )
    logger.info(
        "sync_reinspeccion_notificacion_fin created=%s eligible=%s skipped_blocking=%s "
        "collisions=%s revoked=%s",
        outcome.created,
        outcome.eligible_notificaciones,
        outcome.skipped_already_blocking,
        outcome.collisions_idempotent,
        outcome.revoked,
    )
    return outcome


def list_reinspeccion_notificacion_operativas(
    *,
    desde: date | None = None,
    hasta: date | None = None,
    numero_notificacion: str | None = None,
    calle_q: str | None = None,
    orden_trabajo: str | None = None,
    motivo_composicion: str | None = None,
    motivo_id: int | None = None,
) -> list[Actuaciones]:
    """
    Lista actuaciones base de nueva inspección con iniciador `REINSPECCION_NOTIFICACION` en cola
    operativa (`PENDIENTE` o `PLANIFICADO` en ruta borrador/pool).

    Defensa en profundidad (lectura): misma noción de **vencida operativa** y de actuación base
    que el sync / `_eligible_inspecciones_vencidas` para la notificación: no borrada,
    `fecha_vencimiento` no nula y ``<=`` fecha de consulta, o una solicitud de inspección
    vigente. La solicitud habilita la gestión antes del vencimiento. Una prórroga, aunque
    sea de 0 días, no. Una prórroga que mueve el vencimiento al futuro deja de listarse
    si no hay solicitud vigente, aunque el sync aún no haya corrido.

    Incluye actuaciones **mixtas** (con ``comprobacion_id``) si el iniciador materializado apunta a
    esa actuación (alineado con PR1/PR3). Incluye ``VERIFICAR E INFORMAR`` con nueva inspección.

    Parámetros:
        desde, hasta: filtro opcional sobre ``Actuaciones.fecha``.
        numero_notificacion: subcadena sobre ``Notificacion.numero_acta``.
        calle_q: subcadena case-insensitive en ``domicilio.calle`` (AND sobre elegibilidad RN).
        orden_trabajo: OT exacta normalizada con ``acta_6`` (AND sobre elegibilidad RN).
        motivo_composicion: ``solo_refacciones`` o ``sin_refacciones``. ``todos`` no recorta.
        motivo_id: la notificación incluye ese motivo. Incluye combinaciones; no equivale a solo refacciones.
    """
    today = date.today()
    subq_reinsp = _subq_reinsp_exitosa_misma_notificacion()
    subq_item_realizado = exists().where(
        and_(
            RutaItem.iniciador_ruta_id == IniciadorRuta.id,
            RutaItem.deleted_at.is_(None),
            RutaItem.estado_ruta_item == "FINALIZADO",
            RutaItem.estado_ejecucion == "REALIZADO",
        )
    )
    subq_reinsp_via_item = _subq_reinsp_via_ruta_item_bloqueante_iniciador()
    q = (
        apply_bandeja_grid_eager(
            Actuaciones.query.join(IniciadorRuta, IniciadorRuta.actuacion_id == Actuaciones.id)
            .join(Notificacion, Notificacion.id == Actuaciones.notificacion_id)
            .filter(filtro_sql_actuacion_base_workflow_documental())
            .filter(IniciadorRuta.tipo_iniciador == "REINSPECCION_NOTIFICACION")
            .filter(IniciadorRuta.estado_iniciador.in_(_ESTADOS_INICIADOR_BANDEJA_REINSPECCION_NOTIF))
            .filter(IniciadorRuta.deleted_at.is_(None))
            .filter(Notificacion.deleted_at.is_(None))
            .filter(Notificacion.fecha_vencimiento.isnot(None))
            .filter(
                or_(
                    Notificacion.fecha_vencimiento <= today,
                    criterio_solicitud_inspeccion_vigente(Notificacion.id),
                )
            )
            .filter(~subq_reinsp)
            .filter(~subq_item_realizado)
            .filter(~subq_reinsp_via_item)
            .filter(~criterio_cierre_administrativo_vigente(Notificacion.id))
        )
    )
    if desde is not None:
        q = q.filter(Actuaciones.fecha >= desde)
    if hasta is not None:
        q = q.filter(Actuaciones.fecha <= hasta)
    if numero_notificacion and str(numero_notificacion).strip():
        num = acta_6(numero_notificacion)
        q = q.filter(Notificacion.numero_acta == num)
    if calle_q and str(calle_q).strip():
        term = str(calle_q).strip().lower()
        q = q.filter(
            exists().where(
                and_(
                    Domicilio.id == Actuaciones.domicilio_id,
                    Domicilio.deleted_at.is_(None),
                    func.lower(Domicilio.calle).contains(term),
                )
            )
        )
    if orden_trabajo and str(orden_trabajo).strip():
        ot_norm = acta_6(orden_trabajo)
        ot = (
            OrdenTrabajo.query.filter(
                OrdenTrabajo.numero_acta == ot_norm,
                OrdenTrabajo.deleted_at.is_(None),
            )
            .order_by(OrdenTrabajo.id.desc())
            .first()
        )
        if not ot:
            return []
        q = q.filter(Actuaciones.orden_trabajo_id == int(ot.id))
    if motivo_id is not None and int(motivo_id) > 0:
        q = q.filter(
            exists().where(
                and_(
                    notificacion_motivo.c.notificacion_id == Notificacion.id,
                    notificacion_motivo.c.motivo == int(motivo_id),
                )
            )
        )
    criterio_composicion = criterio_sql_motivo_composicion(Notificacion.id, motivo_composicion)
    if criterio_composicion is not None:
        q = q.filter(criterio_composicion)
    return q.order_by(Actuaciones.id.desc()).all()
