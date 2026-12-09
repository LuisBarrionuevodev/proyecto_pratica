import { notifyCompletarTrabajoPendientesRefresh } from "../../../Containers/CompletarTrabajos/utils/completarTrabajoPendientesRefresh";
import { isCompletarTrabajoCargaBannerHold } from "./completarTrabajoCargaBannerHold";

type Listener = () => void;

const inspectorPendientesListeners = new Set<Listener>();

/** Tras carga/reconciliación: refrescar banner de fotos pendientes del Inspector. */
export function subscribeInspectorFotosPendientesRefresh(listener: Listener): () => void {
  inspectorPendientesListeners.add(listener);
  return () => inspectorPendientesListeners.delete(listener);
}

export function notifyInspectorFotosPendientesRefresh(): void {
  for (const listener of inspectorPendientesListeners) {
    try {
      listener();
    } catch {
      /* ignore */
    }
  }
}

/**
 * Invalida listados Completar trabajo y conteo de pendientes del Inspector.
 * Durante la carga activa de Completar trabajo no refresca: el aviso solo tiene un
 * conteo y ese refresco haría parpadear el trabajo que todavía se está confirmando.
 */
export function notifyMediaUploadSessionSettled(): void {
  if (isCompletarTrabajoCargaBannerHold()) return;
  notifyCompletarTrabajoPendientesRefresh();
  notifyInspectorFotosPendientesRefresh();
}
