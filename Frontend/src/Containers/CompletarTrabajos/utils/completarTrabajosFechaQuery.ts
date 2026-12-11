import { COMPLETAR_TRABAJOS_PATH } from "../../../auth/roles";
import { DATE_ONLY_RE, parseDateOnlyLocal } from "../../../utils/formatFechaDateOnlyEsAR";

export const COMPLETAR_TRABAJOS_FECHA_QUERY = "fecha";

/**
 * Acepta solo YYYY-MM-DD de calendario. Rechaza timestamps para no correr el día por TZ.
 */
export function parseCompletarTrabajosFechaQuery(raw: string | null | undefined): string | null {
  if (raw == null) return null;
  const trimmed = String(raw).trim();
  if (!DATE_ONLY_RE.test(trimmed)) return null;
  return parseDateOnlyLocal(trimmed) ? trimmed : null;
}

export function completarTrabajosPathConFecha(fechaIso: string): string {
  const fecha = parseCompletarTrabajosFechaQuery(fechaIso);
  if (!fecha) return COMPLETAR_TRABAJOS_PATH;
  return `${COMPLETAR_TRABAJOS_PATH}?${COMPLETAR_TRABAJOS_FECHA_QUERY}=${encodeURIComponent(fecha)}`;
}

export function normalizeFechasFotosPendientes(raw: unknown): string[] {
  if (!Array.isArray(raw)) return [];
  const seen = new Set<string>();
  const out: string[] = [];
  for (const item of raw) {
    const parsed = parseCompletarTrabajosFechaQuery(typeof item === "string" ? item : null);
    if (!parsed || seen.has(parsed)) continue;
    seen.add(parsed);
    out.push(parsed);
  }
  out.sort();
  return out;
}
