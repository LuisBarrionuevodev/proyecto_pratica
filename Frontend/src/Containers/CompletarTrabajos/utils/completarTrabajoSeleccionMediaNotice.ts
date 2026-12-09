import type { MediaQueuedFile } from "../../../features/media/mediaTypes";
import { hasIncompleteUploadInQueue } from "../../../features/media/utils/actuacionManualMediaSave";

/**
 * La selección de esta pantalla terminó y la marca compartida (opción S) sigue abierta.
 * No afirma que hayan fallado fotos.
 */
export const COMPLETAR_TRABAJO_FOTOS_GUARDADAS_PENDIENTE_ABIERTO_MESSAGE =
  "Las fotos de esta selección se guardaron. No hay archivos pendientes conocidos en el servidor. El trabajo sigue en pendientes hasta que pulses Finalizar por ahora.";

export const COMPLETAR_SELECCION_INCOMPLETA_MESSAGE =
  "Algunas fotos de esta selección no terminaron de subir. Continuar subida reintenta solo esas. No cierra archivos que el servidor tenga pendientes fuera de esta selección.";

export const COMPLETAR_SELECCION_ESTADO_DESCONOCIDO_MESSAGE =
  "No se pudo consultar si el servidor tiene alguna carga sin confirmar. No se afirma que falten fotos ni que esta selección esté toda guardada.";

export type CompletarSeleccionMediaKind =
  | "incompleta"
  | "lista_marca_compartida"
  | "lista_pending_servidor"
  | "estado_desconocido";

export type CompletarSeleccionMediaNotice = {
  kind: CompletarSeleccionMediaKind;
  message: string;
  /** True solo si la cola de esta selección todavía tiene algo que Continuar subida puede reintentar. */
  offerContinueUpload: boolean;
};

/**
 * Separa la cola de esta selección, un PENDING ya existente en el servidor y la marca compartida.
 *
 * Un PENDING que no está en la cola no se puede terminar con Continuar subida: el listado solo
 * muestra READY y no hay bytes de ese archivo. Retomarlo exige volver a elegir el mismo archivo.
 */
export function describirResultadoSeleccionCompletar(input: {
  queue: MediaQueuedFile[];
  /** null si el detalle no se pudo leer. */
  serverPendingTotal: number | null;
  sharedPendingOpen: boolean;
}): CompletarSeleccionMediaNotice {
  if (hasIncompleteUploadInQueue(input.queue)) {
    return {
      kind: "incompleta",
      message: COMPLETAR_SELECCION_INCOMPLETA_MESSAGE,
      offerContinueUpload: true,
    };
  }
  if (input.serverPendingTotal == null) {
    return {
      kind: "estado_desconocido",
      message: COMPLETAR_SELECCION_ESTADO_DESCONOCIDO_MESSAGE,
      offerContinueUpload: false,
    };
  }
  if (input.serverPendingTotal > 0) {
    const n = input.serverPendingTotal;
    const archivos = n === 1 ? "1 archivo iniciado" : `${n} archivos iniciados`;
    return {
      kind: "lista_pending_servidor",
      message:
        `Las fotos de esta selección se guardaron. El servidor todavía tiene ${archivos} que no están en esta selección y no se confirmaron. ` +
        "Continuar subida no los termina. Solo se pueden retomar si volvés a elegir el mismo archivo. " +
        "Si ya no lo tenés, desde esta pantalla no se recuperan. Las fotos ya guardadas se conservan. " +
        "El trabajo sigue pendiente hasta Finalizar por ahora.",
      offerContinueUpload: false,
    };
  }
  if (input.sharedPendingOpen) {
    return {
      kind: "lista_marca_compartida",
      message: COMPLETAR_TRABAJO_FOTOS_GUARDADAS_PENDIENTE_ABIERTO_MESSAGE,
      offerContinueUpload: false,
    };
  }
  return {
    kind: "lista_marca_compartida",
    message: COMPLETAR_TRABAJO_FOTOS_GUARDADAS_PENDIENTE_ABIERTO_MESSAGE,
    offerContinueUpload: false,
  };
}
