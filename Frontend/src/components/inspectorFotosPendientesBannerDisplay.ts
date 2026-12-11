import { formatIsoDateEs } from "../utils/dateRange";

/** En xs se listan estas fechas y el resto va detrás de «Ver todas». */
export const FOTOS_PENDIENTES_FECHAS_PREVIEW_MOVIL = 2;

export function fechasFotosPendientesParaMostrar(input: {
  fechas: string[];
  expandido: boolean;
  esMovil: boolean;
}): { visibles: string[]; ocultas: number } {
  const fechas = input.fechas;
  if (!input.esMovil || input.expandido || fechas.length <= FOTOS_PENDIENTES_FECHAS_PREVIEW_MOVIL) {
    return { visibles: fechas, ocultas: 0 };
  }
  return {
    visibles: fechas.slice(0, FOTOS_PENDIENTES_FECHAS_PREVIEW_MOVIL),
    ocultas: fechas.length - FOTOS_PENDIENTES_FECHAS_PREVIEW_MOVIL,
  };
}

export function etiquetaFechaFotosPendientes(fechaIso: string): string {
  return formatIsoDateEs(fechaIso);
}
