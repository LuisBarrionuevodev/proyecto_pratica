/**
 * Un solo selector de motivos.
 * «Refacciones» es el motivo del catálogo e incluye combinaciones.
 * «Solo refacciones» exige que sea el único motivo vigente.
 */

export const MOTIVO_TODOS = "todos";
export const MOTIVO_SOLO_REFACCIONES = "solo_refacciones";
export const MOTIVO_SIN_REFACCIONES = "sin_refacciones";

export const MOTIVO_COMPOSICION_OPTIONS = [
  { value: MOTIVO_TODOS, label: "Todos" },
  { value: MOTIVO_SOLO_REFACCIONES, label: "Solo refacciones" },
  { value: MOTIVO_SIN_REFACCIONES, label: "Sin refacciones" },
] as const;

export type MotivoComposicion = "todos" | "solo_refacciones" | "sin_refacciones";

export type MotivoCatalogoItem = { id: number; nombre: string };

export type MotivoSeleccionQuery = {
  motivoId?: number;
  motivoComposicion?: "solo_refacciones" | "sin_refacciones";
};

export function motivoSeleccionEsTodos(value: string | null | undefined): boolean {
  return !value || value === MOTIVO_TODOS;
}

/** Traduce el valor del selector a parámetros excluyentes del API. */
export function parseMotivoSeleccion(value: string | null | undefined): MotivoSeleccionQuery {
  if (motivoSeleccionEsTodos(value)) return {};
  if (value === MOTIVO_SOLO_REFACCIONES || value === MOTIVO_SIN_REFACCIONES) {
    return { motivoComposicion: value };
  }
  const match = /^motivo:(\d+)$/.exec(value ?? "");
  if (!match) return {};
  const id = Number(match[1]);
  return id > 0 ? { motivoId: id } : {};
}

export function motivoSeleccionDeMotivo(id: number): string {
  return `motivo:${id}`;
}

export function buildMotivoSeleccionOptions(motivos: readonly MotivoCatalogoItem[]) {
  return [
    ...MOTIVO_COMPOSICION_OPTIONS,
    ...motivos.map((motivo) => ({
      value: motivoSeleccionDeMotivo(motivo.id),
      label: motivo.nombre,
    })),
  ];
}

export function motivoSeleccionLabel(
  value: string | null | undefined,
  motivos: readonly MotivoCatalogoItem[] = []
): string {
  if (motivoSeleccionEsTodos(value)) return "Todos";
  if (value === MOTIVO_SOLO_REFACCIONES) return "Solo refacciones";
  if (value === MOTIVO_SIN_REFACCIONES) return "Sin refacciones";
  const parsed = parseMotivoSeleccion(value);
  if (parsed.motivoId == null) return "Todos";
  return motivos.find((motivo) => motivo.id === parsed.motivoId)?.nombre ?? `Motivo ${parsed.motivoId}`;
}

export function motivoComposicionLabel(value: MotivoComposicion): string {
  return motivoSeleccionLabel(value);
}

/** No se envía al API cuando el recorte es el universo completo. */
export function motivoComposicionQuery(
  value: MotivoComposicion | null | undefined
): Exclude<MotivoComposicion, "todos"> | undefined {
  if (!value || value === MOTIVO_TODOS) return undefined;
  return value;
}
