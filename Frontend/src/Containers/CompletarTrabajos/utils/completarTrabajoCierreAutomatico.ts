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
};

export type CierreAutomaticoEstado = "cerrado" | "rechazado_pending" | "no_confirmado" | "no_aplica";

/** Tope de la confirmación. Una respuesta más lenta queda incierta y no anuncia éxito. */
export const CONFIRMACION_CIERRE_PLAZO_MS = 20_000;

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
 * Pide el cierre solo después de leer el detalle. Si la respuesta se pierde, no anuncia éxito
 * hasta que una consulta posterior muestre la marca apagada y cero PENDING, o hasta un reintento idempotente.
 * Si el servidor no responde dentro del plazo, devuelve `no_confirmado`.
 */
export async function confirmarCierreAutomaticoTrasSeleccion(input: {
  rutaItemId: number;
  huboSeleccionEnEstaVisita: boolean;
  queue: MediaQueuedFile[];
  fetchDetalle?: (id: number) => Promise<ICompletarTrabajoDetalleResponse>;
  postCerrar?: (id: number) => Promise<CierreEvidenciasConfirmadasResponse>;
  timeoutMs?: number;
}): Promise<CierreAutomaticoEstado> {
  if (
    !puedePedirCierreAutomatico({
      huboSeleccionEnEstaVisita: input.huboSeleccionEnEstaVisita,
      queue: input.queue,
    })
  ) {
    return "no_aplica";
  }

  return esperarConfirmacionConPlazo(
    confirmarCierreAutomaticoEnCurso(input),
    input.timeoutMs ?? CONFIRMACION_CIERRE_PLAZO_MS,
    "no_confirmado"
  );
}

async function confirmarCierreAutomaticoEnCurso(input: {
  rutaItemId: number;
  huboSeleccionEnEstaVisita: boolean;
  queue: MediaQueuedFile[];
  fetchDetalle?: (id: number) => Promise<ICompletarTrabajoDetalleResponse>;
  postCerrar?: (id: number) => Promise<CierreEvidenciasConfirmadasResponse>;
}): Promise<CierreAutomaticoEstado> {
  const fetchDetalle = input.fetchDetalle ?? getCompletarTrabajoDetalle;
  const postCerrar = input.postCerrar;
  if (!postCerrar) return "no_confirmado";

  let det: ICompletarTrabajoDetalleResponse;
  try {
    det = await fetchDetalle(input.rutaItemId);
  } catch {
    return "no_confirmado";
  }
  const total = pendingTotal(det);
  if (total == null) return "no_confirmado";
  if (total > 0) return "rechazado_pending";

  try {
    const res = await postCerrar(input.rutaItemId);
    return res.closed ? "cerrado" : "rechazado_pending";
  } catch {
    try {
      const consulta = await fetchDetalle(input.rutaItemId);
      const total2 = pendingTotal(consulta);
      if (total2 === 0 && !completarTrabajoPendienteCompartidoAbierto(consulta)) {
        return "cerrado";
      }
    } catch {
      /* la consulta tampoco confirmó */
    }
    return "no_confirmado";
  }
}
