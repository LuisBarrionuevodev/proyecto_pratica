/**
 * Criterio UI para ofrecer carga de fotos al Inspector (Mis trabajos).
 * Debe coincidir con el backend: hace falta un `ruta_item_id` ancla; no se crea uno.
 */

export const MENSAJE_FOTOS_SIN_RUTA_ITEM =
  "Esta actuación no tiene un ítem de ruta asociado; no se pueden cargar fotos.";

export type InspectorPhotoAccessRow = {
  ruta_item_id?: number | null;
  ui_policy?: { puede_gestionar_fotos_propias?: boolean } | null;
};

/**
 * True si la fila autoriza mostrar "Cargar más fotos".
 * Sin `ruta_item_id` ni policy (listado) se ofrece el botón; el GET de detalle confirma.
 * `ruta_item_id: null` o `puede_gestionar_fotos_propias: false` ocultan la acción.
 */
export function inspectorRowOffersPhotoUpload(row: InspectorPhotoAccessRow): boolean {
  if (row.ruta_item_id === null) return false;
  if (row.ui_policy?.puede_gestionar_fotos_propias === false) return false;
  return true;
}
