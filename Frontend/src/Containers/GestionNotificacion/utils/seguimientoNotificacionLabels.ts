import type {
  IActuacionesPendientesItem,
  ISeguimientoNotificacion,
  SeguimientoNotificacionEstado,
} from "../../../api/actuacionesPendientesApi";
import {
  hydrateMotivosComprobacion,
  motivosComprobacionTexto,
} from "../../../utils/motivosComprobacion";

export function seguimientoNotificacionDeFila(
  row: IActuacionesPendientesItem | null | undefined
): ISeguimientoNotificacion {
  const seg = row?.seguimiento_notificacion;
  if (seg && typeof seg === "object") {
    return {
      estado: seg.estado ?? "SIN_REINSPECCION",
      actuacion_id: seg.actuacion_id ?? null,
      fecha_reinspeccion: seg.fecha_reinspeccion ?? null,
      orden_trabajo_numero: seg.orden_trabajo_numero ?? null,
      acta_inspeccion_num: seg.acta_inspeccion_num ?? null,
      acta_comprobacion_num: seg.acta_comprobacion_num ?? null,
      comprobacion_motivo: seg.comprobacion_motivo ?? null,
      motivos_comprobacion: seg.motivos_comprobacion ?? [],
      motivos_comprobacion_texto: seg.motivos_comprobacion_texto ?? null,
      inspectores_texto: seg.inspectores_texto ?? null,
      faltas_subsanadas: typeof seg.faltas_subsanadas === "boolean" ? seg.faltas_subsanadas : null,
      motivo_cierre: seg.motivo_cierre ?? null,
      motivo_cierre_etiqueta: seg.motivo_cierre_etiqueta ?? null,
      fecha_cierre: seg.fecha_cierre ?? null,
      responsable_cierre: seg.responsable_cierre ?? null,
      expediente_cierre: seg.expediente_cierre ?? null,
    };
  }
  return {
    estado: "SIN_REINSPECCION",
    actuacion_id: null,
    fecha_reinspeccion: null,
    orden_trabajo_numero: null,
    acta_inspeccion_num: null,
    acta_comprobacion_num: null,
    comprobacion_motivo: null,
    motivos_comprobacion: [],
    motivos_comprobacion_texto: null,
    inspectores_texto: null,
    faltas_subsanadas: null,
  };
}

/** Chip compacto de la columna Seguimiento (historial). */
export function seguimientoNotificacionChipLabel(estado: SeguimientoNotificacionEstado | string | null | undefined): string {
  switch ((estado ?? "").toString()) {
    case "FALTAS_SUBSANADAS":
      return "Faltas subsanadas (mediante reinspección)";
    case "FALTAS_NO_SUBSANADAS":
      return "Faltas no subsanadas";
    case "REINSPECCION_REALIZADA_SIN_RESULTADO":
      return "Reinspección realizada";
    case "CIERRE_ADMINISTRATIVO_DOCUMENTACION":
      return "Faltas subsanadas (por documentación presentada)";
    case "CIERRE_ADMINISTRATIVO":
      return "Cierre administrativo";
    default:
      return "Sin reinspección registrada";
  }
}

export function seguimientoNotificacionChipColor(
  estado: SeguimientoNotificacionEstado | string | null | undefined
): "default" | "info" | "success" | "error" {
  switch ((estado ?? "").toString()) {
    case "FALTAS_SUBSANADAS":
    case "CIERRE_ADMINISTRATIVO_DOCUMENTACION":
      return "success";
    case "FALTAS_NO_SUBSANADAS":
      return "error";
    case "REINSPECCION_REALIZADA_SIN_RESULTADO":
    case "CIERRE_ADMINISTRATIVO":
      return "info";
    default:
      return "default";
  }
}

/** Estado del trámite en el modal de cierre. */
export function cierreNotificacionEstadoTramiteLabel(seg: ISeguimientoNotificacion): string {
  switch (seg.estado) {
    case "FALTAS_SUBSANADAS":
      return "Faltas subsanadas (mediante reinspección)";
    case "FALTAS_NO_SUBSANADAS":
      return "Faltas no subsanadas";
    case "REINSPECCION_REALIZADA_SIN_RESULTADO":
      return "Reinspección realizada · resultado no informado";
    case "CIERRE_ADMINISTRATIVO_DOCUMENTACION":
      return "Faltas subsanadas (por documentación presentada)";
    case "CIERRE_ADMINISTRATIVO":
      return `Cierre administrativo · ${seg.motivo_cierre_etiqueta || "motivo no informado"}`;
    default:
      return "Sin reinspección registrada";
  }
}

/** Resultado de las faltas: no inventa valor si no hay dato persistido. */
export function cierreNotificacionResultadoFaltasLabel(seg: ISeguimientoNotificacion): string {
  if (seg.estado === "SIN_REINSPECCION") return "—";
  if (seg.faltas_subsanadas === true) return "Subsanadas";
  if (seg.faltas_subsanadas === false) return "No subsanadas";
  return "No informado";
}

function textoSeguimiento(val: string | null | undefined): string {
  const t = (val ?? "").trim();
  return t || "—";
}

function esCierreAdministrativo(estado: string | null | undefined): boolean {
  return estado === "CIERRE_ADMINISTRATIVO" || estado === "CIERRE_ADMINISTRATIVO_DOCUMENTACION";
}

export function cierreNotificacionFilas(row: IActuacionesPendientesItem): { etiqueta: string; valor: string }[] {
  const seg = seguimientoNotificacionDeFila(row);
  if (esCierreAdministrativo(seg.estado)) {
    const filasCierre: { etiqueta: string; valor: string }[] = [
      { etiqueta: "Estado del trámite", valor: cierreNotificacionEstadoTramiteLabel(seg) },
      { etiqueta: "Motivo del cierre", valor: textoSeguimiento(seg.motivo_cierre_etiqueta) },
      { etiqueta: "Fecha del cierre", valor: textoSeguimiento(seg.fecha_cierre) },
      { etiqueta: "Responsable", valor: textoSeguimiento(seg.responsable_cierre) },
    ];
    const expediente = (seg.expediente_cierre ?? "").trim();
    if (expediente) {
      filasCierre.push({ etiqueta: "Expediente", valor: expediente });
    }
    return filasCierre;
  }
  const fecha =
    (seg.fecha_reinspeccion ?? "").trim() || (row.comprobacion_posterior_fecha ?? "").trim();
  const insp =
    (seg.inspectores_texto ?? "").trim() ||
    (row.comprobacion_posterior_inspectores_texto ?? "").trim();
  const actaComp =
    (seg.acta_comprobacion_num ?? "").trim() || (row.comprobacion_posterior_acta_num ?? "").trim();
  const filas: { etiqueta: string; valor: string }[] = [
    { etiqueta: "Estado del trámite", valor: cierreNotificacionEstadoTramiteLabel(seg) },
    { etiqueta: "Fecha de reinspección", valor: fecha || "—" },
    { etiqueta: "Orden de trabajo", valor: textoSeguimiento(seg.orden_trabajo_numero) },
    { etiqueta: "Inspectores", valor: insp || "—" },
    { etiqueta: "Acta de inspección N.º", valor: textoSeguimiento(seg.acta_inspeccion_num) },
  ];
  /** Estado del trámite ya cubre Subsanadas / No subsanadas; no repetir esa fila. */
  if (seg.estado !== "FALTAS_SUBSANADAS" && seg.estado !== "FALTAS_NO_SUBSANADAS") {
    filas.push({
      etiqueta: "Resultado de las faltas",
      valor: cierreNotificacionResultadoFaltasLabel(seg),
    });
  }
  filas.push(
    { etiqueta: "Acta de comprobación N.º", valor: actaComp || "—" },
    {
      etiqueta: "Motivos de comprobación",
      valor: textoSeguimiento(motivosComprobacionTexto(hydrateMotivosComprobacion(seg))),
    }
  );
  return filas;
}
