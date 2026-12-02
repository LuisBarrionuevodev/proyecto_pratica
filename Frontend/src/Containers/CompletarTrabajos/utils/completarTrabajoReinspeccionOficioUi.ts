/** UI helpers para Completar trabajo — REINSPECCION_OFICIO (labels humanos, filtros). */

export const TIPO_ACTUACION_REINSPECCION_OFICIO = [
  "RATIFICACION DE CLAUSURA",
  "RATIFICACION DE DECOMISO",
  "VERIFICAR E INFORMAR",
] as const;

export type TipoActuacionReinspeccionOficio = (typeof TIPO_ACTUACION_REINSPECCION_OFICIO)[number];

const TIPO_ACTUACION_LABELS: Record<TipoActuacionReinspeccionOficio, string> = {
  "RATIFICACION DE CLAUSURA": "Ratificación de clausura",
  "RATIFICACION DE DECOMISO": "Ratificación de decomiso",
  "VERIFICAR E INFORMAR": "Verificar e informar",
};

export const CONTRAPRODUCCION_NO_SE_RATIFICO = "NO SE RATIFICÓ";
export const CONTRAPRODUCCION_NO_PAGO_DECOMISO = "NO PAGÓ TODAVÍA EL DECOMISO";

export const RESULTADO_CUMPLE = "CUMPLE";
export const RESULTADO_NO_CUMPLE = "NO_CUMPLE";
export const RESULTADO_NO_LEVANTAMIENTO_CLAUSURA = "NO_LEVANTAMIENTO_CLAUSURA";
export const RESULTADO_NO_MERCADERIA_AUSENTE = "NO_MERCADERIA_AUSENTE";
export const RESULTADO_NO_TRAMITES_RETIRO = "NO_TRAMITES_RETIRO";
export const UI_CONTRAPRODUCENCIA = "CONTRAPRODUCENCIA";

const RESULTADO_LABELS: Record<string, string> = {
  [RESULTADO_CUMPLE]: "Sí, se dio cumplimiento",
  [RESULTADO_NO_CUMPLE]: "No cumple (histórico)",
  [RESULTADO_NO_LEVANTAMIENTO_CLAUSURA]: "No, se presentó levantamiento de clausura",
  [RESULTADO_NO_MERCADERIA_AUSENTE]: "No, la mercadería no se encontraba en el local",
  [RESULTADO_NO_TRAMITES_RETIRO]:
    "No, no se realizaron los trámites correspondientes para el retiro de la mercadería",
  [UI_CONTRAPRODUCENCIA]: "No se pudo realizar la reinspección",
};

const RESULTADOS_VISITA_REALIZADA = new Set([
  RESULTADO_CUMPLE,
  RESULTADO_NO_CUMPLE,
  RESULTADO_NO_LEVANTAMIENTO_CLAUSURA,
  RESULTADO_NO_MERCADERIA_AUSENTE,
  RESULTADO_NO_TRAMITES_RETIRO,
]);

function looseKey(s: string): string {
  return s
    .toUpperCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/_/g, " ")
    .replace(/\//g, " ")
    .split(/\s+/)
    .join(" ")
    .trim();
}

/** Valor inicial del select de tipo si ya viene en fila/detalle. */
export function tipoActuacionInicialReinspeccionOficio(tipo: string | null | undefined): string {
  const t = (tipo ?? "").trim();
  return (TIPO_ACTUACION_REINSPECCION_OFICIO as readonly string[]).includes(t) ? t : "";
}

export function labelTipoActuacionReinspeccionOficio(value: string): string {
  const t = (value ?? "").trim();
  if (!t) return "—";
  return TIPO_ACTUACION_LABELS[t as TipoActuacionReinspeccionOficio] ?? t;
}

export function tipoActuacionReinspeccionOficioOpts(): { value: string; label: string }[] {
  return [
    { value: "", label: "—" },
    ...TIPO_ACTUACION_REINSPECCION_OFICIO.map((v) => ({
      value: v,
      label: TIPO_ACTUACION_LABELS[v],
    })),
  ];
}

export const OFICIO_CUMPLE_OPTS: { value: string; label: string }[] = [
  { value: "", label: "—" },
  { value: RESULTADO_CUMPLE, label: RESULTADO_LABELS[RESULTADO_CUMPLE] },
  { value: RESULTADO_NO_CUMPLE, label: "No" },
];

export function labelResultadoCumplimientoOficio(codigo: string | null | undefined): string {
  const u = (codigo ?? "").trim().toUpperCase();
  if (!u) return "—";
  return RESULTADO_LABELS[u] ?? u.replace(/_/g, " ");
}

export function esResultadoOficioVisitaRealizada(codigo: string | null | undefined): boolean {
  return RESULTADOS_VISITA_REALIZADA.has((codigo ?? "").trim().toUpperCase());
}

export function esContraproducenciaOficioOcultaEnAlta(nombre: string | null | undefined): boolean {
  const key = looseKey(nombre ?? "");
  return (
    key === looseKey(CONTRAPRODUCCION_NO_SE_RATIFICO) ||
    key === looseKey(CONTRAPRODUCCION_NO_PAGO_DECOMISO)
  );
}

function esTipoClausura(tipoActuacionOficio: string | null | undefined): boolean {
  return looseKey(tipoActuacionOficio ?? "") === looseKey("RATIFICACION DE CLAUSURA");
}

function esTipoDecomiso(tipoActuacionOficio: string | null | undefined): boolean {
  return looseKey(tipoActuacionOficio ?? "") === looseKey("RATIFICACION DE DECOMISO");
}

/**
 * Opciones del select principal de ratificación (Completar / Editar).
 * Incluye el valor persistido histórico aunque ya no se ofrezca en altas nuevas.
 */
export function oficioResultadoPrincipalOpts(
  tipoActuacionOficio: string | null | undefined,
  valorPersistido?: string | null
): { value: string; label: string }[] {
  const opts: { value: string; label: string }[] = [{ value: "", label: "—" }];
  const push = (value: string) => {
    if (!opts.some((o) => o.value === value)) {
      opts.push({ value, label: RESULTADO_LABELS[value] ?? value });
    }
  };
  push(RESULTADO_CUMPLE);
  if (esTipoClausura(tipoActuacionOficio)) {
    push(RESULTADO_NO_LEVANTAMIENTO_CLAUSURA);
  }
  if (esTipoDecomiso(tipoActuacionOficio)) {
    push(RESULTADO_NO_TRAMITES_RETIRO);
    push(RESULTADO_NO_MERCADERIA_AUSENTE);
  }
  push(UI_CONTRAPRODUCENCIA);
  const persisted = (valorPersistido ?? "").trim().toUpperCase();
  if (persisted && RESULTADOS_VISITA_REALIZADA.has(persisted)) {
    push(persisted);
  }
  return opts;
}

export function resultadoOficioPermitidoParaTipo(
  tipoActuacionOficio: string | null | undefined,
  resultadoUi: string | null | undefined
): boolean {
  const r = (resultadoUi ?? "").trim().toUpperCase();
  if (!r) return false;
  if (r === UI_CONTRAPRODUCENCIA || r === RESULTADO_CUMPLE || r === RESULTADO_NO_CUMPLE) {
    return true;
  }
  if (r === RESULTADO_NO_LEVANTAMIENTO_CLAUSURA) return esTipoClausura(tipoActuacionOficio);
  if (r === RESULTADO_NO_TRAMITES_RETIRO || r === RESULTADO_NO_MERCADERIA_AUSENTE) {
    return esTipoDecomiso(tipoActuacionOficio);
  }
  return false;
}

/** Filtra contras de oficio: las dos de ratificación no se ofrecen en altas nuevas. */
export function filtrarContraproducenciaOficioPorTipoActuacion(
  nombres: string[],
  tipoActuacionOficio: string | null | undefined
): string[] {
  void tipoActuacionOficio;
  return nombres.filter((n) => !esContraproducenciaOficioOcultaEnAlta(n));
}
