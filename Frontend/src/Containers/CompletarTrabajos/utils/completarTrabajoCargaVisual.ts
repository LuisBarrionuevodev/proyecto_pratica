import type { CierreAutomaticoEstado } from "./completarTrabajoCierreAutomatico";

export type FaseCargaFotosCompletar = "idle" | "activa";

/**
 * El éxito solo se anuncia si el cierre quedó confirmado y esta visita no se descartó
 * (fallo, cancelación, cierre del modal o desmonte).
 */
export function puedeAnunciarExitoCargaFotos(input: {
  estado: CierreAutomaticoEstado;
  descartada: boolean;
}): boolean {
  return input.estado === "cerrado" && !input.descartada;
}

export type AvisoCargaCompletar = "subiendo" | "confirmando" | null;

export type PresentacionCargaCompletar = {
  /** Oculta el modo «Fotos pendientes» y sus acciones mientras el proceso sigue. */
  ocultarModoPendiente: boolean;
  /** La subida local ya no está en curso y todavía se espera la confirmación del cierre. */
  confirmar: boolean;
  aviso: AvisoCargaCompletar;
};

/**
 * Mientras la carga o la confirmación siguen activas, no se muestra el modo de pendientes.
 * Un error, un corte o un resultado incierto vuelven a ese modo cuando la fase pasa a idle.
 */
export function presentarCargaCompletarTrabajo(input: {
  fase: FaseCargaFotosCompletar;
  sessionActive: boolean;
  queueIncomplete: boolean;
  soloEvidencias: boolean;
}): PresentacionCargaCompletar {
  if (input.fase !== "activa") {
    return { ocultarModoPendiente: false, confirmar: false, aviso: null };
  }
  const confirmar =
    input.soloEvidencias && !input.sessionActive && !input.queueIncomplete;
  let aviso: AvisoCargaCompletar = null;
  if (confirmar) aviso = "confirmando";
  else if ((input.soloEvidencias || input.sessionActive) && !input.sessionActive) {
    aviso = "subiendo";
  }
  return {
    ocultarModoPendiente: input.soloEvidencias || input.sessionActive,
    confirmar,
    aviso,
  };
}
