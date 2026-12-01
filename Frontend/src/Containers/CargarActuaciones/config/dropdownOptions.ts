/**
 * Opciones de dropdowns para la grilla de CargarActuaciones
 * NOTA: Se incluye opción vacía al inicio para permitir borrar la selección
 */

// =============================================================================
// Catálogos dinámicos (desde backend)
// =============================================================================

/**
 * Obtiene las opciones para un dropdown según la columna
 * @param columnId - ID de la columna
 * @param catalogs - Catálogos cargados desde el backend
 * @returns Array de opciones (siempre incluye opción vacía al inicio)
 */
export const getDropdownOptions = (
    columnId: string,
    catalogs: {
    inspectores: string[];
    relevadores?: string[];
    motivos: string[];
        rubros: string[];
        tipos: string[];
        contraproducencias: string[];
        motivosComprobacion: string[];
    }
): string[] => {
    // Detectar tipo de columna
    // "Inspectores" (lista) no usa dropdown de celda; solo columnas "Inspector …" sueltas.
    const isRelevador = columnId === "Relevador";
    const isInspector = columnId.startsWith("Inspector") && columnId !== "Inspectores";
    const isMotivoNotif = columnId.startsWith("Motivo notif");
    const isMotivoComprobacion = columnId === "Motivo comprobación";
    const isRubro = columnId === "Rubro";
    const isTipoActuacion = columnId === "Tipo actuación";
    const isContraproducencia = columnId === "Contraproducencia";

    // Retornar opciones del catálogo con opción vacía al inicio
    if (isMotivoComprobacion) {
        return ["", ...catalogs.motivosComprobacion];
    }
    if (isRelevador) {
        return ["", ...(catalogs.relevadores ?? [])];
    }
    if (isInspector) {
        return ["", ...catalogs.inspectores];
    }
    if (isMotivoNotif) {
        return ["", ...catalogs.motivos];
    }
    if (isRubro) {
        return ["", ...catalogs.rubros];
    }
    if (isTipoActuacion) {
        return ["", ...catalogs.tipos];
    }
    if (isContraproducencia) {
        const ocultas = new Set(
            ["NO SE RATIFICÓ", "NO PAGÓ TODAVÍA EL DECOMISO"].map((s) =>
                s
                    .toUpperCase()
                    .normalize("NFD")
                    .replace(/[\u0300-\u036f]/g, "")
            )
        );
        const visibles = catalogs.contraproducencias.filter((n) => {
            const key = String(n ?? "")
                .trim()
                .toUpperCase()
                .normalize("NFD")
                .replace(/[\u0300-\u036f]/g, "");
            return !ocultas.has(key);
        });
        return ["", ...visibles];
    }

    if (columnId === "Turno") {
        return ["", "MANIANA", "TARDE"];
    }
    if (columnId === "Está abierto") {
        return ["", "Sí", "No"];
    }
    if (columnId === "Ángulo esquina") {
        return ["", "NE", "NO", "SE", "SO"];
    }

    return [""];
};
