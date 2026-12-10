import {
  getCompletarTrabajoDetalle,
  type ICompletarTrabajoDetalleResponse,
} from "../../../api/completarTrabajoApi";
import type { MediaQueuedFile } from "../../../features/media/mediaTypes";
import { hasIncompleteUploadInQueue } from "../../../features/media/utils/actuacionManualMediaSave";
import { completarTrabajoPendienteCompartidoAbierto } from "./completarTrabajoPostErrorRecovery";

export type CierreEvidenciasConfirmadasResponse = {
  closed: boolean;
  already_closed?: boolean;
  explicit_finalize?: boolean;
  pending_count?: number;
  accepted_incomplete?: boolean;
  stale?: boolean;
  evidencias_cierre_gen?: number;
};

export type CierreAutomaticoEstado =
  | "cerrado"
  | "rechazado_pending"
  | "no_confirmado"
  | "no_aplica"
  | "stale";

export type PasoCierreTrasSeleccion =
  | "cerrar_modal"
  | "confirmar_carga_anterior"
  | "incierto"
  | "seguir_recuperando"
  | "descartar_pregunta";

export type CierreEvidenciasResultado = {
  estado: CierreAutomaticoEstado;
  evidenciasCierreGen: number | null;
  alreadyClosed: boolean;
};

export const COMPLETAR_TRABAJO_FOTOS_MINIATURAS_MESSAGE =
  "Las miniaturas son fotos ya guardadas; no hace falta volver a elegirlas. Si recargaste, volvé a seleccionar solo las que no aparecen. No podemos saber cuántas faltaban de tu selección.";

export const COMPLETAR_TRABAJO_CIERRE_RECHAZADO_PENDING_MESSAGE =
  "Hay una carga anterior que no se terminó de confirmar. No aparece en las miniaturas. Podés elegir otras fotos; si se guardan te vamos a preguntar si cerrás el pendiente.";

export const COMPLETAR_TRABAJO_CIERRE_EXPLICITO_PREGUNTA =
  "Las fotos que seleccionaste ahora se guardaron. Hay una carga anterior que no pudimos confirmar. ¿Querés cerrar el pendiente con las fotos que ya están guardadas?";

export const COMPLETAR_TRABAJO_CIERRE_EXPLICITO_AVISO_COMPARTIDO =
  "El aviso de fotos pendientes se cierra para el trabajo compartido. Las fotos ya guardadas se conservan. Si otra carga ya estaba en curso cuando viste esta pregunta, confirmar no la cancela ni espera: deja de listar el pendiente para todos.";

/**
 * Una sola burbuja con los textos previos. Sin carga anterior incierta, solo miniaturas.
 */
export function textoBurbujaFotosPendientesModal(input: {
  mostrarMiniaturas: boolean;
  hayCargaAnteriorIncierta: boolean;
}): string | null {
  const partes: string[] = [];
  if (input.mostrarMiniaturas) partes.push(COMPLETAR_TRABAJO_FOTOS_MINIATURAS_MESSAGE);
  if (input.hayCargaAnteriorIncierta) partes.push(COMPLETAR_TRABAJO_CIERRE_RECHAZADO_PENDING_MESSAGE);
  if (partes.length === 0) return null;
  return partes.join(" ");
}

/** Pregunta + aviso de trabajo compartido en un solo cuerpo. */
export function textoDialogoCierreExplicitoFotos(): string {
  return `${COMPLETAR_TRABAJO_CIERRE_EXPLICITO_PREGUNTA} ${COMPLETAR_TRABAJO_CIERRE_EXPLICITO_AVISO_COMPARTIDO}`;
}

export const COMPLETAR_TRABAJO_CIERRE_STALE_MESSAGE =
  "La carga cambió mientras confirmabas. Revisá las fotos antes de cerrar.";

export const COMPLETAR_TRABAJO_CIERRE_YA_CERRADO_MESSAGE =
  "El pendiente de fotos ya estaba cerrado. No se puede afirmar quién lo cerró.";

/** Tope de la confirmación. Una respuesta más lenta queda incierta y no anuncia éxito. */
export const CONFIRMACION_CIERRE_PLAZO_MS = 20_000;

function genFromResponse(res: CierreEvidenciasConfirmadasResponse): number | null {
  return typeof res.evidencias_cierre_gen === "number" ? res.evidencias_cierre_gen : null;
}

function resultadoVacio(estado: CierreAutomaticoEstado): CierreEvidenciasResultado {
  return { estado, evidenciasCierreGen: null, alreadyClosed: false };
}

/**
 * Una cola vacía al abrir, sin fotos elegidas en esta visita, no es una carga exitosa.
 */
export function puedePedirCierreAutomatico(input: {
  huboSeleccionEnEstaVisita: boolean;
  queue: MediaQueuedFile[];
}): boolean {
  if (!input.huboSeleccionEnEstaVisita) return false;
  return !hasIncompleteUploadInQueue(input.queue);
}

/**
 * Cola local READY ≠ ausencia de PENDING en el servidor.
 * La huella solo mira esta visita; un leftover de otra visita no está en memoria.
 */
export function huellaColaConfirmada(queue: MediaQueuedFile[]): string {
  return queue
    .filter((item) => item.phase === "ready" && item.archivoId != null)
    .map((item) => String(item.archivoId))
    .sort()
    .join(",");
}

/**
 * Tras una selección local confirmada, el servidor decide si el cierre es automático
 * o si queda una carga anterior incierta.
 */
export function decidirPasoCierreTrasSeleccion(input: {
  seleccionActualConfirmada: boolean;
  estadoServidor: CierreAutomaticoEstado;
}): PasoCierreTrasSeleccion {
  if (!input.seleccionActualConfirmada) return "seguir_recuperando";
  if (input.estadoServidor === "cerrado") return "cerrar_modal";
  if (input.estadoServidor === "rechazado_pending") return "confirmar_carga_anterior";
  if (input.estadoServidor === "stale") return "descartar_pregunta";
  if (input.estadoServidor === "no_confirmado") return "incierto";
  return "seguir_recuperando";
}

export type PostCerrarEvidencias = (
  rutaItemId: number,
  opts?: { aceptarCargaIncompleta?: boolean; evidenciasCierreGen?: number }
) => Promise<CierreEvidenciasConfirmadasResponse>;

function pendingTotal(det: ICompletarTrabajoDetalleResponse): number | null {
  const total = det.row.media_resumen?.evidencias_pendientes_total;
  return typeof total === "number" ? total : null;
}

/**
 * Si la confirmación no responde dentro del plazo, el resultado es incierto.
 * Una respuesta tardía no cambia ese resultado.
 */
export function esperarConfirmacionConPlazo<T>(
  work: Promise<T>,
  timeoutMs: number,
  siVence: T
): Promise<T> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  const plazo = new Promise<T>((resolve) => {
    timer = setTimeout(() => resolve(siVence), timeoutMs);
  });
  return Promise.race([work, plazo]).finally(() => {
    if (timer !== undefined) clearTimeout(timer);
  });
}

/**
 * Pide el cierre automático. Si la respuesta se pierde, no anuncia éxito
 * hasta que una consulta muestre la marca apagada y cero PENDING, o hasta un reintento del POST.
 */
export async function confirmarCierreAutomaticoTrasSeleccion(input: {
  rutaItemId: number;
  huboSeleccionEnEstaVisita: boolean;
  queue: MediaQueuedFile[];
  fetchDetalle?: (id: number) => Promise<ICompletarTrabajoDetalleResponse>;
  postCerrar?: PostCerrarEvidencias;
  timeoutMs?: number;
}): Promise<CierreEvidenciasResultado> {
  if (
    !puedePedirCierreAutomatico({
      huboSeleccionEnEstaVisita: input.huboSeleccionEnEstaVisita,
      queue: input.queue,
    })
  ) {
    return resultadoVacio("no_aplica");
  }

  return esperarConfirmacionConPlazo(
    confirmarCierreAutomaticoEnCurso(input),
    input.timeoutMs ?? CONFIRMACION_CIERRE_PLAZO_MS,
    resultadoVacio("no_confirmado")
  );
}

async function confirmarCierreAutomaticoEnCurso(input: {
  rutaItemId: number;
  huboSeleccionEnEstaVisita: boolean;
  queue: MediaQueuedFile[];
  fetchDetalle?: (id: number) => Promise<ICompletarTrabajoDetalleResponse>;
  postCerrar?: PostCerrarEvidencias;
}): Promise<CierreEvidenciasResultado> {
  const fetchDetalle = input.fetchDetalle ?? getCompletarTrabajoDetalle;
  const postCerrar = input.postCerrar;
  if (!postCerrar) return resultadoVacio("no_confirmado");

  try {
    const res = await postCerrar(input.rutaItemId);
    const gen = genFromResponse(res);
    if (res.closed) {
      return { estado: "cerrado", evidenciasCierreGen: gen, alreadyClosed: Boolean(res.already_closed) };
    }
    return { estado: "rechazado_pending", evidenciasCierreGen: gen, alreadyClosed: false };
  } catch {
    try {
      const consulta = await fetchDetalle(input.rutaItemId);
      const total2 = pendingTotal(consulta);
      if (total2 === 0 && !completarTrabajoPendienteCompartidoAbierto(consulta)) {
        const gen = consulta.row.media_resumen?.evidencias_cierre_gen;
        return {
          estado: "cerrado",
          evidenciasCierreGen: typeof gen === "number" ? gen : null,
          alreadyClosed: true,
        };
      }
    } catch {
      /* la consulta tampoco confirmó */
    }
    return resultadoVacio("no_confirmado");
  }
}

/**
 * Cierre explícito con la generación congelada al abrir la pregunta.
 * Una respuesta perdida no se confirma por GET: hay que reintentar el mismo POST.
 */
export async function confirmarCierreExplicitoPeseACargaIncompleta(input: {
  rutaItemId: number;
  evidenciasCierreGen: number;
  fetchDetalle?: (id: number) => Promise<ICompletarTrabajoDetalleResponse>;
  postCerrar?: PostCerrarEvidencias;
  timeoutMs?: number;
}): Promise<CierreEvidenciasResultado> {
  return esperarConfirmacionConPlazo(
    confirmarCierreExplicitoEnCurso(input),
    input.timeoutMs ?? CONFIRMACION_CIERRE_PLAZO_MS,
    resultadoVacio("no_confirmado")
  );
}

async function confirmarCierreExplicitoEnCurso(input: {
  rutaItemId: number;
  evidenciasCierreGen: number;
  postCerrar?: PostCerrarEvidencias;
}): Promise<CierreEvidenciasResultado> {
  const postCerrar = input.postCerrar;
  if (!postCerrar) return resultadoVacio("no_confirmado");

  try {
    const res = await postCerrar(input.rutaItemId, {
      aceptarCargaIncompleta: true,
      evidenciasCierreGen: input.evidenciasCierreGen,
    });
    const gen = genFromResponse(res);
    if (res.stale) {
      return { estado: "stale", evidenciasCierreGen: gen, alreadyClosed: false };
    }
    if (res.closed) {
      return {
        estado: "cerrado",
        evidenciasCierreGen: gen,
        alreadyClosed: Boolean(res.already_closed),
      };
    }
    return resultadoVacio("no_confirmado");
  } catch {
    return resultadoVacio("no_confirmado");
  }
}
